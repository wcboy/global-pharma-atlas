# -*- coding: utf-8 -*-
"""
任务名称: FR_UCD_HISTO_PRIX
功能: 每日检查并下载法国医保 UCD_HISTO_PRIX DBF 文件更新
目标网站: http://www.codage.ext.cnamts.fr/codif/bdm_it/index_tele_ucd.php?p_site=AMELI
创建日期: 2026-02-04
"""

import os
import re
import time
import logging
from datetime import datetime
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

# ==================== 配置区域 ====================
# 任务名称
TASK_NAME = "FR_UCD_HISTO_PRIX"

# 目标网站
TARGET_URL = "http://www.codage.ext.cnamts.fr/codif/bdm_it/index_tele_ucd.php?p_site=AMELI"
DOWNLOAD_BASE_URL = "http://www.codage.ext.cnamts.fr/codif/bdm_it/download_file.php"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# 自动推导相对于脚本的数据保存目录
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent
DATA_DIR = BOT_ROOT / "data" / "RAW_DATA" / "FR" / "www.codage.ext.cnamts.fr_codif_bdm_it"
DATA_DIR = str(DATA_DIR)

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）
DOWNLOAD_TIMEOUT = 120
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
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7',
        'Connection': 'keep-alive'
    })
    return session

def check_vpn_connection(session, max_retries=3, retry_delay=10):
    """检查 VPN 连接是否正常，支持重试"""
    for attempt in range(1, max_retries + 1):
        try:
            logging.info(f"正在检查 VPN 连接... (尝试 {attempt}/{max_retries})")
            response = session.get(TARGET_URL, timeout=15)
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

def get_latest_file_info(session):
    """从网页获取最新的 UCD_HISTO_PRIX 文件信息"""
    try:
        logging.info("正在获取远程文件信息...")
        response = session.get(TARGET_URL, timeout=30)
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 查找 UCD_HISTO_PRIX 文件的下载链接
        links = soup.find_all('a', href=True)
        for link in links:
            href = link['href']
            # 注意：查找 ucd_histo_prix（不是 retro_histo_taux）
            if 'ucd_histo_prix' in href.lower() and '.dbf' in href.lower():
                # 提取文件名，格式如: ucd_histo_prix_00774_20260128.dbf
                match = re.search(r'ucd_histo_prix_(\d+)_(\d{8})\.dbf', href, re.IGNORECASE)
                if match:
                    version = match.group(1)
                    date_str = match.group(2)
                    filename = f"ucd_histo_prix_{version}_{date_str}.dbf"
                    
                    # 构建完整下载 URL
                    if href.startswith('http'):
                        download_url = href
                    else:
                        # 从 href 中提取 filename 参数
                        filename_match = re.search(r'filename=([^&]+)', href)
                        if filename_match:
                            encoded_filename = filename_match.group(1)
                            download_url = f"{DOWNLOAD_BASE_URL}?filename={encoded_filename}"
                        else:
                            download_url = None
                    
                    logging.info(f"✓ 发现远程文件: {filename} (版本: {version}, 日期: {date_str})")
                    return {
                        'filename': filename,
                        'version': version,
                        'date': date_str,
                        'download_url': download_url
                    }
        
        logging.warning("⚠ 未在页面中找到 UCD_HISTO_PRIX 文件链接")
        return None
        
    except Exception as e:
        logging.error(f"✗ 获取文件信息失败: {e}")
        return None

def get_local_latest_version():
    """获取本地最新的文件版本信息"""
    try:
        dbf_files = list(Path(DATA_DIR).glob("ucd_histo_prix_*.dbf"))
        if not dbf_files:
            logging.info("本地没有找到已下载的文件")
            return None
        
        # 按文件名排序，获取最新的
        latest_file = sorted(dbf_files, reverse=True)[0]
        match = re.search(r'ucd_histo_prix_(\d+)_(\d{8})\.dbf', latest_file.name)
        if match:
            local_info = {
                'filename': latest_file.name,
                'version': match.group(1),
                'date': match.group(2),
                'path': str(latest_file)
            }
            logging.info(f"✓ 本地最新版本: {local_info['filename']} (版本: {local_info['version']}, 日期: {local_info['date']})")
            return local_info
        return None
    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return None

def download_file(session, url, save_path):
    """下载文件"""
    try:
        logging.info(f"开始下载文件...")
        logging.info(f"URL: {url}")
        response = session.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True)
        response.raise_for_status()
        
        # 获取文件大小
        total_size = int(response.headers.get('content-length', 0))
        
        # 保存文件
        downloaded_size = 0
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
                downloaded_size += len(chunk)
                if total_size > 0:
                    progress = (downloaded_size / total_size) * 100
                    if downloaded_size % (8192 * 10) == 0:  # 每下载约80KB输出一次
                        logging.info(f"下载进度: {progress:.1f}%")
        
        file_size = os.path.getsize(save_path) / 1024  # KB
        logging.info(f"✓ 下载完成: {os.path.basename(save_path)} ({file_size:.2f} KB)")
        return True
        
    except Exception as e:
        logging.error(f"✗ 下载失败: {e}")
        if os.path.exists(save_path):
            os.remove(save_path)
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
    session = create_session()
    if not check_vpn_connection(session):
        logging.error("任务终止: VPN 连接失败")
        logging.info("=" * 80)
        return
    
    # 3. 获取网站最新文件信息
    remote_info = get_latest_file_info(session)
    if not remote_info:
        logging.error("任务终止: 无法获取远程文件信息")
        logging.info("=" * 80)
        return
    
    # 4. 获取本地最新文件信息
    local_info = get_local_latest_version()
    
    # 5. 比较版本
    need_download = False
    if local_info:
        # 比较版本号和日期
        if (remote_info['version'] > local_info['version'] or 
            (remote_info['version'] == local_info['version'] and remote_info['date'] > local_info['date'])):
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
            if download_file(session, remote_info['download_url'], save_path):
                logging.info(f"✓ 文件已保存至: {save_path}")
                logging.info("✓ 任务完成: 文件下载成功")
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
