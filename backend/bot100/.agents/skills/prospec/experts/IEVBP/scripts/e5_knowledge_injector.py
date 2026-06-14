#!/usr/bin/env python3
"""
E5 Supervisor: Knowledge Injector
==================================
Scans IEVBP knowledge/ directory files and generates stage-specific
advisory pre-briefs (advisory_{stage_id}.md) based on relevance scoring.

Sources:
  - knowledge/failure_logs.json      (F001-F012)
  - knowledge/cleaning_playbook.md   (structured rules + coverage data)
  - memory/learnings/LEARNINGS.md    (LRN-001 ~ LRN-011)
  - memory/learnings/ERRORS.md       (ERR-001 ~ ERR-009)

Usage:
  python3 e5_knowledge_injector.py --stage S1_SCRAPING --project-dir /path/to/project
  python3 e5_knowledge_injector.py --stage S3_LLM_EXTRACTION --project-dir /path/to/project
"""

import os
import sys
import json
import re
import argparse
from datetime import datetime

# ─── Stage → keyword relevance map ───
STAGE_KEYWORDS = {
    "S0_SCOPE_CONFIRMATION": ["scope", "range", "省份", "region", "coverage", "联盟", "牵头"],
    "S1_SCRAPING": [
        "scraping", "scrape", "crawl", "爬取", "URL", "MinerU", "404", "DNS",
        "empty_response", "http", "scanned_pdf", "OCR", "Playwright", "CDP",
        "batch_scrape", "content validation", "poison_words", "转发", "fallback"
    ],
    "S2_CLEANING": [
        "cleaning", "clean", "清洗", "HTML", "table", "pipe-table", "噪声",
        "标准化", "normalize", "strip", "data_loss", "清洗规则"
    ],
    "S3_LLM_EXTRACTION": [
        "LLM", "extraction", "提取", "prompt", "JSON", "ModelArts", "deepseek",
        "hallucination", "幻觉", "temperature", "truncation", "截断", "max_tokens",
        "coverage", "覆盖率", "str.format", "placeholder", "API", "provider",
        "province_authority", "一致性"
    ],
    "S4_DATABASE_CONSTRUCTION": [
        "database", "数据库", "schema", "SQLite", "panel_data", "CSV",
        "structured", "建库"
    ],
    "S5_ITS_MODELING": [
        "ITS", "regression", "回归", "建模", "statsmodels", "β",
        "intervention", "time_series", "断点"
    ],
    "S6_VISUALIZATION": [
        "visualization", "可视化", "matplotlib", "chart", "图表", "plot"
    ],
    "S7_REPORT": [
        "report", "报告", "summary", "汇总", "论文", "写作"
    ]
}

# Priority mapping: how critical each knowledge source is
PRIORITY_LABELS = {
    "failure_logs": "⚠️",
    "errors": "⚠️",
    "learnings": "ℹ️",
    "playbook": "📌"
}


def load_failure_logs(knowledge_dir):
    """Parse failure_logs.json into a flat list of entries with their IDs."""
    fpath = os.path.join(knowledge_dir, "failure_logs.json")
    if not os.path.exists(fpath):
        return []

    with open(fpath, 'r', encoding='utf-8') as f:
        data = json.load(f)

    entries = []
    for block in data:
        for entry in block.get("entries", []):
            entries.append({
                "source": "failure_logs",
                "id": entry.get("id", "F???"),
                "stage": entry.get("stage", ""),
                "text": f"{entry.get('description', '')} | Fix: {entry.get('fix_applied', '')} | Lesson: {entry.get('lesson', '')}",
                "province": entry.get("province", ""),
                "lesson": entry.get("lesson", "")
            })
    return entries


def load_markdown_entries(filepath, source_label, id_pattern=r'\[(LRN|ERR)-\d{8}-\d{3}\]'):
    """Parse a markdown file with [ID] entries into structured records."""
    if not os.path.exists(filepath):
        return []

    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    entries = []
    # Split by entry pattern
    blocks = re.split(r'\n(?=\[(?:LRN|ERR)-)', content)
    for block in blocks:
        match = re.match(id_pattern, block.strip())
        if match:
            entry_id = match.group(0).strip('[]')
            # Extract the bold title
            title_match = re.search(r'\*\*(.+?)\*\*', block)
            title = title_match.group(1) if title_match else ""
            entries.append({
                "source": source_label,
                "id": entry_id,
                "stage": "",  # Will be inferred from keywords
                "text": block.strip(),
                "province": "",
                "lesson": title
            })
    return entries


def load_playbook_sections(knowledge_dir):
    """Extract key sections from cleaning_playbook.md as advisory items."""
    fpath = os.path.join(knowledge_dir, "cleaning_playbook.md")
    if not os.path.exists(fpath):
        return []

    with open(fpath, 'r', encoding='utf-8') as f:
        content = f.read()

    entries = []
    # Extract parameter tables and key rules
    sections = re.split(r'\n## ', content)
    for i, section in enumerate(sections):
        if not section.strip():
            continue
        # Create an entry per section
        title_line = section.split('\n')[0].strip()
        entry_id = f"PB-{i:02d}"
        entries.append({
            "source": "playbook",
            "id": entry_id,
            "stage": "",
            "text": section[:500],  # Truncate for relevance scoring
            "province": "",
            "lesson": title_line
        })
    return entries


