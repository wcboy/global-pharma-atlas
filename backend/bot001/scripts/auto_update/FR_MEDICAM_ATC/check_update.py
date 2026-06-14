# -*- coding: utf-8 -*-
"""
任务名称: FR_MEDICAM_ATC
功能: 每日检查并下载法国医保 Medic'AM 数据文件更新（按 ATC 分类）
目标网站: https://www.assurance-maladie.ameli.fr/etudes-et-donnees/medicaments-classe-atc-medicam
创建日期: 2026-02-04

注意: 由于目标网站有 Cloudflare 保护，本脚本使用已知的文件 URL 列表进行检查和下载
"""

import os
import time
import logging
import zipfile
from datetime import datetime
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==================== 配置区域 ====================
# 任务名称
TASK_NAME = "FR_MEDICAM_ATC"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# 自动推导相对于脚本的数据保存目录
# 假设脚本位于: BOT001/scripts/auto_update/FR_MEDICAM_ATC/
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent
DATA_DIR = BOT_ROOT / "data" / "RAW_DATA" / "FR" / "www.assurance-maladie.ameli.fr"
EXTRACT_DIR = BOT_ROOT / "data" / "RAW_DATA" / "FR" / "www.assurance-maladie.ameli.fr" / "extracted"

# 确保转换为字符串供 os.path 使用
DATA_DIR = str(DATA_DIR)
EXTRACT_DIR = str(EXTRACT_DIR)

def generate_target_urls():
    """动态生成期望下载的 Medic'AM 文件列表 (本年度及前一年度)"""
    urls = []
    current_year = datetime.now().year
    years_to_check = [current_year, current_year - 1]
    
    # 网站通常在 1 月和 7 月发布数据
    # 格式可能包含后缀: 06, 09, 12
    months_suffixes = [
        ("01", "06"), 
        ("07", "09"),
        ("07", "12")
    ]
    
    for year in years_to_check:
        for month, suffix in months_suffixes:
            filename = f"{year}-{month}-a-{suffix}_medic-am-par-classe-atc_serie-mensuelle-labellisee.zip"
            url = f"https://www.assurance-maladie.ameli.fr/sites/default/files/{filename}"
            urls.append((filename, url))
            
    return urls

KNOWN_FILES = generate_target_urls()

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）
DOWNLOAD_TIMEOUT = 120

# 是否自动解压
AUTO_EXTRACT = True
# ==================================================

# 设置日志
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(EXTRACT_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

def create_session():
    """创建并配置包含重试策略的 requests Session"""
    session = requests.Session()
    retry_strategy = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS"]
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7',
        'Connection': 'keep-alive'
    })
    return session

def get_local_files():
    """获取本地已下载的文件列表"""
    try:
        zip_files = list(Path(DATA_DIR).glob("*-a-*_medic-am-par-classe-atc_serie-mensuelle-labellisee.zip"))
        
        if not zip_files:
            logging.info("本地没有找到已下载的文件")
            return set()
        
        local_filenames = set(f.name for f in zip_files)
        logging.info(f"✓ 本地已有 {len(local_filenames)} 个文件:")
        for filename in sorted(local_filenames):
            logging.info(f"  - {filename}")
        
        return local_filenames
        
    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return set()

def download_file(session, url, save_path):
    """下载文件。返回 "ok" | "skipped" | "failed"。
    "skipped" = 文件在服务器端暂未发布（403/404），非真正失败。"""
    try:
        logging.info(f"开始下载文件...")
        logging.info(f"URL: {url}")

        # HEAD 探测：ameli.fr 对未发布文件返回 403 或 404（不是 5xx，无需重试）
        # 只有状态正常时才走 GET，避免 .raise_for_status() 抛出 HTTPError 淹没日志
        head_resp = session.head(url, timeout=30, allow_redirects=True)
        if head_resp.status_code in (403, 404, 410):
            logging.info(f"  ⏭️  文件暂未发布 (HTTP {head_resp.status_code})，跳过")
            return "skipped"
        if head_resp.status_code >= 400:
            logging.warning(f"  ⚠ HEAD 返回异常状态 {head_resp.status_code}，跳过")
            return "skipped"

        response = session.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True)
        if response.status_code in (403, 404, 410):
            logging.info(f"  ⏭️  GET 阶段发现文件未发布 (HTTP {response.status_code})，跳过")
            return "skipped"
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
        return "ok"

    except Exception as e:
        logging.error(f"✗ 下载失败: {e}")
        if os.path.exists(save_path):
            os.remove(save_path)
        return "failed"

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
    
    # 2. 获取本地文件列表
    local_files = get_local_files()
    
    # 3. 找出需要下载的新文件
    new_files = [(filename, url) for filename, url in KNOWN_FILES if filename not in local_files]
    
    if not new_files:
        logging.info("✓ 所有已知文件都已下载，无需更新")
        logging.info("=" * 80)
        logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logging.info("=" * 80)
        return
    
    logging.info(f"⚠ 发现 {len(new_files)} 个文件需要下载:")
    for filename, _ in new_files:
        logging.info(f"  - {filename}")
    
    # 4. 下载新文件
    download_count = 0
    skip_count = 0
    fail_count = 0
    session = create_session()

    for filename, url in new_files:
        save_path = os.path.join(DATA_DIR, filename)

        logging.info("-" * 80)
        logging.info(f"正在处理: {filename}")

        result = download_file(session, url, save_path)
        if result == "ok":
            download_count += 1
            logging.info(f"✓ 文件已保存至: {save_path}")
            if AUTO_EXTRACT:
                if extract_zip(save_path, EXTRACT_DIR):
                    logging.info(f"✓ 文件已解压至: {EXTRACT_DIR}")
                else:
                    logging.warning("⚠ 文件下载成功，但解压失败")
        elif result == "skipped":
            skip_count += 1
        else:
            fail_count += 1
            logging.error(f"✗ 文件下载失败: {filename}")

    logging.info("=" * 80)
    logging.info(f"✓ 任务完成: 下载 {download_count} 个，跳过（未发布）{skip_count} 个，失败 {fail_count} 个")
    if fail_count > 0:
        logging.warning(f"⚠ 有 {fail_count} 个文件下载失败（非服务器未发布原因），请检查网络/VPN")
    logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)

if __name__ == "__main__":
    main()
