# -*- coding: utf-8 -*-
"""
任务名称: TW_NHI_DRUG
功能: 每日检查并下载台湾健保药品数据文件更新
目标网站: https://data.gov.tw/en/datasets/23715
API 地址: https://info.nhi.gov.tw/api/iode0000s01/Dataset?rId=A21030000I-E41001-001
创建日期: 2026-02-04
"""

import os
import re
import time
import logging
import hashlib
from datetime import datetime
from pathlib import Path
import requests
import urllib3

# Suppress InsecureRequestWarning — TW NHI server has a known SSL cert issue
# (missing Subject Key Identifier). This is a government open data API.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==================== 配置区域 ====================
# 任务名称
TASK_NAME = "TW_NHI_DRUG"

# API 地址
API_URL = "https://info.nhi.gov.tw/api/iode0000s01/Dataset?rId=A21030000I-E41001-001"
INFO_URL = "https://data.gov.tw/en/datasets/23715"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 文件保存目录（自动推导相对路径）
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent  # → BOT001/
DATA_DIR = str(BOT_ROOT / "data" / "RAW_DATA" / "TW")
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# 文件名
FILENAME = "A21030000I-E41001-001.csv"

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）- TW API 响应 90MB+，需较长超时
# (connect_timeout, read_timeout) — read 按每 chunk 计算，非总耗时
DOWNLOAD_CONNECT_TIMEOUT = 30
DOWNLOAD_READ_TIMEOUT = 300   # 每块最多等 5 分钟（应对 VPN 抖动）
DOWNLOAD_TIMEOUT = (DOWNLOAD_CONNECT_TIMEOUT, DOWNLOAD_READ_TIMEOUT)

# 流式下载：分块大小 & 最多重试次数（IncompleteRead / ChunkedEncoding 时按 Range 续传）
CHUNK_SIZE = 1024 * 1024          # 1 MB
MAX_DOWNLOAD_RETRIES = 5
RETRY_BACKOFF = 5                 # 秒，指数退避基数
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
            # 测试访问 API
            response = requests.get(API_URL, timeout=10, verify=False)
            if response.status_code == 200:
                logging.info("✓ VPN 连接正常，可以访问目标 API")
                return True
            else:
                logging.warning(f"⚠ API 返回状态码: {response.status_code}")
        except requests.exceptions.RequestException as e:
            logging.warning(f"✗ 连接失败 (尝试 {attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                logging.info(f"等待 {retry_delay} 秒后重试...")
                time.sleep(retry_delay)
    
    logging.error("✗ VPN 连接检查失败，请确保 LetsVPN 已启动")
    return False

def calculate_file_hash(file_path):
    """计算文件的 MD5 哈希值"""
    try:
        md5_hash = hashlib.md5()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(4096), b""):
                md5_hash.update(chunk)
        return md5_hash.hexdigest()
    except Exception as e:
        logging.error(f"✗ 计算文件哈希失败: {e}")
        return None

def get_remote_file_metadata():
    """通过 HEAD 获取远程文件元信息（不下载正文）"""
    try:
        logging.info("正在获取远程文件元信息 (HEAD)...")
        logging.info(f"API URL: {API_URL}")

        # 有些服务器不支持 HEAD，失败时回退到轻量 GET（Range: 0-0）
        try:
            response = requests.head(API_URL, timeout=30, verify=False, allow_redirects=True)
            response.raise_for_status()
        except Exception as head_exc:
            logging.info(f"HEAD 不支持/失败 ({head_exc})，回退 Range 探测")
            response = requests.get(
                API_URL, timeout=30, verify=False, stream=True,
                headers={"Range": "bytes=0-0"},
            )
            response.close()
            response.raise_for_status()

        content_length = response.headers.get('content-length', 0)
        # Range 响应下 content-length 是 1，应看 content-range 的总长
        content_range = response.headers.get('content-range', '')
        if content_range and '/' in content_range:
            total = content_range.rsplit('/', 1)[-1]
            if total.isdigit():
                content_length = total
        last_modified = response.headers.get('last-modified', '')
        etag = response.headers.get('etag', '')
        content_type = response.headers.get('content-type', '')

        file_size = int(content_length) if content_length else 0
        logging.info(f"✓ 远程元信息:")
        logging.info(f"  - 文件大小: {file_size / (1024*1024):.2f} MB")
        logging.info(f"  - 内容类型: {content_type}")
        logging.info(f"  - 最后修改: {last_modified}")
        logging.info(f"  - ETag: {etag}")

        return {
            'size': file_size,
            'last_modified': last_modified,
            'etag': etag,
            'content_type': content_type,
        }
    except Exception as e:
        logging.error(f"✗ 获取远程元信息失败: {e}")
        return None


