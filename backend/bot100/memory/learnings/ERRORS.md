# ERRORS
> Last consolidated: 20260401_163601

[ERR-20260408-001] **False Positive: batch_scrape.py marked 404 pages as "completed"**
- Scope: Affected 6+ provinces (anhui, shanghai, jiangxi, liaoning, tianjin, chongqing, hubei, gansu)
- Root Cause: `batch_scrape.py` checks only `os.path.exists(md_file)` after MinerU extraction, not content validity. MinerU happily parses error pages into valid .md files.
- Fix: Add content validation function:
```python
def validate_md_content(filepath):
    """Return True if file has real policy content, not error pages."""
    if not os.path.exists(filepath): return False
    size = os.path.getsize(filepath)
    if size < 200: return False
    with open(filepath, 'r') as f:
        first_line = f.readline().strip().lower()
    poison_words = ['404', 'not found', 'error', '找不到', '已撤稿', '已删除', '页面不存在']
    return not any(w in first_line for w in poison_words)
```
- Status: Fixed manually (re-scraped with alternate URLs). Validation NOT yet integrated into batch_scrape.py.

[ERR-20260408-002] **DNS Resolution Failure: Chongqing `ybj.cq.gov.cn`**
- Error: `Unable to determine IP address from host name ybj.cq.gov.cn`
- Context: Domain appears to have migrated or been taken offline. Chongqing medical insurance bureau may have consolidated under a different portal.
- Fix: Need to search for current Chongqing 医保局 domain and re-scrape.

[ERR-20260408-003] **Shandong Province URL 404**
- Error: Original provincial URL returned HTTP 404
- Context: The provincial drug procurement platform (`ggzyjyzx.shandong.gov.cn`) uses dynamic JS rendering, making direct URL scraping impossible.
- Fix: Used municipal transfer document from Linyi (临沂) as substitute. For full fidelity, would need Playwright-based scraping of the procurement platform.

[ERR-20260408-004] **Zhejiang MinerU Extraction Empty**
- Error: MinerU returned valid response but with no extractable content
- Context: Original Zhejiang URL may have been a redirect or JavaScript-dependent page
- Fix: Switched to direct announcement URL `http://ybj.zj.gov.cn/art/2023/4/18/art_1229225636_5102250.html`

[ERR-20260408-005] **Silent Failure: Empty .md files (hubei=1B, gansu=1B)**
- Error: Some provinces produced 1-byte .md files (just a newline) without raising any error in the pipeline
- Root Cause: MinerU extraction returned a valid ZIP but the main content area was empty (likely a JavaScript-rendered page with no SSR content)
- Fix: Must add file size > threshold check in the pipeline's success criteria

[ERR-20260408-006] **LLM Prompt Template Crash: Python str.format() vs JSON Braces**
- Error: `KeyError` when calling `prompt_template.format(province=..., content=...)`
- Root Cause: JSON output template inside the prompt contains `{"field": "value"}` which Python interprets as format variable placeholders
- Fix: Replace all `{field_name}` in prompt template with `__FIELD_NAME__`, then use chained `.replace("__FIELD_NAME__", actual_value)`. Validated: 32/32 provinces, 0 format errors.
- Status: Fixed in `llm_extract_v2.py`

[ERR-20260408-007] **Context Truncation: 3 Provinces Silently Clipped at 12000 char Limit**
- Error: 宁夏 (14421 chars), 重庆 (12678 chars), 湖南合并文件 (15879 chars) submitted to LLM after being truncated to 12000 chars
- Root Cause: Hardcoded truncation limit in `llm_extract_v2.py` without surveying actual file size distribution
- Impact: Potentially missed tail clauses (procurement_cycle, continuation_agreement often appear at document end)
- Fix: Raised truncation limit to 20000 chars, max_tokens to 4096 (deepseek-v3.2 supports 32k context window)
- Lesson: ALWAYS run `wc -c` on all source files before setting truncation threshold. Use max_size × 1.3 formula.
- Status: Fixed in `llm_extract_v2.py`, re-extraction completed successfully 32/32

[ERR-20260408-008] **API Provider Failures: Google AI SDK + OpenRouter Both Blocked**
- Error 1: `google.generativeai` SDK requires `GOOGLE_API_KEY` env var which was empty in the BOT100 environment
- Error 2: OpenRouter returned `403: This model is not available in your region` for deepseek-v3
- Impact: Lost ~45 minutes debugging two dead-end API providers before finding working alternative
- Fix: Standardized on ModelArts MaaS (华为云) with `urllib.request` + `ssl.CERT_NONE`. Zero external dependencies.
- Lesson: For China-mainland execution environments, always try ModelArts/Baidu Qianfan FIRST. OpenRouter and Google SDKs have frequent region restrictions.
- Status: ModelArts is now the default and only provider in `llm_extract_v2.py`

[ERR-20260408-009] **Cross-Province Hallucination: Xinjiang Corps → "Inner Mongolia"**
- Error: `issuing_authority` for 新疆兵团 was filled with "内蒙古自治区医疗保障局" (wrong province)
- Root Cause: The LLM confused similar-sounding western provinces. Low temperature (0.05) prevents hallucination for empty fields but does NOT prevent cross-contamination for factual fields
- Fix (needed): Add post-processing validation: `province` field from filename MUST match province keyword in `issuing_authority`. Flag mismatches for manual review.
- Status: Known issue, not yet auto-fixed. Manually corrected in v2 JSON output.
