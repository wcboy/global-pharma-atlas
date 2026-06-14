# -*- coding: utf-8 -*-
"""
任务名称: US_CMS_DRUG - 修复脚本
功能: 检查并重新下载解压失败的文件
创建日期: 2026-02-05
"""

import os
import logging
import zipfile
from pathlib import Path
import requests
from bs4 import BeautifulSoup
import re
import time

# 配置
DATA_DIR = r"C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\US"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "fix_downloads.log")
BASE_URL = "https://www.cms.gov"

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

def check_zip_file(zip_path):
    """检查 ZIP 文件是否有效"""
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # 测试 ZIP 文件完整性
            bad_file = zip_ref.testzip()
            if bad_file:
                return False, f"损坏的文件: {bad_file}"
            return True, "OK"
    except zipfile.BadZipFile:
        return False, "不是有效的 ZIP 文件"
    except Exception as e:
        return False, str(e)

def is_html_file(file_path):
    """检查文件是否是 HTML 文件（许可协议页面）"""
    try:
        with open(file_path, 'rb') as f:
            first_bytes = f.read(100)
            # 检查是否以 HTML 标签开头
            if b'<!DOCTYPE' in first_bytes or b'<html' in first_bytes or b'<HTML' in first_bytes:
                return True
        return False
    except:
        return False

def handle_license_page(url, session):
    """处理许可协议页面"""
    try:
        logging.info("  处理许可协议页面...")
        
        # 访问许可协议页面
        response = session.get(url, timeout=30)
        
        # 检查是否是许可协议页面
        if 'license/ama' not in response.url:
            # 不是许可协议页面，直接返回
            return response
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 方法1：查找 "I Accept" 按钮或链接
        accept_button = soup.find('a', {'class': re.compile(r'.*accept.*', re.IGNORECASE)})
        if not accept_button:
            accept_button = soup.find('button', {'class': re.compile(r'.*accept.*', re.IGNORECASE)})
        if not accept_button:
            accept_button = soup.find('a', string=re.compile(r'.*accept.*', re.IGNORECASE))
        
        if accept_button:
            accept_url = accept_button.get('href')
            if accept_url:
                if not accept_url.startswith('http'):
                    accept_url = BASE_URL + accept_url
                logging.info(f"  找到 Accept 链接: {accept_url}")
                response = session.get(accept_url, timeout=30, stream=True)
                return response
        
        # 方法2：查找表单
        form = soup.find('form')
        if form:
            action = form.get('action', '')
            if not action.startswith('http'):
                action = BASE_URL + action if action.startswith('/') else BASE_URL + '/' + action
            
            # 收集表单数据
            form_data = {}
            for input_tag in form.find_all('input'):
                name = input_tag.get('name')
                value = input_tag.get('value', '')
                if name:
                    form_data[name] = value
            
            # 添加 accept 参数
            form_data['accept'] = 'I Accept'
            
            logging.info(f"  提交表单到: {action}")
            response = session.post(action, data=form_data, timeout=30, stream=True, allow_redirects=True)
            return response
        
        # 方法3：从 URL 参数中提取文件路径并直接访问
        file_param = re.search(r'file=([^&]+)', url)
        if file_param:
            file_path = file_param.group(1)
            # URL 解码
            from urllib.parse import unquote
            file_path = unquote(file_path)
            real_url = BASE_URL + file_path
            logging.info(f"  从 URL 提取文件路径: {real_url}")
            
            # 尝试直接访问（带上 accept 参数）
            real_url_with_accept = real_url + '?accept=true'
            response = session.get(real_url_with_accept, timeout=30, stream=True, allow_redirects=True)
            
            # 如果还是 HTML，尝试不带参数
            if 'text/html' in response.headers.get('content-type', ''):
                response = session.get(real_url, timeout=30, stream=True, allow_redirects=True)
            
            return response
        
        logging.warning("  无法自动处理许可协议页面")
        return None
        
    except Exception as e:
        logging.error(f"  处理许可协议失败: {e}")
        return None