def download_streaming_with_resume(url, save_path, expected_size=0):
    """流式下载 + Range 续传。IncompleteRead/网络中断时按已写字节续传。"""
    tmp_path = save_path + ".part"
    downloaded = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0

    for attempt in range(1, MAX_DOWNLOAD_RETRIES + 1):
        try:
            headers = {}
            mode = "wb"
            if downloaded > 0:
                headers["Range"] = f"bytes={downloaded}-"
                mode = "ab"
                logging.info(f"🔁 续传: 已下载 {downloaded / (1024*1024):.2f} MB，尝试 {attempt}/{MAX_DOWNLOAD_RETRIES}")
            else:
                logging.info(f"开始流式下载 (尝试 {attempt}/{MAX_DOWNLOAD_RETRIES})...")

            with requests.get(
                url,
                timeout=DOWNLOAD_TIMEOUT,
                verify=False,
                stream=True,
                headers=headers,
            ) as resp:
                # 206 = 断点续传, 200 = 完整响应（服务器不支持 Range）
                if resp.status_code not in (200, 206):
                    resp.raise_for_status()
                if resp.status_code == 200 and downloaded > 0:
                    # 服务器不支持 Range，只能从头来
                    logging.warning("⚠ 服务器忽略 Range，从头下载")
                    downloaded = 0
                    mode = "wb"

                total = expected_size
                if not total:
                    cl = resp.headers.get('content-length')
                    if cl and cl.isdigit():
                        total = int(cl) + downloaded
                last_pct = -1

                with open(tmp_path, mode) as f:
                    for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total:
                            pct = int(downloaded * 100 / total)
                            if pct >= last_pct + 10:
                                logging.info(f"  进度 {pct}%  ({downloaded / (1024*1024):.1f}/{total / (1024*1024):.1f} MB)")
                                last_pct = pct

            # 验证大小
            actual = os.path.getsize(tmp_path)
            if expected_size and actual < expected_size:
                logging.warning(f"⚠ 不完整: {actual}/{expected_size} 字节，准备续传...")
                raise IOError(f"Short read: {actual}/{expected_size}")

            # 原子重命名
            if os.path.exists(save_path):
                os.remove(save_path)
            os.rename(tmp_path, save_path)
            logging.info(f"✓ 下载完成: {actual / (1024*1024):.2f} MB → {os.path.basename(save_path)}")
            return True

        except Exception as e:
            logging.warning(f"✗ 下载中断 (尝试 {attempt}/{MAX_DOWNLOAD_RETRIES}): {e}")
            if attempt < MAX_DOWNLOAD_RETRIES:
                sleep_s = RETRY_BACKOFF * (2 ** (attempt - 1))
                logging.info(f"等待 {sleep_s} 秒后续传...")
                time.sleep(sleep_s)
                # 更新已写字节
                downloaded = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0
            else:
                logging.error(f"✗ 已达最大重试次数，放弃。保留 .part 以便后续恢复")
                return False

    return False

def get_local_file_info():
    """获取本地文件信息"""
    try:
        local_file = os.path.join(DATA_DIR, FILENAME)
        
        if not os.path.exists(local_file):
            logging.info("本地没有找到已下载的文件")
            return None
        
        file_size = os.path.getsize(local_file)
        file_size_kb = file_size / 1024
        file_hash = calculate_file_hash(local_file)
        file_mtime = os.path.getmtime(local_file)
        file_mtime_str = datetime.fromtimestamp(file_mtime).strftime('%Y-%m-%d %H:%M:%S')
        
        logging.info(f"✓ 本地文件信息:")
        logging.info(f"  - 文件大小: {file_size_kb:.2f} KB")
        logging.info(f"  - 修改时间: {file_mtime_str}")
        logging.info(f"  - 文件哈希: {file_hash[:16]}...")
        
        return {
            'path': local_file,
            'size': file_size,
            'hash': file_hash,
            'mtime': file_mtime
        }
        
    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return None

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

    # 3. HEAD 获取远程元信息（不下载正文）
    remote_meta = get_remote_file_metadata()
    if not remote_meta:
        logging.error("任务终止: 无法获取远程文件元信息")
        logging.info("=" * 80)
        return

    # 4. 获取本地文件信息
    local_info = get_local_file_info()

    # 5. 决定是否下载
    save_path = os.path.join(DATA_DIR, FILENAME)
    need_download = True
    if local_info:
        # 先按大小快速判断（比 hash 便宜）
        if remote_meta['size'] and remote_meta['size'] == local_info['size']:
            logging.info("✓ 本地文件与远程大小一致，跳过下载")
            need_download = False
        else:
            logging.info(f"⚠ 大小差异 (remote={remote_meta['size']}, local={local_info['size']})，准备下载")
    else:
        logging.info("本地无文件，准备下载...")

    if not need_download:
        logging.info("✓ 任务完成: 无需更新")
        logging.info("=" * 80)
        return

    # 6. 归档旧文件
    if os.path.exists(save_path):
        mtime = os.path.getmtime(save_path)
        dt = datetime.fromtimestamp(mtime)
        stem, ext = os.path.splitext(FILENAME)
        archive_name = f"{stem}_{dt.strftime('%Y%m%d')}{ext}"
        archive_path = os.path.join(DATA_DIR, archive_name)
        if not os.path.exists(archive_path):
            os.rename(save_path, archive_path)
            logging.info(f"📦 旧文件已归档: {archive_name}")
        else:
            logging.info(f"📦 归档文件已存在，跳过归档: {archive_name}")

    # 7. 流式下载 + 续传
    if download_streaming_with_resume(API_URL, save_path, expected_size=remote_meta['size']):
        logging.info(f"✓ 文件已保存至: {save_path}")
        logging.info("✓ 任务完成: 文件下载成功")
    else:
        logging.error("✗ 任务失败: 多次重试后仍下载失败（保留 .part 可下次续传）")
    
    logging.info("=" * 80)
    logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)

if __name__ == "__main__":
    main()
