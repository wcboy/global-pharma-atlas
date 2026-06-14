#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BfArM Festbeträge 自动更新脚本
功能：
1. 自动检查 BfArM 网站上的 Festbeträge PDF 文件更新
2. 下载新文件到指定目录
3. 解压 ZIP 文件（如果需要）
4. 记录下载历史和日志
"""

import os
import sys
import json
import time
import logging
import requests
from datetime import datetime
from pathlib import Path
from bs4 import BeautifulSoup
import zipfile
import subprocess

# 配置路径
SCRIPT_DIR = Path(__file__).parent
CONFIG_FILE = SCRIPT_DIR / "config.json"
PDF_LINKS_FILE = SCRIPT_DIR / "pdf_links.json"
LOG_FILE = SCRIPT_DIR / "update_log.txt"
DOWNLOAD_DIR = Path(SCRIPT_DIR).parent.parent.parent / "data" / "RAW_DATA" / "DE"  # → BOT001/data/RAW_DATA/DE

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


class FestbetraegeUpdater:
    """Festbeträge 文件更新器"""
    
    def __init__(self):
        self.config = self.load_config()
        self.pdf_links = self.load_pdf_links()
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
    def load_config(self):
        """加载配置文件"""
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            return {}
    
    def save_config(self):
        """保存配置文件"""
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"保存配置文件失败: {e}")
    
    def load_pdf_links(self):
        """加载 PDF 链接数据"""
        try:
            with open(PDF_LINKS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载 PDF 链接文件失败: {e}")
            return {}
    
    def check_vpn_connection(self):
        """检查 VPN 连接状态"""
        try:
            # 尝试访问目标网站
            response = self.session.get(
                "https://www.bfarm.de",
                timeout=10
            )
            if response.status_code == 200:
                logger.info("✓ 网络连接正常")
                return True
            else:
                logger.warning(f"网站访问异常，状态码: {response.status_code}")
                return False
        except Exception as e:
            logger.error(f"✗ 网络连接失败: {e}")
            logger.info("请确保 LetsVPN 已启动并连接")
            return False
    
    def download_file(self, url, filename, year):
        """下载单个 PDF 文件"""
        try:
            # 创建年份子目录
            year_dir = DOWNLOAD_DIR / str(year)
            year_dir.mkdir(parents=True, exist_ok=True)
            
            file_path = year_dir / filename
            
            # 如果文件已存在，跳过
            if file_path.exists():
                logger.info(f"  文件已存在，跳过: {filename}")
                return True
            
            logger.info(f"  正在下载: {filename}")
            
            # 下载文件
            response = self.session.get(url, timeout=60, stream=True)
            response.raise_for_status()
            
            # 保存文件
            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            file_size = file_path.stat().st_size / (1024 * 1024)  # MB
            logger.info(f"  ✓ 下载完成: {filename} ({file_size:.2f} MB)")
            
            # 记录到配置
            if filename not in self.config.get('downloaded_files', []):
                if 'downloaded_files' not in self.config:
                    self.config['downloaded_files'] = []
                self.config['downloaded_files'].append({
                    'filename': filename,
                    'date': datetime.now().isoformat(),
                    'year': year
                })
            
            return True
            
        except Exception as e:
            logger.error(f"  ✗ 下载失败 {filename}: {e}")
            return False
    
    def extract_zip_if_needed(self, file_path):
        """如果是 ZIP 文件则解压"""
        try:
            if file_path.suffix.lower() == '.zip':
                extract_dir = file_path.parent / file_path.stem
                extract_dir.mkdir(exist_ok=True)
                
                with zipfile.ZipFile(file_path, 'r') as zip_ref:
                    zip_ref.extractall(extract_dir)
                
                logger.info(f"  ✓ 解压完成: {file_path.name}")
                return True
        except Exception as e:
            logger.error(f"  ✗ 解压失败 {file_path.name}: {e}")
            return False
    
    def download_historical_files(self):
        """下载历史文件（2024-2026）"""
        logger.info("=" * 60)
        logger.info("开始下载历史文件")
        logger.info("=" * 60)
        
        total_files = 0
        downloaded_files = 0
        
        for year, files in self.pdf_links.items():
            logger.info(f"\n处理 {year} 年文件 ({len(files)} 个)")
            
            for file_info in files:
                total_files += 1
                url = file_info['url']
                filename = file_info['filename']
                
                if self.download_file(url, filename, year):
                    downloaded_files += 1
                
                # 避免请求过快
                time.sleep(1)
        
        logger.info("\n" + "=" * 60)
        logger.info(f"历史文件下载完成: {downloaded_files}/{total_files}")
        logger.info("=" * 60)
        
        return downloaded_files, total_files
    
    def scrape_latest_files(self):
        """爬取网站获取最新文件列表"""
        try:
            url = "https://www.bfarm.de/DE/Arzneimittel/Arzneimittelinformationen/Festbetraege-und-Zuzahlungen/Festbetraege/Archiv/_node.html"
            
            logger.info("正在检查网站更新...")
            response = self.session.get(url, timeout=30)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # 查找所有 PDF 链接
            pdf_links = []
            for link in soup.find_all('a', href=True):
                href = link['href']
                if 'festbetraege' in href.lower() and '.pdf' in href.lower():
                    # 构建完整 URL
                    if not href.startswith('http'):
                        href = 'https://www.bfarm.de' + href
                    
                    # 提取文件名和日期
                    filename = href.split('/')[-1].split('?')[0]
                    
                    pdf_links.append({
                        'url': href,
                        'filename': filename,
                        'text': link.get_text(strip=True)
                    })
            
            logger.info(f"发现 {len(pdf_links)} 个 PDF 文件链接")
            return pdf_links
            
        except Exception as e:
            logger.error(f"爬取网站失败: {e}")
            return []
    
    def check_for_updates(self):
        """检查并下载新文件"""
        logger.info("\n" + "=" * 60)
        logger.info("检查更新")
        logger.info("=" * 60)
        
        latest_files = self.scrape_latest_files()
        
        if not latest_files:
            logger.warning("未能获取最新文件列表")
            return
        
        # 获取已下载文件列表
        downloaded_filenames = [
            f['filename'] for f in self.config.get('downloaded_files', [])
        ]
        
        # 检查新文件
        new_files = []
        for file_info in latest_files:
            if file_info['filename'] not in downloaded_filenames:
                new_files.append(file_info)
        
        if new_files:
            logger.info(f"发现 {len(new_files)} 个新文件")
            
            for file_info in new_files:
                # 从文件名提取年份
                filename = file_info['filename']
                year = filename.split('-')[1][:4] if '-' in filename else '2026'
                
                self.download_file(
                    file_info['url'],
                    file_info['filename'],
                    year
                )
                time.sleep(1)
        else:
            logger.info("没有发现新文件")
        
        # 更新最后检查时间
        self.config['last_check_time'] = datetime.now().isoformat()
        self.save_config()
    
    def run(self, mode='update'):
        """运行更新器
        
        Args:
            mode: 'update' - 检查更新, 'download_all' - 下载所有历史文件
        """
        logger.info("\n" + "=" * 60)
        logger.info("BfArM Festbeträge 自动更新器")
        logger.info(f"运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info("=" * 60)
        
        # 检查网络连接
        if not self.check_vpn_connection():
            logger.error("请先启动 LetsVPN 并确保网络连接正常")
            return False
        
        # 创建下载目录
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        
        try:
            if mode == 'download_all':
                # 下载所有历史文件
                self.download_historical_files()
            else:
                # 检查更新
                self.check_for_updates()
            
            self.save_config()
            logger.info("\n任务完成！")
            return True
            
        except Exception as e:
            logger.error(f"运行出错: {e}")
            import traceback
            traceback.print_exc()
            return False


def main():
    """主函数"""
    updater = FestbetraegeUpdater()
    
    # 检查命令行参数
    if len(sys.argv) > 1:
        mode = sys.argv[1]
    else:
        # 默认先下载所有历史文件
        mode = 'download_all'
    
    updater.run(mode=mode)


if __name__ == "__main__":
    main()
