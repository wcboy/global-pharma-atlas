# -*- coding: utf-8 -*-
"""
任务名称: US_CMS_DRUG
功能: 每日检查并下载美国 CMS Medicare Part B 药品支付限额文件更新
目标网站: https://www.cms.gov/medicare/payment/part-b-drugs/asp-pricing-files
创建日期: 2026-02-05
更新日期: 2026-02-05 - 添加许可协议处理逻辑
"""

import os
import re
import time
import logging
import zipfile
from datetime import datetime
from pathlib import Path
import requests
from bs4 import BeautifulSoup

# ==================== 配置区域 ====================
# 任务名称
TASK_NAME = "US_CMS_DRUG"

# 目标网站
TARGET_URL = "https://www.cms.gov/medicare/payment/part-b-drugs/asp-pricing-files"
BASE_URL = "https://www.cms.gov"
LICENSE_URL = "https://www.cms.gov/license/ama"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 文件保存目录（自动推导相对路径）
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent  # → BOT001/
DATA_DIR = str(BOT_ROOT / "data" / "RAW_DATA" / "US")
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）
DOWNLOAD_TIMEOUT = 180

# 是否自动解压
AUTO_EXTRACT = True

# 监控年份范围（2005-2026）
MONITOR_YEARS = range(2005, 2027)

# 季度关键词
QUARTERS = ['january', 'april', 'july', 'october']
# ==================================================

