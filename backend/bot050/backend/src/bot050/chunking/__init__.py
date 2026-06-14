from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    text: str
    index: int
    offset: tuple[int, int]


# Allowed prefix chars for inline-but-still-structural boundaries. PDF→markdown
# pipelines often strip newlines, leaving a heading or clause marker glued to
# the prior sentence. Treat sentence-end punctuation as a valid stand-in.
_SEPARATORS = set("。；！？\n")
_MD_HEADING = re.compile(r"#{1,6}\s")
_ZH_CLAUSE = re.compile(r"第[一二三四五六七八九十百千零〇两]+[条章节款项]")
_ZH_NUMBERED = re.compile(r"[一二三四五六七八九十]+[、.]")
_PARA_BREAK = re.compile(r"\n\n")


def _is_separator_anchored(text: str, idx: int) -> bool:
    return idx == 0 or text[idx - 1] in _SEPARATORS


def _detect_boundaries(text: str) -> list[int]:
    offsets: set[int] = set()
    for pattern in (_MD_HEADING, _ZH_CLAUSE, _ZH_NUMBERED):
        for match in pattern.finditer(text):
            i = match.start()
            if _is_separator_anchored(text, i):
                offsets.add(i)
    for match in _PARA_BREAK.finditer(text):
        offsets.add(match.start())
    return sorted(offsets)


def _largest_boundary_in_window(
    boundaries: list[int], lower_exclusive: int, upper_inclusive: int
) -> int | None:
    chosen: int | None = None
    for b in boundaries:
        if b > upper_inclusive:
            break
        if b > lower_exclusive:
            chosen = b
    return chosen


def split_text(text: str, *, max_chars: int = 6000, overlap: int = 200) -> list[TextChunk]:
    if not text:
        return [TextChunk(text="", index=0, offset=(0, 0))]
    if len(text) <= max_chars:
        return [TextChunk(text=text, index=0, offset=(0, len(text)))]

    boundaries = _detect_boundaries(text)
    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        ideal_end = start + max_chars
        if ideal_end >= len(text):
            chunks.append(
                TextChunk(text=text[start:], index=len(chunks), offset=(start, len(text)))
            )
            break
        cut = _largest_boundary_in_window(
            boundaries,
            lower_exclusive=start + max_chars // 2,
            upper_inclusive=ideal_end,
        )
        if cut is None:
            cut = ideal_end
        chunks.append(
            TextChunk(text=text[start:cut], index=len(chunks), offset=(start, cut))
        )
        start = max(0, cut - overlap)
    return chunks
