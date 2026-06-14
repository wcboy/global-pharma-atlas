# -*- coding: utf-8 -*-
"""
任务名称: AU_PBS_XML
功能: 每日检查并下载澳大利亚 PBS XML V3 文件更新
目标网站: https://www.pbs.gov.au/info/publication/schedule/archive
创建日期: 2026-02-04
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
TASK_NAME = "AU_PBS_XML"

# 目标网站
TARGET_URL = "https://www.pbs.gov.au/info/publication/schedule/archive"
BASE_URL = "https://www.pbs.gov.au"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 文件保存目录（自动推导相对路径）
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent  # → BOT001/
DATA_DIR = str(BOT_ROOT / "data" / "RAW_DATA" / "AU")
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）
DOWNLOAD_TIMEOUT = 300

# 是否自动解压
AUTO_EXTRACT = True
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
    for attempt in range(1, max_retries + 1):
        try:
            logging.info(f"正在检查 VPN 连接... (尝试 {attempt}/{max_retries})")
            response = requests.get(TARGET_URL, timeout=10)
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

def get_latest_file_info():
    """从网页获取最新的 PBS XML V3 文件信息"""
    try:
        logging.info("正在获取远程文件信息...")
        response = requests.get(TARGET_URL, timeout=30)
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 查找所有 PBS XML V3 文件的下载链接
        links = soup.find_all('a', href=True)
        xml_files = []
        
        for link in links:
            href = link['href']
            text = link.get_text(strip=True)
            
            # 查找 PBS XML V3 file 链接（大小写不敏感）
            if re.search(r'xml-V3\.zip', href, re.IGNORECASE) and 'PBS XML V3 file' in text:
                # 提取文件名，格式如: 2026-01-01-xml-V3.zip 或 2026-02-01-XML-V3.zip
                match = re.search(r'(\d{4})-(\d{2})-(\d{2})-xml-V3\.zip', href, re.IGNORECASE)
                if match:
                    year = match.group(1)
                    month = match.group(2)
                    day = match.group(3)
                    filename = f"{year}-{month}-{day}-xml-V3.zip"
                    date_str = f"{year}{month}{day}"
                    
                    # 构建完整下载 URL
                    if href.startswith('http'):
                        download_url = href
                    else:
                        download_url = BASE_URL + href
                    
                    xml_files.append({
                        'filename': filename,
                        'date': date_str,
                        'year': year,
                        'month': month,
                        'day': day,
                        'download_url': download_url
                    })
        
        if not xml_files:
            logging.warning("⚠ 未在页面中找到 PBS XML V3 文件链接")
            return None
        
        # 按日期排序，获取最新的
        xml_files.sort(key=lambda x: x['date'], reverse=True)
        latest = xml_files[0]
        
        logging.info(f"✓ 发现远程文件: {latest['filename']} (日期: {latest['year']}-{latest['month']}-{latest['day']})")
        return latest
        
    except Exception as e:
        logging.error(f"✗ 获取文件信息失败: {e}")
        return None

def get_local_latest_version():
    """获取本地最新的文件版本信息"""
    try:
        # 匹配两种大小写格式:
        zip_files = list(Path(DATA_DIR).glob("*-[xX][mM][lL]-V3.zip"))
        if not zip_files:
            logging.info("本地没有找到已下载的文件")
            return None
        
        # 按文件名排序，获取最新的
        latest_file = sorted(zip_files, reverse=True)[0]
        match = re.search(r'(\d{4})-(\d{2})-(\d{2})-xml-V3\.zip', latest_file.name, re.IGNORECASE)
        if match:
            year = match.group(1)
            month = match.group(2)
            day = match.group(3)
            date_str = f"{year}{month}{day}"
            
            local_info = {
                'filename': latest_file.name,
                'date': date_str,
                'year': year,
                'month': month,
                'day': day,
                'path': str(latest_file)
            }
            logging.info(f"✓ 本地最新版本: {local_info['filename']} (日期: {year}-{month}-{day})")
            return local_info
        return None
    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return None

def download_file(url, save_path):
    """下载文件"""
    try:
        logging.info(f"开始下载文件...")
        logging.info(f"URL: {url}")
        response = requests.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True)
        response.raise_for_status()
        
        # 获取文件大小
        total_size = int(response.headers.get('content-length', 0))
        total_mb = total_size / (1024 * 1024)
        logging.info(f"文件大小: {total_mb:.2f} MB")
        
        # 保存文件
        downloaded_size = 0
        last_progress = 0
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
                downloaded_size += len(chunk)
                if total_size > 0:
                    progress = int((downloaded_size / total_size) * 100)
                    # 每 10% 输出一次进度
                    if progress >= last_progress + 10:
                        logging.info(f"下载进度: {progress}%")
                        last_progress = progress
        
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
        logging.info(f"目标目录: {extract_dir}")
        
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # 获取压缩包内的文件列表
            file_list = zip_ref.namelist()
            logging.info(f"压缩包包含 {len(file_list)} 个文件")
            
            # 解压所有文件
            zip_ref.extractall(extract_dir)
        
        logging.info(f"✓ 解压完成: {len(file_list)} 个文件已提取到 {extract_dir}")
        
        # 列出解压的文件
        for file in file_list[:5]:  # 只显示前5个文件
            logging.info(f"  - {file}")
        if len(file_list) > 5:
            logging.info(f"  ... 还有 {len(file_list) - 5} 个文件")
        
        return True
        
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
    
    # 3. 获取网站最新文件信息
    remote_info = get_latest_file_info()
    if not remote_info:
        logging.error("任务终止: 无法获取远程文件信息")
        logging.info("=" * 80)
        return
    
    # 4. 获取本地最新文件信息
    local_info = get_local_latest_version()
    
    # 5. 比较版本
    need_download = False
    if local_info:
        # 比较日期
        if remote_info['date'] > local_info['date']:
            logging.info("⚠ 发现新版本！准备下载...")
            need_download = True
        else:
            logging.info("✓ 本地文件已是最新版本，无需下载")
            need_download = False
    else:
        logging.info("本地无文件，准备下载...")
        need_download = True
    
    # 6. 下载新文件
    if need_download:
        if remote_info['download_url']:
            save_path = os.path.join(DATA_DIR, remote_info['filename'])
            if download_file(remote_info['download_url'], save_path):
                logging.info(f"✓ 文件已保存至: {save_path}")
                
                # 7. 解压文件
                if AUTO_EXTRACT:
                    # 创建解压目录（使用日期命名）
                    extract_dir = os.path.join(DATA_DIR, f"{remote_info['year']}-{remote_info['month']}-{remote_info['day']}")
                    os.makedirs(extract_dir, exist_ok=True)
                    
                    if extract_zip(save_path, extract_dir):
                        logging.info(f"✓ 任务完成: 文件下载并解压成功")
                    else:
                        logging.warning("⚠ 文件下载成功，但解压失败")
                else:
                    logging.info("✓ 任务完成: 文件下载成功（未解压）")
            else:
                logging.error("✗ 任务失败: 文件下载失败")
        else:
            logging.error("✗ 任务失败: 无法构建下载链接")
    else:
        logging.info("✓ 任务完成: 无需更新")
    
    logging.info("=" * 80)
    logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)

if __name__ == "__main__":
    main()