def download_file_with_license_handling(url, save_path):
    """下载文件（处理许可协议）"""
    try:
        logging.info(f"  下载 URL: {url}")
        
        # 创建会话
        session = requests.Session()
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        }
        session.headers.update(headers)
        
        # 首次请求
        response = session.get(url, timeout=30, stream=True, allow_redirects=True)
        
        # 检查是否是许可协议页面
        content_type = response.headers.get('content-type', '')
        if 'text/html' in content_type or 'license/ama' in response.url:
            logging.info("  检测到许可协议页面")
            response = handle_license_page(response.url, session)
            if not response:
                return False
        
        # 再次检查内容类型
        content_type = response.headers.get('content-type', '')
        if 'text/html' in content_type:
            # 仍然是 HTML，尝试读取内容查找真实链接
            html_content = response.text
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # 查找下载链接
            download_link = soup.find('a', string=re.compile(r'download', re.IGNORECASE))
            if not download_link:
                download_link = soup.find('a', {'class': re.compile(r'download', re.IGNORECASE)})
            
            if download_link:
                download_url = download_link.get('href')
                if download_url:
                    if not download_url.startswith('http'):
                        download_url = BASE_URL + download_url
                    logging.info(f"  找到下载链接: {download_url}")
                    response = session.get(download_url, timeout=180, stream=True)
        
        # 验证是否是 ZIP 文件
        first_chunk = next(response.iter_content(chunk_size=4), b'')
        if not first_chunk.startswith(b'PK'):
            logging.error("  下载的不是 ZIP 文件")
            return False
        
        # 保存文件
        total_size = int(response.headers.get('content-length', 0))
        downloaded_size = len(first_chunk)
        
        with open(save_path, 'wb') as f:
            f.write(first_chunk)
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded_size += len(chunk)
        
        # 验证文件
        if os.path.getsize(save_path) < 100:
            logging.error("  文件太小")
            os.remove(save_path)
            return False
        
        # 验证 ZIP
        try:
            with zipfile.ZipFile(save_path, 'r') as test_zip:
                test_zip.testzip()
            file_size = os.path.getsize(save_path) / (1024 * 1024)
            logging.info(f"  ✓ 下载成功: {file_size:.2f} MB")
            return True
        except:
            logging.error("  ZIP 文件损坏")
            os.remove(save_path)
            return False
            
    except Exception as e:
        logging.error(f"  下载失败: {e}")
        if os.path.exists(save_path):
            os.remove(save_path)
        return False

def extract_zip(zip_path, extract_dir):
    """解压 ZIP 文件"""
    try:
        zip_name = Path(zip_path).stem
        target_dir = os.path.join(extract_dir, zip_name)
        os.makedirs(target_dir, exist_ok=True)
        
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            file_list = zip_ref.namelist()
            zip_ref.extractall(target_dir)
        
        logging.info(f"  ✓ 解压完成: {len(file_list)} 个文件")
        return True
    except Exception as e:
        logging.error(f"  解压失败: {e}")
        return False

def get_original_url_from_filename(filename):
    """根据文件名构造原始下载 URL"""
    # CMS 文件的 URL 模式
    base_url = "https://www.cms.gov/files/zip/"
    return base_url + filename

def main():
    """主函数"""
    logging.info("=" * 80)
    logging.info("开始检查并修复下载失败的文件")
    logging.info("=" * 80)
    
    # 获取所有 ZIP 文件
    zip_files = list(Path(DATA_DIR).glob("*.zip"))
    logging.info(f"找到 {len(zip_files)} 个 ZIP 文件")
    
    bad_files = []
    html_files = []
    
    # 检查每个文件
    logging.info("\n检查文件完整性...")
    for zip_file in zip_files:
        # 检查是否是 HTML 文件
        if is_html_file(zip_file):
            html_files.append(zip_file)
            logging.warning(f"✗ HTML 文件: {zip_file.name}")
            continue
        
        # 检查 ZIP 完整性
        is_valid, message = check_zip_file(zip_file)
        if not is_valid:
            bad_files.append(zip_file)
            logging.warning(f"✗ 损坏文件: {zip_file.name} - {message}")
    
    total_bad = len(bad_files) + len(html_files)
    
    if total_bad == 0:
        logging.info("\n✓ 所有文件都是有效的！")
        return
    
    logging.info(f"\n发现 {total_bad} 个问题文件:")
    logging.info(f"  - HTML 文件（许可协议页面）: {len(html_files)}")
    logging.info(f"  - 损坏的 ZIP 文件: {len(bad_files)}")
    
    # 合并需要重新下载的文件
    files_to_fix = html_files + bad_files
    
    logging.info("\n开始重新下载...")
    success_count = 0
    
    for idx, file_path in enumerate(files_to_fix, 1):
        filename = file_path.name
        logging.info("=" * 80)
        logging.info(f"[{idx}/{len(files_to_fix)}] 处理: {filename}")
        
        # 删除旧文件
        try:
            os.remove(file_path)
            logging.info("  已删除旧文件")
        except:
            pass
        
        # 构造下载 URL
        download_url = get_original_url_from_filename(filename)
        
        # 重新下载
        if download_file_with_license_handling(download_url, str(file_path)):
            success_count += 1
            
            # 解压
            extract_zip(str(file_path), DATA_DIR)
        
        # 每 5 个文件休息一下
        if idx % 5 == 0 and idx < len(files_to_fix):
            logging.info("  休息 2 秒...")
            time.sleep(2)
    
    logging.info("=" * 80)
    logging.info(f"修复完成:")
    logging.info(f"  - 需要修复: {len(files_to_fix)} 个文件")
    logging.info(f"  - 修复成功: {success_count} 个文件")
    logging.info(f"  - 修复失败: {len(files_to_fix) - success_count} 个文件")
    logging.info("=" * 80)

if __name__ == "__main__":
    main()
