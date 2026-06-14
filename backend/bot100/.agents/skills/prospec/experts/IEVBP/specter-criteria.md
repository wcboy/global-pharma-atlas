# Specter Criteria — IEVBP Expert

> Auto-generated from E5 quality gates + pipeline.json
> Can be manually extended with expert-specific rules

## S1_SCRAPING Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S1-M1 | Batch started | harness.json status | in_progress |
| S1-M2 | Province files created | test -f data/raw/{prov}/{prov}.md | ≥80% provinces |
| S1-M3 | Content validated | validate_md_content() | All files ≥200B |
| S1-M4 | No poison words | grep check | 0 occurrences |
| S1-M5 | Batch complete | scrape_progress.json | completed/needs_manual_review |

## S2_CLEANING Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S2-M1 | No HTML tags | grep -c '<' | 0 |
| S2-M2 | Tables preserved | grep -c '|' | ≥1 per file |
| S2-M3 | File sizes maintained | stat check | No 50%+ reduction |

## S3_LLM_EXTRACTION Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S3-M1 | JSON valid | json.loads() | 100% success |
| S3-M2 | Province consistency | authority check | 100% match |
| S3-M3 | Critical fields filled | gap classification | ≥80% complete |
| S3-M4 | No hallucination | cross-province dedup | No duplicates |
| S3-M5 | Search fallback complete | completion_report.md | All gaps addressed |

## S4_DATABASE_CONSTRUCTION Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S4-M1 | Database created | test -f analysis_db.sqlite | exists |
| S4-M2 | Panel data generated | test -f panel_data.csv | exists |
| S4-M3 | Schema documented | test -f schema_design.md | exists |

## S5_ITS_MODELING Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S5-M1 | Regression results | test -f regression_results.csv | exists |
| S5-M2 | Diagnostics complete | test -f model_diagnostics.md | exists |
| S5-M3 | Coefficients valid | CSV row count | ≥4 coefficients |

## S6_VISUALIZATION Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S6-M1 | ITS plot generated | test -f its_plot.png | exists |
| S6-M2 | DPI correct | PIL check | ≥300 DPI |
| S6-M3 | Dimensions correct | PIL check | 12×6 inch |

## S7_REPORT Milestones

| ID | Check | Method | Threshold |
|----|-------|--------|-----------|
| S7-M1 | Report generated | test -f final_report.md | exists |
| S7-M2 | Appendix exists | test -d appendix/ | exists |
| S7-M3 | Report length | wc -l | ≥500 lines |

## Interrupt Rules

| Suspicion Level | Action |
|-----------------|--------|
| 0-5 | Continue, log warnings |
| 6-9 | Pause batch, request E5 review |
| 10-14 | Soft interrupt, block stage |
| 15 | Hard interrupt, escalate to human |

## Knowledge References

- [ERR-001] Empty file detection
- [ERR-005] File size threshold
- [ERR-009] Authority mismatch
- [ERR-010] Hallucination detection
- [F007] OCR fallback needed
- [LRN-008] Truncation threshold
- [LRN-002] URL decay rate
- [LRN-003] Archive fallback

## Check Functions Reference

### validate_md_content()
Checks:
1. File exists
2. Size ≥ 200B
3. First line has no poison words (404, not found, error, 找不到, 已撤稿)
4. UTF-8 encoding valid

### authority_check()
Checks that `province` field matches `issuing_authority` field in JSON.

### gap_classification()
Classifies missing fields:
- **COMPLETE**: All critical fields populated
- **MINOR_GAP**: Non-critical fields missing
- **CRITICAL_GAP**: Critical fields (doc_number, effective_date, issuing_authority) missing
- **EMPTY_EXTRACTION**: Extraction fundamentally failed

### cross-province dedup()
Detects potential hallucination by checking for identical text blocks across provinces.
