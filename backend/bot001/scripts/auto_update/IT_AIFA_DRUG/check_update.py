# -*- coding: utf-8 -*-
"""
任务名称: IT_AIFA_DRUG
功能: 每日检查并下载意大利药品管理局（AIFA）药品列表更新
目标网站: https://www.aifa.gov.it/web/guest/liste-dei-farmaci
创建日期: 2026-02-05
"""

import os
import re
import time
import logging
from datetime import datetime
from pathlib import Path
import requests
import urllib3
from bs4 import BeautifulSoup

# ==================== 配置区域 ====================
# 任务名称
TASK_NAME = "IT_AIFA_DRUG"

# 目标网站
TARGET_URL = "https://www.aifa.gov.it/web/guest/liste-dei-farmaci"
BASE_URL = "https://www.aifa.gov.it"

# 日志目录（配置文件目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 文件保存目录（自动推导相对路径）
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent  # → BOT001/
DATA_DIR = str(BOT_ROOT / "data" / "RAW_DATA" / "IT" / "data")
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# 监控的文件类型
# 格式：(文件类型标识, 文件名模式)
MONITOR_FILES = [
    ("Classe_A", r"Classe_A_per_nome_commerciale_(\d{2})-(\d{2})-(\d{4})\.csv"),
    ("Classe_H", r"Classe_H_per_nome_commerciale_(\d{2})-(\d{2})-(\d{4})\.csv"),
]

# VPN 连接等待时间（秒）
VPN_WAIT_TIME = 5

# 下载超时时间（秒）
DOWNLOAD_TIMEOUT = 120
# ==================================================

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

# 设置日志
os.makedirs(DATA_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler()],
)


def get_with_cert_fallback(url, **kwargs):
    """GET with normal TLS verification, falling back only for AIFA chain issues."""
    try:
        return requests.get(url, **kwargs)
    except requests.exceptions.SSLError as e:
        if "aifa.gov.it" not in url:
            raise
        logging.warning(f"⚠ AIFA 证书链校验失败，改用 verify=False 重试: {e}")
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        retry_kwargs = dict(kwargs)
        retry_kwargs["verify"] = False
        return requests.get(url, **retry_kwargs)


def check_vpn_connection(max_retries=3, retry_delay=10):
    """检查 VPN 连接是否正常，支持重试"""
    for attempt in range(1, max_retries + 1):
        try:
            logging.info(f"正在检查 VPN 连接... (尝试 {attempt}/{max_retries})")
            response = get_with_cert_fallback(TARGET_URL, headers=REQUEST_HEADERS, timeout=10)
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
    """从网页获取最新的文件信息"""
    try:
        logging.info("正在获取远程文件列表...")
        response = get_with_cert_fallback(TARGET_URL, headers=REQUEST_HEADERS, timeout=30)
        response.encoding = "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")

        # 查找所有链接
        links = soup.find_all("a", href=True)
        found_files = {}

        for file_type, pattern in MONITOR_FILES:
            for link in links:
                href = link["href"]

                # 匹配文件名模式
                match = re.search(pattern, href)
                if match:
                    day = match.group(1)
                    month = match.group(2)
                    year = match.group(3)
                    date_str = f"{day}-{month}-{year}"
                    filename = f"{file_type}_per_nome_commerciale_{date_str}.csv"

                    # 构建完整下载 URL
                    if href.startswith("http"):
                        download_url = href
                    else:
                        download_url = (
                            BASE_URL + href if href.startswith("/") else BASE_URL + "/" + href
                        )

                    # 保存最新的文件（按日期排序）
                    if file_type not in found_files:
                        found_files[file_type] = {
                            "filename": filename,
                            "date": date_str,
                            "year": year,
                            "month": month,
                            "day": day,
                            "download_url": download_url,
                            "type": file_type,
                        }
                    else:
                        # 比较日期，保留最新的
                        existing_date = f"{found_files[file_type]['year']}{found_files[file_type]['month']}{found_files[file_type]['day']}"
                        new_date = f"{year}{month}{day}"
                        if new_date > existing_date:
                            found_files[file_type] = {
                                "filename": filename,
                                "date": date_str,
                                "year": year,
                                "month": month,
                                "day": day,
                                "download_url": download_url,
                                "type": file_type,
                            }

        if not found_files:
            logging.warning("⚠ 未在页面中找到符合条件的文件")
            return []

        files_list = list(found_files.values())
        logging.info(f"✓ 发现 {len(files_list)} 个文件:")
        for f in files_list:
            logging.info(f"  - {f['filename']} ({f['type']}, 日期: {f['date']})")

        return files_list

    except Exception as e:
        logging.error(f"✗ 获取文件列表失败: {e}")
        return []