def score_relevance(entry, stage_id):
    """Score how relevant an entry is to the target stage (0-100)."""
    keywords = STAGE_KEYWORDS.get(stage_id, [])
    if not keywords:
        return 0

    score = 0
    entry_text = (entry["text"] + " " + entry.get("lesson", "")).lower()

    # Direct stage match (highest weight)
    if entry.get("stage", "").upper() == stage_id.upper():
        score += 50

    # Keyword matching
    for kw in keywords:
        if kw.lower() in entry_text:
            score += 10

    # Cap at 100
    return min(score, 100)


def generate_advisory(stage_id, entries, project_dir, top_n=8):
    """Generate advisory_{stage_id}.md from scored entries."""

    scored = []
    for entry in entries:
        s = score_relevance(entry, stage_id)
        if s > 0:
            scored.append((s, entry))

    # Sort by score descending
    scored.sort(key=lambda x: -x[0])

    # Split into priority tiers
    high_priority = [(s, e) for s, e in scored if s >= 40][:5]
    medium_priority = [(s, e) for s, e in scored if 20 <= s < 40][:5]
    param_reminders = [(s, e) for s, e in scored if e["source"] == "playbook"][:3]

    # Build advisory markdown
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# E5 Pre-brief: {stage_id} 注意事项",
        f"",
        f"> 自动生成于 {now} | 基于 knowledge/ 知识库",
        f"> 来源: {len(entries)} 条记录中筛选 {len(scored)} 条相关项",
        f"",
    ]

    if high_priority:
        lines.append("## 高优先级警告")
        lines.append("")
        for score, entry in high_priority:
            icon = PRIORITY_LABELS.get(entry["source"], "⚠️")
            prov_tag = f" ({entry['province']})" if entry.get("province") else ""
            lines.append(f"{icon} **[{entry['id']}]**{prov_tag} {entry['lesson']}")
        lines.append("")

    if medium_priority:
        lines.append("## 中优先级提示")
        lines.append("")
        for score, entry in medium_priority:
            icon = PRIORITY_LABELS.get(entry["source"], "ℹ️")
            prov_tag = f" ({entry['province']})" if entry.get("province") else ""
            lines.append(f"{icon} [{entry['id']}]{prov_tag} {entry['lesson']}")
        lines.append("")

    if param_reminders:
        lines.append("## 参数提醒")
        lines.append("")
        for score, entry in param_reminders:
            lines.append(f"📌 [{entry['id']}] {entry['lesson']}")
        lines.append("")

    if not scored:
        lines.append("*本 Stage 暂无匹配的历史经验记录。*")
        lines.append("")

    # Write to project dir
    output_path = os.path.join(project_dir, f"advisory_{stage_id}.md")
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    return output_path, len(scored)


def main():
    parser = argparse.ArgumentParser(description="E5 Supervisor Knowledge Injector")
    parser.add_argument("--stage", required=True, help="Target stage ID (e.g., S1_SCRAPING)")
    parser.add_argument("--project-dir", required=True, help="Project working directory")
    parser.add_argument("--knowledge-dir", default=None,
                        help="Path to knowledge/ (default: auto-detect from EXPERT location)")
    parser.add_argument("--memory-dir", default=None,
                        help="Path to memory/learnings/ (default: auto-detect)")
    args = parser.parse_args()

    # Auto-detect paths
    script_dir = os.path.dirname(os.path.abspath(__file__))
    expert_dir = os.path.dirname(script_dir)  # ../scripts → IEVBP/

    knowledge_dir = args.knowledge_dir or os.path.join(expert_dir, "knowledge")
    memory_dir = args.memory_dir or os.path.join(
        os.path.dirname(  # → BOT100/
            os.path.dirname(  # → .agents/
                os.path.dirname(  # → skills/
                    os.path.dirname(  # → prospec/
                        os.path.dirname(expert_dir)  # → experts/
                    )
                )
            )
        ),
        "memory", "learnings"
    )  # BOT100/memory/learnings/

    print(f"E5 Knowledge Injector", flush=True)
    print(f"  Stage:         {args.stage}", flush=True)
    print(f"  Knowledge dir: {knowledge_dir}", flush=True)
    print(f"  Memory dir:    {memory_dir}", flush=True)
    print(f"  Project dir:   {args.project_dir}", flush=True)
    print("", flush=True)

    # Load all knowledge sources
    all_entries = []

    # 1. failure_logs.json
    fl = load_failure_logs(knowledge_dir)
    print(f"  Loaded {len(fl)} failure log entries", flush=True)
    all_entries.extend(fl)

    # 2. LEARNINGS.md
    learnings_path = os.path.join(memory_dir, "LEARNINGS.md")
    lrn = load_markdown_entries(learnings_path, "learnings")
    print(f"  Loaded {len(lrn)} learnings entries", flush=True)
    all_entries.extend(lrn)

    # 3. ERRORS.md
    errors_path = os.path.join(memory_dir, "ERRORS.md")
    err = load_markdown_entries(errors_path, "errors")
    print(f"  Loaded {len(err)} error entries", flush=True)
    all_entries.extend(err)

    # 4. cleaning_playbook.md
    pb = load_playbook_sections(knowledge_dir)
    print(f"  Loaded {len(pb)} playbook sections", flush=True)
    all_entries.extend(pb)

    print(f"\n  Total knowledge items: {len(all_entries)}", flush=True)

    # Generate advisory
    output_path, matched = generate_advisory(args.stage, all_entries, args.project_dir)
    print(f"\n✅ Generated: {output_path} ({matched} relevant items)", flush=True)


if __name__ == '__main__':
    main()