# 设置日志
os.makedirs(DATA_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

def check_vpn_connection(max_retries=3, retry_delay=10):
    """检查 VPN 连接是否正常，支持重试"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            logging.info(f"正在检查 VPN 连接... (尝试 {attempt}/{max_retries})")
            response = requests.get(TARGET_URL, headers=headers, timeout=10)
            if response.status_code == 200:
                logging.info("✓ VPN 连接正常，可以访问目标网站")
                return True
            else:
                logging.warning(f"⚠ 网站返回状态码: {response.status_code}")
        except requests.exceptions.RequestException as e:
            logging.warning(f"✗ 连接失败 (尝试 {attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                logging.info(f"等待 {retry_delay} 秒后重试...")
                time.sleep(retry_delay)
    
    logging.error("✗ VPN 连接检查失败，请确保 LetsVPN 已启动")
    return False

def get_remote_files():
    """从网页获取所有 Drug Payment Limit Files"""
    try:
        logging.info("正在获取远程文件列表...")
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        response = requests.get(TARGET_URL, headers=headers, timeout=30)
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 查找所有 ZIP 文件链接
        links = soup.find_all('a', href=True)
        files = []
        
        for link in links:
            href = link['href']
            text = link.get_text(strip=True).lower()
            
            # 查找包含 "payment limit" 或 "asp pricing" 或 "noc pricing" 的 ZIP 文件
            if '.zip' in href.lower() and any(keyword in text for keyword in ['payment limit', 'asp pricing', 'noc pricing', 'asp ndc-hcpcs', 'crosswalk']):
                # 提取年份和季度
                year_match = re.search(r'(20\d{2})', href)
                quarter_match = re.search(r'(january|april|july|october)', href, re.IGNORECASE)
                
                if year_match and quarter_match:
                    year = int(year_match.group(1))
                    quarter = quarter_match.group(1).lower()
                    
                    # 只监控指定年份范围
                    if year in MONITOR_YEARS:
                        filename = os.path.basename(href)
                        
                        # 构建完整下载 URL
                        if href.startswith('http'):
                            download_url = href
                        else:
                            download_url = BASE_URL + href if href.startswith('/') else BASE_URL + '/' + href
                        
                        files.append({
                            'filename': filename,
                            'year': year,
                            'quarter': quarter,
                            'download_url': download_url,
                            'period': f"{year}-{quarter}"
                        })
        
        if not files:
            logging.warning("⚠ 未在页面中找到符合条件的文件")
            return []
        
        # 按年份和季度排序
        files.sort(key=lambda x: (x['year'], QUARTERS.index(x['quarter']) if x['quarter'] in QUARTERS else 99), reverse=True)
        
        # 去重（同一个文件可能有多个链接）
        unique_files = {}
        for f in files:
            key = f['filename']
            if key not in unique_files:
                unique_files[key] = f
        
        files_list = list(unique_files.values())
        logging.info(f"✓ 发现 {len(files_list)} 个文件（{min(f['year'] for f in files_list)}-{max(f['year'] for f in files_list)}年）")
        
        return files_list
        
    except Exception as e:
        logging.error(f"✗ 获取文件列表失败: {e}")
        return []

def get_local_files():
    """获取本地已下载的文件列表"""
    try:
        zip_files = list(Path(DATA_DIR).glob("*.zip"))
        
        if not zip_files:
            logging.info("本地没有找到已下载的文件")
            return set()
        
        local_filenames = set(f.name for f in zip_files)
        logging.info(f"✓ 本地已有 {len(local_filenames)} 个文件")
        
        return local_filenames
        
    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return set()

def build_direct_download_url(url):
    """构建绕过 AMA 许可协议的直接下载 URL。
    
    CMS 许可协议页面的表单提交方式为 GET，隐藏字段 agree=yes，
    提交按钮 next=Accept。因此只需在 ZIP URL 后追加这两个参数。
    """
    separator = '&' if '?' in url else '?'
    return f"{url}{separator}agree=yes&next=Accept"

def download_file(url, save_path):
    """下载文件（自动绕过 AMA 许可协议）"""
    try:
        logging.info(f"开始下载文件...")
        # 直接构建绕过许可协议的 URL
        direct_url = build_direct_download_url(url)
        logging.info(f"URL: {direct_url}")
        
        # 创建会话以保持 cookies
        session = requests.Session()
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        session.headers.update(headers)
        
        response = session.get(direct_url, timeout=DOWNLOAD_TIMEOUT, stream=True, allow_redirects=True)
        
        # 验证是否是 ZIP 文件
        content_type = response.headers.get('content-type', '')
        if 'zip' not in content_type and 'octet-stream' not in content_type:
            logging.warning(f"  ⚠ 响应类型异常: {content_type}")
            # 读取前 100 字节检查
            first_bytes = next(response.iter_content(chunk_size=100), b'')
            if not first_bytes.startswith(b'PK'):  # ZIP 文件魔数
                logging.error("  ✗ 下载的不是有效的 ZIP 文件")
                return False
            # 重新请求以获取完整内容
            response = session.get(response.url, timeout=DOWNLOAD_TIMEOUT, stream=True)
        
        # 获取文件大小
        total_size = int(response.headers.get('content-length', 0))
        total_mb = total_size / (1024 * 1024)
        logging.info(f"文件大小: {total_mb:.2f} MB")
        
        # 保存文件
        downloaded_size = 0
        last_progress = 0
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:  # 过滤掉 keep-alive 新块
                    f.write(chunk)
                    downloaded_size += len(chunk)
                    if total_size > 0:
                        progress = int((downloaded_size / total_size) * 100)
                        # 每 10% 输出一次进度
                        if progress >= last_progress + 10:
                            logging.info(f"下载进度: {progress}%")
                            last_progress = progress
        
        # 验证下载的文件
        if os.path.getsize(save_path) < 100:
            logging.error("  ✗ 下载的文件太小，可能下载失败")
            os.remove(save_path)
            return False
        
        # 验证是否是有效的 ZIP 文件
        try:
            with zipfile.ZipFile(save_path, 'r') as test_zip:
                test_zip.testzip()
            logging.info("  ✓ ZIP 文件验证通过")
        except zipfile.BadZipFile:
            logging.error("  ✗ 下载的文件不是有效的 ZIP 文件")
            os.remove(save_path)
            return False
        
        file_size = os.path.getsize(save_path) / (1024 * 1024)  # MB
        logging.info(f"✓ 下载完成: {os.path.basename(save_path)} ({file_size:.2f} MB)")
        return True
        
    except Exception as e:
        logging.error(f"✗ 下载失败: {e}")
        if os.path.exists(save_path):
            os.remove(save_path)
        return False

def extract_zip(zip_path, extract_dir):
    """解压 ZIP 文件"""
    try:
        logging.info(f"开始解压文件...")
        
        # 创建以文件名命名的子目录
        zip_name = Path(zip_path).stem
        target_dir = os.path.join(extract_dir, zip_name)
        os.makedirs(target_dir, exist_ok=True)
        
        logging.info(f"目标目录: {target_dir}")
        
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # 获取压缩包内的文件列表
            file_list = zip_ref.namelist()
            logging.info(f"压缩包包含 {len(file_list)} 个文件")
            
            # 解压所有文件
            zip_ref.extractall(target_dir)
        
        logging.info(f"✓ 解压完成: {len(file_list)} 个文件已提取到 {target_dir}")
        
        # 列出解压的文件
        for file in file_list[:3]:  # 只显示前3个文件
            logging.info(f"  - {file}")
        if len(file_list) > 3:
            logging.info(f"  ... 还有 {len(file_list) - 3} 个文件")
        
        return True
        
    except zipfile.BadZipFile as e:
        logging.error(f"✗ 解压失败: 不是有效的 ZIP 文件 - {e}")
        return False
    except Exception as e:
        logging.error(f"✗ 解压失败: {e}")
        return False

def main():
    """主函数"""
    logging.info("=" * 80)
    logging.info(f"任务: {TASK_NAME}")
    logging.info(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)
    
    # 1. 等待 VPN 启动（如果是开机后立即运行）
    logging.info(f"等待 {VPN_WAIT_TIME} 秒，确保 VPN 已完全启动...")
    time.sleep(VPN_WAIT_TIME)
    
    # 2. 检查 VPN 连接
    if not check_vpn_connection():
        logging.error("任务终止: VPN 连接失败")
        logging.info("=" * 80)
        return
    
    # 3. 获取远程文件列表
    remote_files = get_remote_files()
    if not remote_files:
        logging.error("任务终止: 无法获取远程文件列表")
        logging.info("=" * 80)
        return
    
    # 4. 获取本地文件列表
    local_files = get_local_files()
    
    # 5. 找出需要下载的新文件
    new_files = [f for f in remote_files if f['filename'] not in local_files]
    
    if not new_files:
        logging.info("✓ 所有文件已是最新，无需下载")
        logging.info("=" * 80)
        logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logging.info("=" * 80)
        return
    
    logging.info(f"⚠ 发现 {len(new_files)} 个新文件需要下载")
    
    # 按年份分组显示
    by_year = {}
    for f in new_files:
        year = f['year']
        if year not in by_year:
            by_year[year] = []
        by_year[year].append(f)
    
    for year in sorted(by_year.keys()):
        logging.info(f"  {year}年: {len(by_year[year])} 个文件")
    
    # 6. 下载新文件
    download_count = 0
    extract_count = 0
    total_files = len(new_files)
    
    for idx, file_info in enumerate(new_files, 1):
        save_path = os.path.join(DATA_DIR, file_info['filename'])
        
        logging.info("=" * 80)
        logging.info(f"[{idx}/{total_files}] 正在处理: {file_info['filename']}")
        logging.info(f"年份: {file_info['year']}, 季度: {file_info['quarter']}")
        
        if download_file(file_info['download_url'], save_path):
            download_count += 1
            logging.info(f"✓ 文件已保存至: {save_path}")
            
            # 7. 解压文件
            if AUTO_EXTRACT:
                if extract_zip(save_path, DATA_DIR):
                    extract_count += 1
                    logging.info(f"✓ 文件已解压")
                else:
                    logging.warning("⚠ 文件下载成功，但解压失败")
        else:
            logging.error(f"✗ 文件下载失败: {file_info['filename']}")
        
        # 每下载 5 个文件休息 2 秒，避免请求过快
        if idx % 5 == 0 and idx < total_files:
            logging.info("休息 2 秒...")
            time.sleep(2)
    
    logging.info("=" * 80)
    logging.info(f"✓ 任务完成:")
    logging.info(f"  - 成功下载: {download_count}/{total_files} 个文件")
    logging.info(f"  - 成功解压: {extract_count}/{download_count} 个文件")
    if download_count < total_files:
        logging.warning(f"  - 下载失败: {total_files - download_count} 个文件")
    if extract_count < download_count:
        logging.warning(f"  - 解压失败: {download_count - extract_count} 个文件")
    logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)

if __name__ == "__main__":
    main()