def get_local_files():
    """获取本地已下载的文件信息"""
    try:
        local_files = {}

        for file_type, pattern in MONITOR_FILES:
            csv_files = list(Path(DATA_DIR).glob(f"{file_type}_per_nome_commerciale_*.csv"))

            if csv_files:
                # 找到最新的文件。AIFA 文件名使用 DD-MM-YYYY，不能按文件名排序。
                latest_match = None
                latest_file = None
                latest_date_key = ""
                for candidate in csv_files:
                    match = re.search(pattern, candidate.name)
                    if not match:
                        continue
                    day = match.group(1)
                    month = match.group(2)
                    year = match.group(3)
                    date_key = f"{year}{month}{day}"
                    if date_key > latest_date_key:
                        latest_file = candidate
                        latest_match = match
                        latest_date_key = date_key

                match = latest_match
                if match:
                    day = match.group(1)
                    month = match.group(2)
                    year = match.group(3)
                    date_str = f"{day}-{month}-{year}"

                    local_files[file_type] = {
                        "filename": latest_file.name,
                        "date": date_str,
                        "year": year,
                        "month": month,
                        "day": day,
                        "path": str(latest_file),
                    }

        if not local_files:
            logging.info("本地没有找到已下载的文件")
            return {}

        logging.info(f"✓ 本地已有 {len(local_files)} 个文件:")
        for file_type, info in local_files.items():
            logging.info(f"  - {info['filename']} ({file_type}, 日期: {info['date']})")

        return local_files

    except Exception as e:
        logging.error(f"✗ 读取本地文件失败: {e}")
        return {}


def download_file(url, save_path):
    """下载文件"""
    try:
        logging.info("开始下载文件...")
        logging.info(f"URL: {url}")
        response = get_with_cert_fallback(
            url, headers=REQUEST_HEADERS, timeout=DOWNLOAD_TIMEOUT, stream=True
        )
        response.raise_for_status()

        # 获取文件大小
        total_size = int(response.headers.get("content-length", 0))
        total_kb = total_size / 1024
        logging.info(f"文件大小: {total_kb:.2f} KB")

        # 保存文件
        with open(save_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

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

    # 4. 获取本地文件信息
    local_files = get_local_files()

    # 5. 找出需要下载的新文件
    new_files = []
    for remote_file in remote_files:
        file_type = remote_file["type"]

        if file_type not in local_files:
            # 本地没有此类型的文件
            logging.info(f"⚠ {file_type}: 本地无文件，需要下载")
            new_files.append(remote_file)
        else:
            # 比较日期
            remote_date = f"{remote_file['year']}{remote_file['month']}{remote_file['day']}"
            local_date = f"{local_files[file_type]['year']}{local_files[file_type]['month']}{local_files[file_type]['day']}"

            if remote_date > local_date:
                logging.info(
                    f"⚠ {file_type}: 发现新版本 ({remote_file['date']} > {local_files[file_type]['date']})"
                )
                new_files.append(remote_file)
            else:
                logging.info(
                    f"✓ {file_type}: 本地文件已是最新版本 ({local_files[file_type]['date']})"
                )

    if not new_files:
        logging.info("✓ 所有文件已是最新，无需下载")
        logging.info("=" * 80)
        logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logging.info("=" * 80)
        return

    logging.info(f"⚠ 发现 {len(new_files)} 个文件需要下载:")
    for f in new_files:
        logging.info(f"  - {f['filename']}")

    # 6. 下载新文件
    download_count = 0
    for file_info in new_files:
        save_path = os.path.join(DATA_DIR, file_info["filename"])

        logging.info("-" * 80)
        logging.info(f"正在处理: {file_info['filename']}")

        if download_file(file_info["download_url"], save_path):
            download_count += 1
            logging.info(f"✓ 文件已保存至: {save_path}")
        else:
            logging.error(f"✗ 文件下载失败: {file_info['filename']}")

    logging.info("=" * 80)
    if download_count > 0:
        logging.info(f"✓ 任务完成: 成功下载 {download_count} 个文件")
    else:
        logging.error("✗ 任务失败: 没有文件下载成功")
    logging.info(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 80)


if __name__ == "__main__":
    main()
