"""
NHS Drug Tariff Part VIIIA 数据爬虫
自动抓取A-Z所有产品信息并保存为CSV
"""

import sys
import time
import csv
import logging
from datetime import datetime
from pathlib import Path

# 添加当前目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import config

# 配置路径
OUTPUT_DIR = config.OUTPUT_DIR
LOG_DIR = config.LOG_DIR
LOG_DIR.mkdir(exist_ok=True)

# 配置日志
log_file = LOG_DIR / config.LOG_FILENAME_TEMPLATE.format(
    datetime=datetime.now().strftime('%Y%m%d_%H%M%S')
)
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL),
    format=config.LOG_FORMAT,
    datefmt=config.DATE_FORMAT,
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

class NHSDrugTariffScraper:
    """NHS Drug Tariff 爬虫类"""
    
    BASE_URL = config.BASE_URL
    LETTERS = config.LETTERS
    
    def __init__(self, headless=True):
        """初始化爬虫"""
        self.headless = headless
        self.driver = None
        self.all_data = []
        
    def setup_driver(self):
        """配置Chrome驱动"""
        chrome_options = Options()
        if self.headless:
            chrome_options.add_argument('--headless')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')
        chrome_options.add_argument('--disable-gpu')
        chrome_options.add_argument(f'--window-size={config.WINDOW_SIZE}')
        chrome_options.add_argument(f'--user-agent={config.USER_AGENT}')
        
        self.driver = webdriver.Chrome(options=chrome_options)
        self.driver.implicitly_wait(config.IMPLICIT_WAIT)
        logging.info("Chrome驱动初始化完成")
        
    def scroll_to_bottom(self):
        """滚动到页面底部以加载所有内容"""
        last_height = self.driver.execute_script("return document.body.scrollHeight")
        
        while True:
            # 滚动到底部
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(config.SCROLL_PAUSE_TIME)  # 等待加载
            
            # 计算新的滚动高度并与上次滚动高度进行比较
            new_height = self.driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height
            
    def extract_table_data(self, letter):
        """提取当前页面的表格数据"""
        try:
            # 等待表格加载
            WebDriverWait(self.driver, config.EXPLICIT_WAIT).until(
                EC.presence_of_element_located((By.TAG_NAME, "table"))
            )
            
            # 滚动加载所有内容
            logging.info(f"正在滚动加载字母 {letter} 的完整内容...")
            self.scroll_to_bottom()
            
            # 查找表格
            table = self.driver.find_element(By.TAG_NAME, "table")
            
            # 提取表头
            headers = []
            thead = table.find_element(By.TAG_NAME, "thead")
            header_cells = thead.find_elements(By.TAG_NAME, "th")
            for cell in header_cells:
                headers.append(cell.text.strip())
            
            logging.info(f"表头: {headers}")
            
            # 提取数据行
            tbody = table.find_element(By.TAG_NAME, "tbody")
            rows = tbody.find_elements(By.TAG_NAME, "tr")
            
            page_data = []
            for row in rows:
                cells = row.find_elements(By.TAG_NAME, "td")
                if len(cells) >= 4:  # 确保有足够的列
                    row_data = {
                        'Drug': cells[0].text.strip(),
                        'Quantity': cells[1].text.strip(),
                        'Basic_Price_Pence': cells[2].text.strip(),
                        'Category': cells[3].text.strip(),
                        'Letter': letter,
                        'Scrape_Date': datetime.now().strftime('%Y-%m-%d'),
                        'Scrape_Time': datetime.now().strftime('%H:%M:%S')
                    }
                    page_data.append(row_data)
            
            logging.info(f"字母 {letter}: 提取了 {len(page_data)} 条记录")
            return page_data
            
        except TimeoutException:
            logging.error(f"字母 {letter}: 页面加载超时")
            return []
        except NoSuchElementException as e:
            logging.error(f"字母 {letter}: 未找到表格元素 - {e}")
            return []
        except Exception as e:
            logging.error(f"字母 {letter}: 数据提取失败 - {e}")
            return []
    
    def scrape_letter(self, letter):
        """抓取指定字母的数据"""
        url = self.BASE_URL.format(letter)
        logging.info(f"正在访问: {url}")
        
        try:
            self.driver.get(url)
            time.sleep(3)  # 等待页面加载
            
            data = self.extract_table_data(letter)
            self.all_data.extend(data)
            
            return len(data)
            
        except Exception as e:
            logging.error(f"字母 {letter} 抓取失败: {e}")
            return 0
    
    def scrape_all(self):
        """抓取A-Z所有字母的数据"""
        logging.info("=" * 60)
        logging.info("开始抓取NHS Drug Tariff Part VIIIA数据")
        logging.info("=" * 60)
        
        self.setup_driver()
        
        total_records = 0
        success_count = 0
        
        try:
            for letter in self.LETTERS:
                logging.info(f"\n处理字母: {letter} ({self.LETTERS.index(letter) + 1}/{len(self.LETTERS)})")
                count = self.scrape_letter(letter)
                
                if count > 0:
                    success_count += 1
                    total_records += count
                
                time.sleep(config.LETTER_SWITCH_DELAY)  # 避免请求过快
            
            logging.info("\n" + "=" * 60)
            logging.info(f"抓取完成! 成功: {success_count}/{len(self.LETTERS)} 个字母")
            logging.info(f"总记录数: {total_records}")
            logging.info("=" * 60)
            
        finally:
            if self.driver:
                self.driver.quit()
                logging.info("浏览器已关闭")
    
    def save_to_csv(self):
        """保存数据到CSV文件"""
        if not self.all_data:
            logging.warning("没有数据可保存")
            return None
        
        # 生成文件名
        date_str = datetime.now().strftime('%Y%m%d')
        filename = config.CSV_FILENAME_TEMPLATE.format(date=date_str)
        filepath = OUTPUT_DIR / filename
        
        # 确保输出目录存在
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        
        # 写入CSV
        try:
            with open(filepath, 'w', newline='', encoding=config.CSV_ENCODING) as f:
                writer = csv.DictWriter(f, fieldnames=config.CSV_FIELDNAMES)
                writer.writeheader()
                writer.writerows(self.all_data)
            
            logging.info(f"数据已保存到: {filepath}")
            logging.info(f"文件大小: {filepath.stat().st_size / 1024:.2f} KB")
            
            # 数据验证
            if len(self.all_data) < config.MIN_EXPECTED_RECORDS:
                logging.warning(f"记录数({len(self.all_data)})少于预期({config.MIN_EXPECTED_RECORDS})")
            
            return filepath
            
        except Exception as e:
            logging.error(f"保存CSV失败: {e}")
            return None

def main():
    """主函数"""
    start_time = time.time()
    
    try:
        scraper = NHSDrugTariffScraper(headless=config.HEADLESS_MODE)
        scraper.scrape_all()
        filepath = scraper.save_to_csv()
        
        elapsed_time = time.time() - start_time
        logging.info(f"\n总耗时: {elapsed_time:.2f} 秒")
        
        if filepath:
            print(f"\n✓ 数据抓取成功!")
            print(f"✓ 文件位置: {filepath}")
            print(f"✓ 记录数量: {len(scraper.all_data)}")
        else:
            print("\n✗ 数据保存失败")
            
    except Exception as e:
        logging.error(f"程序执行失败: {e}")
        print(f"\n✗ 执行失败: {e}")

if __name__ == "__main__":
    main()
