#!/usr/bin/env python3
"""
医疗器械招标平台爬取模块
==========================

专门用于从医疗器械招标平台 (ylqxzb.com) 获取集采政策URL。

该平台收录了历次医疗器械集采的政策目录和网址信息，
通过登录后在政策详情页点击"信息来源"可获取原始政策URL。

使用流程:
1. 登录平台 (Playwright CDP)
2. 搜索关键词 (省份 + 品种 + 集采)
3. 定位政策目录
4. 获取原始URL
5. 返回给E2执行标准爬取

配置:
    环境变量 YLQXZB_CREDENTIALS: JSON格式的登录凭据
    {
        "username": "xxx",
        "password": "xxx"
    }

Usage:
    from ylqxzb_scraper import YlqxzbScraper

    scraper = YlqxzbScraper()
    await scraper.login()
    urls = await scraper.search_policy("四川", "口腔种植体", "集中带量采购")
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

logger = logging.getLogger("ylqxzb_scraper")


@dataclass
class PolicySearchResult:
    """政策搜索结果"""
    title: str
    project_name: str  # 集采项目名称
    platform_url: str  # 平台详情页URL
    source_url: Optional[str] = None  # 原始政策URL (需登录获取)
    publish_date: Optional[str] = None
    province: Optional[str] = None
    category: Optional[str] = None  # 品种类别
    status: str = "pending"  # pending, found, not_found, error


@dataclass
class YlqxzbConfig:
    """平台配置"""
    base_url: str = "https://www.ylqxzb.com"
    login_url: str = "https://www.ylqxzb.com/login.html"
    search_url: str = "https://www.ylqxzb.com/ZbProject/index.html"
    project_detail_url: str = "https://www.ylqxzb.com/ZbProject/detail.html"

    # 登录凭据
    credentials_env: str = "YLQXZB_CREDENTIALS"

    # 会话缓存
    session_cache_path: str = "data/.ylqxzb_session.json"
    session_timeout_hours: int = 24

    # 爬取配置
    page_timeout_ms: int = 30000
    search_delay_sec: float = 2.0


class YlqxzbScraper:
    """
    医疗器械招标平台爬取器

    使用Playwright CDP模式进行自动化操作，支持:
    - 自动登录 (会话缓存)
    - 政策搜索
    - 原始URL提取
    - 批量处理

    Example:
        >>> scraper = YlqxzbScraper()
        >>> await scraper.login()
        >>> results = await scraper.search_policy(
        ...     province="四川",
        ...     category="口腔种植体",
        ...     keywords="集中带量采购"
        ... )
        >>> for r in results:
        ...     print(f"{r.title}: {r.source_url}")
    """

    def __init__(
        self,
        config: Optional[YlqxzbConfig] = None,
        headless: bool = True,
    ):
        """
        初始化爬取器

        Args:
            config: 平台配置
            headless: 是否无头模式运行
        """
        self.config = config or YlqxzbConfig()
        self.headless = headless

        # 状态
        self.browser = None
        self.context = None
        self.page = None
        self.is_logged_in = False

        # 加载凭据
        self.credentials = self._load_credentials()

        # 会话缓存路径
        self.session_cache = Path(self.config.session_cache_path)

        logger.info(f"YlqxzbScraper initialized, headless={headless}")

    def _load_credentials(self) -> Dict[str, str]:
        """从环境变量加载登录凭据"""
        creds_json = os.environ.get(self.config.credentials_env, "{}")
        try:
            return json.loads(creds_json)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse {self.config.credentials_env}")
            return {}

    async def _init_browser(self) -> None:
        """初始化浏览器"""
        if self.browser is not None:
            return

        try:
            from playwright.async_api import async_playwright

            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(
                headless=self.headless
            )
            self.context = await self.browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            )
            self.page = await self.context.new_page()

            logger.debug("Browser initialized")

        except ImportError:
            raise RuntimeError("playwright not installed. Run: pip install playwright && playwright install chromium")

    async def _load_session(self) -> bool:
        """尝试从缓存加载会话"""
        if not self.session_cache.exists():
            return False

        try:
            session_data = json.loads(self.session_cache.read_text(encoding="utf-8"))

            # 检查会话是否过期
            saved_at = datetime.fromisoformat(session_data.get("saved_at", ""))
            age_hours = (datetime.now(timezone.utc) - saved_at).total_seconds() / 3600

            if age_hours > self.config.session_timeout_hours:
                logger.debug("Session cache expired")
                return False

            # 加载cookies
            cookies = session_data.get("cookies", [])
            if cookies:
                await self.context.add_cookies(cookies)
                self.is_logged_in = True
                logger.info("Session loaded from cache")
                return True

        except Exception as e:
            logger.warning(f"Failed to load session: {e}")

        return False

    async def _save_session(self) -> None:
        """保存会话到缓存"""
        if not self.context:
            return

        try:
            cookies = await self.context.cookies()
            session_data = {
                "cookies": cookies,
                "saved_at": datetime.now(timezone.utc).isoformat(),
            }

            self.session_cache.parent.mkdir(parents=True, exist_ok=True)
            self.session_cache.write_text(
                json.dumps(session_data, indent=2),
                encoding="utf-8"
            )
            logger.debug("Session saved to cache")

        except Exception as e:
            logger.warning(f"Failed to save session: {e}")

    async def login(self, force: bool = False) -> bool:
        """
        登录平台

        Args:
            force: 强制重新登录

        Returns:
            True if login successful
        """
        await self._init_browser()

        # 尝试从缓存加载
        if not force and await self._load_session():
            return True

        if not self.credentials:
            logger.error("No credentials found. Set YLQXZB_CREDENTIALS environment variable.")
            return False

        logger.info("Logging in to ylqxzb.com...")

        try:
            # 访问登录页
            await self.page.goto(self.config.login_url, timeout=self.config.page_timeout_ms)
            await self.page.wait_for_load_state("networkidle")

            # 填写登录表单
            username = self.credentials.get("username", "")
            password = self.credentials.get("password", "")

            # 查找输入框 (选择器可能需要根据实际页面调整)
            await self.page.fill('input[name="username"]', username)
            await self.page.fill('input[name="password"]', password)

            # 点击登录按钮
            await self.page.click('button[type="submit"], .login-btn')

            # 等待登录完成
            await self.page.wait_for_url("**/index.html**", timeout=10000)

            self.is_logged_in = True
            await self._save_session()

            logger.info("Login successful")
            return True

        except Exception as e:
            logger.error(f"Login failed: {e}")
            return False

    async def search_policy(
        self,
        province: str,
        category: str,
        keywords: str = "集中带量采购",
        max_results: int = 10,
    ) -> List[PolicySearchResult]:
        """
        搜索政策

        Args:
            province: 省份名称
            category: 品种类别 (如 "口腔种植体")
            keywords: 搜索关键词
            max_results: 最大结果数

        Returns:
            政策搜索结果列表
        """
        if not self.is_logged_in:
            await self.login()

        if not self.is_logged_in:
            logger.error("Not logged in, cannot search")
            return []

        logger.info(f"Searching: {province} {category} {keywords}")

        results = []

        try:
            # 访问搜索页面
            await self.page.goto(self.config.search_url, timeout=self.config.page_timeout_ms)
            await self.page.wait_for_load_state("networkidle")

            # 构建搜索关键词
            search_query = f"{province} {category} {keywords}"

            # 输入搜索词
            search_input = await self.page.query_selector('input[type="text"], input.search-input')
            if search_input:
                await search_input.fill(search_query)
                await asyncio.sleep(self.config.search_delay_sec)

                # 点击搜索按钮
                search_btn = await self.page.query_selector('button.search-btn, .search-button')
                if search_btn:
                    await search_btn.click()
                    await self.page.wait_for_load_state("networkidle")

            # 解析搜索结果
            result_items = await self.page.query_selector_all('.result-item, .policy-item, tr[data-id]')

            for i, item in enumerate(result_items[:max_results]):
                result = await self._parse_search_result(item, province, category)
                if result:
                    results.append(result)

            logger.info(f"Found {len(results)} results")

        except Exception as e:
            logger.error(f"Search failed: {e}")

        return results

    async def _parse_search_result(
        self,
        item_element,
        province: str,
        category: str,
    ) -> Optional[PolicySearchResult]:
        """解析单个搜索结果"""
        try:
            # 获取标题
            title_elem = await item_element.query_selector('.title, td:first-child a')
            title = await title_elem.inner_text() if title_elem else ""

            # 获取详情页链接
            link_elem = await item_element.query_selector('a[href*="detail"]')
            platform_url = await link_elem.get_attribute("href") if link_elem else ""

            if platform_url and not platform_url.startswith("http"):
                platform_url = f"{self.config.base_url}{platform_url}"

            # 获取发布日期
            date_elem = await item_element.query_selector('.date, td:nth-child(3)')
            publish_date = await date_elem.inner_text() if date_elem else ""

            return PolicySearchResult(
                title=title.strip(),
                project_name=title.strip(),
                platform_url=platform_url,
                publish_date=publish_date.strip(),
                province=province,
                category=category,
                status="found",
            )

        except Exception as e:
            logger.debug(f"Failed to parse result: {e}")
            return None

    async def get_source_url(
        self,
        result: PolicySearchResult,
    ) -> Optional[str]:
        """
        获取政策的原始URL

        需要访问详情页，点击"信息来源"按钮获取

        Args:
            result: 搜索结果

        Returns:
            原始政策URL
        """
        if not result.platform_url:
            return None

        if not self.is_logged_in:
            await self.login()

        logger.debug(f"Getting source URL for: {result.title}")

        try:
            # 访问详情页
            await self.page.goto(result.platform_url, timeout=self.config.page_timeout_ms)
            await self.page.wait_for_load_state("networkidle")

            # 查找"信息来源"按钮或链接
            source_btn = await self.page.query_selector(
                '.source-link, .info-source, button:has-text("信息来源"), a:has-text("来源")'
            )

            if source_btn:
                # 点击按钮
                await source_btn.click()
                await asyncio.sleep(1)

                # 获取弹出的URL
                # 可能在新窗口、弹窗或页面元素中
                source_url_elem = await self.page.query_selector(
                    '.source-url, .modal-url, input[type="text"][value*="http"]'
                )

                if source_url_elem:
                    source_url = await source_url_elem.get_attribute("value")
                    if not source_url:
                        source_url = await source_url_elem.inner_text()

                    if source_url and source_url.startswith("http"):
                        result.source_url = source_url.strip()
                        logger.info(f"Found source URL: {result.source_url}")
                        return result.source_url

            # 尝试从页面内容中提取URL
            page_content = await self.page.content()
            urls = re.findall(r'https?://[^\s<>"]+\.gov\.cn[^\s<>"]*', page_content)

            if urls:
                result.source_url = urls[0]
                logger.info(f"Extracted source URL from page: {result.source_url}")
                return result.source_url

            logger.warning(f"No source URL found for: {result.title}")
            result.status = "not_found"

        except Exception as e:
            logger.error(f"Failed to get source URL: {e}")
            result.status = "error"

        return None

    async def batch_search(
        self,
        queries: List[Tuple[str, str, str]],  # (province, category, keywords)
        get_source: bool = True,
    ) -> List[PolicySearchResult]:
        """
        批量搜索

        Args:
            queries: 查询列表 [(province, category, keywords), ...]
            get_source: 是否获取原始URL

        Returns:
            所有搜索结果
        """
        all_results = []

        for province, category, keywords in queries:
            results = await self.search_policy(province, category, keywords)

            if get_source:
                for result in results:
                    await self.get_source_url(result)
                    await asyncio.sleep(self.config.search_delay_sec)

            all_results.extend(results)

        return all_results

    async def close(self) -> None:
        """关闭浏览器"""
        if self.browser:
            await self.browser.close()
            self.browser = None
            self.context = None
            self.page = None
            self.is_logged_in = False
            logger.debug("Browser closed")

    async def __aenter__(self):
        """异步上下文管理器入口"""
        await self._init_browser()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        await self.close()


# 同步包装器
class YlqxzbScraperSync:
    """
    同步版本的爬取器

    用于在不支持asyncio的环境中使用

    Example:
        >>> with YlqxzbScraperSync() as scraper:
        ...     scraper.login()
        ...     results = scraper.search_policy("四川", "口腔种植体")
    """

    def __init__(self, config: Optional[YlqxzbConfig] = None, headless: bool = True):
        self.async_scraper = YlqxzbScraper(config, headless)

    def login(self, force: bool = False) -> bool:
        """登录"""
        return asyncio.run(self.async_scraper.login(force))

    def search_policy(
        self,
        province: str,
        category: str,
        keywords: str = "集中带量采购",
        max_results: int = 10,
    ) -> List[PolicySearchResult]:
        """搜索政策"""
        return asyncio.run(
            self.async_scraper.search_policy(province, category, keywords, max_results)
        )

    def get_source_url(self, result: PolicySearchResult) -> Optional[str]:
        """获取原始URL"""
        return asyncio.run(self.async_scraper.get_source_url(result))

    def close(self):
        """关闭"""
        asyncio.run(self.async_scraper.close())

    def __enter__(self):
        asyncio.run(self.async_scraper._init_browser())
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# CLI入口
def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description="医疗器械招标平台爬取器")
    parser.add_argument("--province", required=True, help="省份名称")
    parser.add_argument("--category", required=True, help="品种类别")
    parser.add_argument("--keywords", default="集中带量采购", help="搜索关键词")
    parser.add_argument("--get-source", action="store_true", help="获取原始URL")
    parser.add_argument("--headless", action="store_true", default=True, help="无头模式")
    parser.add_argument("--output", help="输出文件路径")

    args = parser.parse_args()

    async def run():
        async with YlqxzbScraper(headless=args.headless) as scraper:
            await scraper.login()
            results = await scraper.search_policy(
                args.province,
                args.category,
                args.keywords
            )

            if args.get_source:
                for result in results:
                    await scraper.get_source_url(result)

            return results

    results = asyncio.run(run())

    # 输出结果
    output = []
    for r in results:
        output.append({
            "title": r.title,
            "platform_url": r.platform_url,
            "source_url": r.source_url,
            "province": r.province,
            "category": r.category,
            "status": r.status,
        })

    if args.output:
        Path(args.output).write_text(
            json.dumps(output, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        print(f"Results saved to {args.output}")
    else:
        print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
