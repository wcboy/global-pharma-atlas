from __future__ import annotations

from bot050.chunking import TextChunk, split_text


def test_empty_text() -> None:
    # Pre-existing contract: empty input yields a single empty chunk,
    # not an empty list. ingestion_service relies on chunks[].
    chunks = split_text("")
    assert chunks == [TextChunk(text="", index=0, offset=(0, 0))]


def test_short_text_below_max() -> None:
    text = "短文本一段，仅一行。" * 5  # ~50 chars
    chunks = split_text(text, max_chars=6000, overlap=200)
    assert len(chunks) == 1
    assert chunks[0].text == text
    assert chunks[0].offset == (0, len(text))


def test_falls_back_to_char_split_when_no_boundary() -> None:
    # Continuous run with no headings or paragraph breaks must still split
    # on max_chars (degraded behavior, but never hangs / loses data).
    text = "x" * 12000
    chunks = split_text(text, max_chars=5000, overlap=200)
    assert len(chunks) >= 2
    assert all(len(c.text) <= 5000 for c in chunks)
    # Concatenation with overlap accounted for must reproduce the original.
    reconstructed_len = chunks[-1].offset[1]
    assert reconstructed_len == 12000


def test_prefers_markdown_heading() -> None:
    # max_chars=200 forces a split; '## 第二章' lives at char 150,
    # which is inside the [max_chars/2, max_chars] anchor window.
    head = "前言段落。" * 30  # 30 * 5 = 150 chars
    body = "## 第二章 标题在这里\n正文内容继续展开论述。" + "正文。" * 50
    text = head + body
    assert text.index("## 第二章") == 150
    chunks = split_text(text, max_chars=200, overlap=20)
    assert len(chunks) >= 2
    # The first chunk must end at the heading start (150), not max_chars (200).
    assert chunks[0].offset[1] == 150


def test_prefers_zh_clause_anchor() -> None:
    # Same shape as markdown test but with a Chinese policy clause anchor.
    head = "前言段落。" * 30  # 150 chars
    body = "第二条 本办法所称基本医疗保险..." + "条款内容。" * 50
    text = head + body
    assert text.index("第二条") == 150
    chunks = split_text(text, max_chars=200, overlap=20)
    assert len(chunks) >= 2
    assert chunks[0].offset[1] == 150


def test_overlap_preserved_in_char_fallback() -> None:
    # When falling back to character split, consecutive chunks must overlap
    # by `overlap` chars so context isn't lost at the seam.
    text = "y" * 8000
    chunks = split_text(text, max_chars=3000, overlap=200)
    assert len(chunks) >= 3
    # Second chunk starts `overlap` chars before the first chunk ended.
    assert chunks[1].offset[0] == chunks[0].offset[1] - 200


def test_offset_monotone_invariant() -> None:
    # Universal invariant: chunk N starts no earlier than chunk N-1 started,
    # AND coverage extends to len(text). Holds across all branches.
    text = "段落首句。\n\n" + ("正文内容句子。" * 40 + "\n\n") * 5 + "## 末尾标题\n收尾。"
    chunks = split_text(text, max_chars=400, overlap=50)
    for i in range(1, len(chunks)):
        assert chunks[i].offset[0] >= chunks[i - 1].offset[0]
    assert chunks[-1].offset[1] == len(text)
    assert chunks[0].offset[0] == 0
