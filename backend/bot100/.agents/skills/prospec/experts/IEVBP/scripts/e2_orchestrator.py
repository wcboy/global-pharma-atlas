#!/usr/bin/env python3
"""
E2 Orchestrator — Province-Level Parallel Execution
====================================================

Manages E2 Collector's batch-based province processing with:
- Batch scheduling (6 batches × 6 provinces)
- asyncio-based concurrent crawling
- LLM extraction coordination (serial within batch)
- E5 mid-check hook integration
- Checkpoint/resume support

Usage:
    from e2_orchestrator import E2Orchestrator

    orchestrator = E2Orchestrator(
        project_path="/path/to/project",
        config_path="pipeline.json"
    )
    orchestrator.run()
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("e2_orchestrator")


@dataclass
class BatchConfig:
    """Configuration for batch execution."""
    batch_size: int = 6
    max_concurrent_crawl: int = 5
    inter_request_delay_sec: float = 3.0
    llm_mode: str = "serial_within_batch"
    llm_provider: str = "modelarts_maas"
    llm_model: str = "deepseek-v3.2"
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.05
    content_truncation_chars: int = 20000


@dataclass
class ProvinceResult:
    """Result of processing a single province."""
    province: str
    status: str  # "success", "failed", "needs_manual_review"
    md_path: Optional[Path] = None
    json_entry: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    search_attempts: int = 0
    extraction_gap: bool = False


@dataclass
class BatchResult:
    """Result of processing a batch."""
    batch_id: int
    provinces: List[str]
    results: List[ProvinceResult] = field(default_factory=list)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    e5_midcheck_triggered: bool = False
    e5_midcheck_passed: bool = False

    @property
    def success_count(self) -> int:
        return sum(1 for r in self.results if r.status == "success")

    @property
    def failure_count(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")


class E2Orchestrator:
    """
    E2 Collector Orchestrator - Manages province-level parallel execution.

    This class coordinates the execution of E2's three stages:
    - S1_SCRAPING: Fetch policy documents from provinces
    - S2_CLEANING: Clean and standardize HTML/Markdown
    - S3_LLM_EXTRACTION: Extract structured fields using LLM

    The orchestrator supports:
    - Batch-based execution with configurable batch size
    - Concurrent crawling within batches
    - Serial LLM extraction within batches
    - E5 mid-check hooks after each batch
    - Checkpoint/resume for crash recovery

    Example:
        >>> orchestrator = E2Orchestrator(
        ...     project_path="/path/to/project",
        ...     provinces=["beijing", "shanghai", "guangdong"]
        ... )
        >>> orchestrator.run()
    """

    # Default batch assignments (6 batches × 6 provinces)
    DEFAULT_BATCHES = [
        ["北京", "天津", "河北", "山西", "内蒙古", "辽宁"],
        ["吉林", "黑龙江", "上海", "江苏", "浙江", "安徽"],
        ["福建", "江西", "山东", "河南", "湖北", "湖南"],
        ["广东", "广西", "海南", "重庆", "四川", "贵州"],
        ["云南", "西藏", "陕西", "甘肃", "青海", "宁夏"],
        ["新疆", "兵团"],
    ]

    def __init__(
        self,
        project_path: str,
        provinces: Optional[List[str]] = None,
        config: Optional[BatchConfig] = None,
        checkpoint_enabled: bool = True,
    ):
        """
        Initialize E2 Orchestrator.

        Args:
            project_path: Path to the project directory
            provinces: List of provinces to process (default: all 32)
            config: Batch configuration
            checkpoint_enabled: Enable checkpoint/resume
        """
        self.project_path = Path(project_path)
        self.provinces = provinces or self._get_all_provinces()
        self.config = config or BatchConfig()
        self.checkpoint_enabled = checkpoint_enabled

        # State
        self.completed_batches: List[int] = []
        self.current_batch: Optional[int] = None
        self.results: Dict[str, ProvinceResult] = {}
        self.checkpoint_data: Dict[str, Any] = {}

        # Load checkpoint if exists
        if self.checkpoint_enabled:
            self._load_checkpoint()

        logger.info(
            f"E2Orchestrator initialized: {len(self.provinces)} provinces, "
            f"batch_size={self.config.batch_size}"
        )

    def _get_all_provinces(self) -> List[str]:
        """Get all 32 provinces from region_list.json or default."""
        region_path = self.project_path / "region_list.json"
        if region_path.exists():
            try:
                data = json.loads(region_path.read_text(encoding="utf-8"))
                return data.get("provinces", [])
            except Exception:
                pass
        return [p for batch in self.DEFAULT_BATCHES for p in batch]

    def _get_batches(self) -> List[List[str]]:
        """Split provinces into batches."""
        batches = []
        for i in range(0, len(self.provinces), self.config.batch_size):
            batch = self.provinces[i:i + self.config.batch_size]
            batches.append(batch)
        return batches

    def _load_checkpoint(self) -> None:
        """Load checkpoint from file."""
        checkpoint_path = self.project_path / ".e2_checkpoint.json"
        if checkpoint_path.exists():
            try:
                data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                self.completed_batches = data.get("completed_batches", [])
                self.results = {
                    k: ProvinceResult(**v)
                    for k, v in data.get("results", {}).items()
                }
                self.checkpoint_data = data
                logger.info(
                    f"Loaded checkpoint: {len(self.completed_batches)} batches completed, "
                    f"{len(self.results)} provinces processed"
                )
            except Exception as e:
                logger.warning(f"Failed to load checkpoint: {e}")

    def _save_checkpoint(self) -> None:
        """Save checkpoint to file."""
        if not self.checkpoint_enabled:
            return

        checkpoint_path = self.project_path / ".e2_checkpoint.json"
        data = {
            "completed_batches": self.completed_batches,
            "current_batch": self.current_batch,
            "results": {k: v.__dict__ for k, v in self.results.items()},
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Convert Path objects to strings
        for k, v in data["results"].items():
            if v.get("md_path"):
                v["md_path"] = str(v["md_path"])

        checkpoint_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        logger.debug(f"Checkpoint saved: {checkpoint_path}")

    def run(self, start_batch: Optional[int] = None) -> Dict[str, Any]:
        """
        Run the complete E2 pipeline.

        Args:
            start_batch: Batch to start from (default: resume from checkpoint)

        Returns:
            Summary dict with results
        """
        batches = self._get_batches()
        total_batches = len(batches)

        logger.info(f"Starting E2 pipeline: {total_batches} batches")

        # Determine starting batch
        if start_batch is not None:
            start_idx = start_batch
        elif self.completed_batches:
            start_idx = max(self.completed_batches) + 1
        else:
            start_idx = 0

        # Process batches
        for batch_idx in range(start_idx, total_batches):
            batch_provinces = batches[batch_idx]
            self.current_batch = batch_idx

            logger.info(
                f"Processing Batch {batch_idx + 1}/{total_batches}: "
                f"{', '.join(batch_provinces[:3])}..."
            )

            # Execute batch
            batch_result = self._execute_batch(batch_idx, batch_provinces)

            # Save checkpoint after each batch
            self.completed_batches.append(batch_idx)
            self._save_checkpoint()

            # Trigger E5 mid-check
            if self._should_trigger_e5_midcheck(batch_idx):
                logger.info(f"Triggering E5 mid-check after batch {batch_idx + 1}")
                midcheck_passed = self._trigger_e5_midcheck(batch_result)
                batch_result.e5_midcheck_triggered = True
                batch_result.e5_midcheck_passed = midcheck_passed

                if not midcheck_passed:
                    logger.warning(
                        f"E5 mid-check failed for batch {batch_idx + 1}. "
                        f"Pausing for review."
                    )
                    break

        # Generate final report
        summary = self._generate_summary()
        logger.info(f"E2 pipeline complete: {summary['success_count']}/{len(self.provinces)} provinces successful")

        return summary

    def _execute_batch(
        self,
        batch_idx: int,
        provinces: List[str],
    ) -> BatchResult:
        """
        Execute a single batch of provinces.

        Args:
            batch_idx: Batch index
            provinces: List of provinces in this batch

        Returns:
            BatchResult with processing outcomes
        """
        result = BatchResult(
            batch_id=batch_idx,
            provinces=provinces,
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        # Stage 1: Concurrent crawling
        logger.info(f"Batch {batch_idx + 1}: Starting concurrent crawling")
        crawl_results = asyncio.run(self._crawl_provinces(provinces))

        # Stage 2: Cleaning (can be parallel)
        logger.info(f"Batch {batch_idx + 1}: Starting cleaning")
        clean_results = self._clean_provinces(crawl_results)

        # Stage 3: LLM extraction (serial within batch)
        logger.info(f"Batch {batch_idx + 1}: Starting LLM extraction")
        extraction_results = self._extract_provinces(clean_results)

        # Compile results
        for province in provinces:
            prov_result = extraction_results.get(province, ProvinceResult(
                province=province,
                status="failed",
                error="Not processed"
            ))
            result.results.append(prov_result)
            self.results[province] = prov_result

        result.completed_at = datetime.now(timezone.utc).isoformat()
        return result

    async def _crawl_provinces(
        self,
        provinces: List[str],
    ) -> Dict[str, ProvinceResult]:
        """
        Crawl policy documents for provinces concurrently.

        Args:
            provinces: List of provinces to crawl

        Returns:
            Dict mapping province to crawl result
        """
        semaphore = asyncio.Semaphore(self.config.max_concurrent_crawl)
        results = {}

        async def crawl_one(province: str) -> tuple[str, ProvinceResult]:
            async with semaphore:
                # Add delay between requests
                await asyncio.sleep(self.config.inter_request_delay_sec)

                # Import and use the province worker
                result = await self._crawl_single_province(province)
                return province, result

        # Run concurrent crawling
        tasks = [crawl_one(p) for p in provinces]
        completed = await asyncio.gather(*tasks, return_exceptions=True)

        for item in completed:
            if isinstance(item, Exception):
                logger.error(f"Crawl task failed: {item}")
            else:
                province, result = item
                results[province] = result

        return results

    async def _crawl_single_province(self, province: str) -> ProvinceResult:
        """
        Crawl a single province's policy document.

        This method implements the 3-tier fetching strategy:
        1. curl_cffi (fastest)
        2. requests (fallback)
        3. Playwright (for JS-rendered pages)

        Args:
            province: Province name

        Returns:
            ProvinceResult with crawl outcome
        """
        from pathlib import Path
        import sys

        # Add project to path
        sys.path.insert(0, str(self.project_path))

        try:
            # Import decision functions
            from decision_functions import rank_urls, validate_md_content, decide_url_fallback

            # Step 1: URL Discovery (would use Qianfan API in production)
            # For now, use placeholder
            url = await self._discover_province_url(province)

            if not url:
                return ProvinceResult(
                    province=province,
                    status="needs_manual_review",
                    error="URL discovery failed"
                )

            # Step 2: Fetch content (3-tier)
            content = await self._fetch_content(url)

            if not content:
                return ProvinceResult(
                    province=province,
                    status="failed",
                    error="Content fetch failed"
                )

            # Step 3: Save to file
            md_path = self.project_path / "data" / "raw" / province / f"{province}.md"
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(content, encoding="utf-8")

            # Step 4: Validate content
            validation = validate_md_content(str(md_path))

            if validation.is_valid:
                return ProvinceResult(
                    province=province,
                    status="success",
                    md_path=md_path,
                )
            else:
                return ProvinceResult(
                    province=province,
                    status="failed",
                    md_path=md_path,
                    error=validation.failure_reason,
                )

        except Exception as e:
            logger.error(f"Error crawling {province}: {e}")
            return ProvinceResult(
                province=province,
                status="failed",
                error=str(e),
            )

    async def _discover_province_url(self, province: str) -> Optional[str]:
        """
        Discover the policy URL for a province.

        Uses Qianfan API for URL discovery with fallback to search.

        Args:
            province: Province name

        Returns:
            URL if found, None otherwise
        """
        # This would integrate with qianfan_search_urls.py
        # For now, return a placeholder
        logger.debug(f"Discovering URL for {province}")
        # TODO: Implement actual URL discovery
        return None

    async def _fetch_content(self, url: str) -> Optional[str]:
        """
        Fetch content from URL using 3-tier strategy.

        Args:
            url: URL to fetch

        Returns:
            Content string if successful, None otherwise
        """
        # This would integrate with incremental_scraper.py
        # For now, return None
        logger.debug(f"Fetching content from {url}")
        # TODO: Implement actual content fetching
        return None

    def _clean_provinces(
        self,
        crawl_results: Dict[str, ProvinceResult],
    ) -> Dict[str, ProvinceResult]:
        """
        Clean crawled content for all provinces.

        Args:
            crawl_results: Results from crawling

        Returns:
            Updated results with cleaning status
        """
        for province, result in crawl_results.items():
            if result.status == "success" and result.md_path:
                # Apply cleaning rules
                cleaned = self._clean_single_file(result.md_path)
                if not cleaned:
                    result.status = "failed"
                    result.error = "Cleaning failed"

        return crawl_results

    def _clean_single_file(self, md_path: Path) -> bool:
        """
        Clean a single Markdown file.

        Applies cleaning_playbook rules:
        - Remove HTML tags (except tables)
        - Preserve Markdown pipe-tables
        - Remove navigation/ads
        - Standardize paragraphs

        Args:
            md_path: Path to the Markdown file

        Returns:
            True if successful, False otherwise
        """
        try:
            content = md_path.read_text(encoding="utf-8")

            # Apply cleaning rules (simplified)
            import re

            # Remove script/style tags
            content = re.sub(r'<script[^>]*>.*?</script>', '', content, flags=re.DOTALL)
            content = re.sub(r'<style[^>]*>.*?</style>', '', content, flags=re.DOTALL)

            # Remove remaining HTML tags (but preserve table structure)
            # content = re.sub(r'<(?!/?(?:table|tr|td|th|thead|tbody)[\s>])[^>]+>', '', content)

            # Remove multiple blank lines
            content = re.sub(r'\n{3,}', '\n\n', content)

            # Write back
            md_path.write_text(content.strip(), encoding="utf-8")
            return True

        except Exception as e:
            logger.error(f"Error cleaning {md_path}: {e}")
            return False

    def _extract_provinces(
        self,
        clean_results: Dict[str, ProvinceResult],
    ) -> Dict[str, ProvinceResult]:
        """
        Extract structured fields using LLM.

        This is done serially within a batch to avoid rate limits.

        Args:
            clean_results: Results from cleaning

        Returns:
            Updated results with extraction data
        """
        for province, result in clean_results.items():
            if result.status == "success" and result.md_path:
                # Extract fields using LLM
                extraction = self._extract_single_province(result.md_path, province)
                result.json_entry = extraction

                if extraction:
                    # Check for gaps
                    from decision_functions import classify_gap_type
                    gap = classify_gap_type(extraction)

                    if gap["gap_type"] in ("CRITICAL_GAP", "EMPTY_EXTRACTION"):
                        result.extraction_gap = True
                        result.search_attempts = 0
                else:
                    result.status = "failed"
                    result.error = "LLM extraction failed"

        return clean_results

    def _extract_single_province(
        self,
        md_path: Path,
        province: str,
    ) -> Optional[Dict[str, Any]]:
        """
        Extract structured fields from a single province's document.

        Uses deepseek-v3.2 via ModelArts MaaS.

        Args:
            md_path: Path to the Markdown file
            province: Province name

        Returns:
            Extracted fields dict if successful, None otherwise
        """
        # This would integrate with LLM provider
        # For now, return None
        logger.debug(f"Extracting fields from {md_path}")
        # TODO: Implement actual LLM extraction
        return None

    def _should_trigger_e5_midcheck(self, batch_idx: int) -> bool:
        """
        Determine if E5 mid-check should be triggered.

        Args:
            batch_idx: Current batch index

        Returns:
            True if mid-check should be triggered
        """
        # Trigger after every batch by default
        return True

    def _trigger_e5_midcheck(self, batch_result: BatchResult) -> bool:
        """
        Trigger E5 mid-check for a batch.

        Args:
            batch_result: Result of the batch

        Returns:
            True if mid-check passed, False otherwise
        """
        from bot100.nanospecter import NanoSpecter

        try:
            specter = NanoSpecter(
                expert_id="IEVBP",
                project_path=str(self.project_path),
            )

            # Run verification for batch milestone
            result = specter.verify(
                milestone_id=f"batch-{batch_result.batch_id}-complete",
                mode="checkpoint",
                context={
                    "provinces": batch_result.provinces,
                    "batch_results": [r.__dict__ for r in batch_result.results],
                }
            )

            return result.overall_status.value in ("PASS", "WARN")

        except Exception as e:
            logger.error(f"E5 mid-check failed: {e}")
            return False

    def _generate_summary(self) -> Dict[str, Any]:
        """Generate summary of all results."""
        success = sum(1 for r in self.results.values() if r.status == "success")
        failed = sum(1 for r in self.results.values() if r.status == "failed")
        manual = sum(1 for r in self.results.values() if r.status == "needs_manual_review")

        return {
            "total_provinces": len(self.provinces),
            "success_count": success,
            "failure_count": failed,
            "manual_review_count": manual,
            "completed_batches": len(self.completed_batches),
            "results": {k: v.__dict__ for k, v in self.results.items()},
        }


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="E2 Orchestrator - Province-Level Parallel Execution")
    parser.add_argument("project_path", help="Path to the project directory")
    parser.add_argument("--provinces", nargs="+", help="Specific provinces to process")
    parser.add_argument("--batch-size", type=int, default=6, help="Batch size")
    parser.add_argument("--start-batch", type=int, help="Batch to start from")
    parser.add_argument("--no-checkpoint", action="store_true", help="Disable checkpointing")
    parser.add_argument("--test-batch", action="store_true", help="Run test batch with 2 provinces")

    args = parser.parse_args()

    # Handle test mode
    if args.test_batch:
        args.provinces = ["beijing", "shanghai"]
        args.batch_size = 2

    config = BatchConfig(batch_size=args.batch_size)

    orchestrator = E2Orchestrator(
        project_path=args.project_path,
        provinces=args.provinces,
        config=config,
        checkpoint_enabled=not args.no_checkpoint,
    )

    summary = orchestrator.run(start_batch=args.start_batch)

    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
