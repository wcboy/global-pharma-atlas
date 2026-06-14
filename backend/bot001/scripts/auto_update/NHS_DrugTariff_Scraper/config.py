"""
配置文件
集中管理所有配置项
"""

from pathlib import Path

# ==================== 路径配置 ====================
# 输出目录
OUTPUT_DIR = Path(__file__).parent.parent.parent.parent / "data" / "RAW_DATA" / "UK"  # → BOT001/data/RAW_DATA/UK

# 日志目录
LOG_DIR = Path(__file__).parent / "logs"

# ==================== 文件命名 ====================
# CSV文件命名模板（使用strftime格式）
CSV_FILENAME_TEMPLATE = "002_UK_Raw_{date}.csv"  # {date} 将被替换为 YYYYMMDD

# 日志文件命名模板
LOG_FILENAME_TEMPLATE = "scraper_{datetime}.log"  # {datetime} 将被替换为 YYYYMMDD_HHMMSS

# ==================== 爬虫配置 ====================
# 目标URL模板
BASE_URL = "https://www.drugtariff.nhsbsa.nhs.uk/#/00900628-DC/DC00900289/Part%20VIIIA%20products%20{letter}"

# 要抓取的字母范围
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

# 浏览器配置
HEADLESS_MODE = True  # True=无头模式（不显示浏览器窗口）
WINDOW_SIZE = "1920,1080"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# ==================== 时间配置 ====================
# 页面加载等待时间（秒）
IMPLICIT_WAIT = 10
EXPLICIT_WAIT = 20

# 页面滚动等待时间（秒）
SCROLL_PAUSE_TIME = 2

# 字母切换间隔时间（秒）
LETTER_SWITCH_DELAY = 2

# ==================== 定时任务配置 ====================
# 任务名称
TASK_NAME = "NHS_DrugTariff_Daily_Scraper"

# 任务描述
TASK_DESCRIPTION = "每日自动抓取NHS Drug Tariff Part VIIIA数据"

# 执行时间（24小时制）
SCHEDULED_TIME = "02:00"

# 任务频率（DAILY=每日, WEEKLY=每周, MONTHLY=每月）
SCHEDULE_TYPE = "DAILY"

# ==================== CSV配置 ====================
# CSV字段顺序
CSV_FIELDNAMES = [
    'Drug',
    'Quantity', 
    'Basic_Price_Pence',
    'Category',
    'Letter',
    'Scrape_Date',
    'Scrape_Time'
]

# CSV编码（utf-8-sig 可在Excel中正确显示中文）
CSV_ENCODING = 'utf-8-sig'

# ==================== 日志配置 ====================
# 日志级别（DEBUG, INFO, WARNING, ERROR, CRITICAL）
LOG_LEVEL = "INFO"

# 日志格式
LOG_FORMAT = '%(asctime)s - %(levelname)s - %(message)s'

# 日期格式
DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

# ==================== 重试配置 ====================
# 最大重试次数
MAX_RETRIES = 3

# 重试延迟（秒）
RETRY_DELAY = 5

# ==================== 其他配置 ====================
# 是否保留历史数据（False=每次覆盖同名文件）
KEEP_HISTORY = True

# 数据验证：最小记录数（如果抓取记录少于此数，发出警告）
MIN_EXPECTED_RECORDS = 100

# 是否在完成后发送通知（需要配置邮件服务器）
SEND_NOTIFICATION = False
