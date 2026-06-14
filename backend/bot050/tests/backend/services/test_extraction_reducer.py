from __future__ import annotations

from bot050.llm.schemas import (
    AlignmentHint,
    ChunkMeta,
    ExtractedEntity,
    ExtractedGroup,
    ExtractedIssue,
    ExtractedRelation,
    ExtractionResult,
)
from bot050.persistence.types import (
    ActorType,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    Severity,
)
from bot050.services.extraction_reducer import reduce_extractions


def _hint(confidence: float, reasoning: str) -> AlignmentHint:
    return AlignmentHint(suggested_match_id=None, confidence=confidence, reasoning=reasoning)


def _entity(
    *,
    label: str = "国家医保局",
    actor_type: ActorType = ActorType.GOVERNMENT,
    description_short: str = "医保部门",
    aliases: list[str] | None = None,
    attributes: dict[str, object] | None = None,
    confidence: float = 0.0,
    reasoning: str = "new",
) -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type=actor_type,
        description_short=description_short,
        aliases=aliases or [],
        attributes=attributes or {},
        alignment=_hint(confidence, reasoning),
    )


def _relation(
    *,
    src_label: str = "患者",
    dst_label: str = "商保公司",
    label: str = "支付",
    interaction_type: EdgeType = EdgeType.MONEY_FLOW,
    direction: str = "directed",
    description_short: str = "支付",
    description_detailed: str = "患者向商保公司支付保费。",
    attributes: dict[str, object] | None = None,
    confidence: float = 0.0,
    reasoning: str = "new",
) -> ExtractedRelation:
    return ExtractedRelation(
        src_label=src_label,
        dst_label=dst_label,
        label=label,
        interaction_type=interaction_type,
        direction=direction,
        description_short=description_short,
        description_detailed=description_detailed,
        attributes=attributes or {},
        alignment=_hint(confidence, reasoning),
    )


def _group(
    *,
    label: str = "支付闭环",
    semantic_type: GroupSemanticType = GroupSemanticType.PROCESS,
    member_labels: list[str] | None = None,
    description: str = "支付流程",
    confidence: float = 0.0,
    reasoning: str = "new",
) -> ExtractedGroup:
    return ExtractedGroup(
        label=label,
        semantic_type=semantic_type,
        member_labels=member_labels or [],
        description=description,
        alignment=_hint(confidence, reasoning),
    )


def _issue(
    *,
    label: str = "数据共享缺失",
    severity: Severity = Severity.LOW,
    status: IssueStatus = IssueStatus.OPEN,
    description: str = "数据割裂。",
    anchored_entity_labels: list[str] | None = None,
    anchored_relation_labels: list[str] | None = None,
    resolution_notes: str | None = None,
) -> ExtractedIssue:
    return ExtractedIssue(
        label=label,
        severity=severity,
        status=status,
        description=description,
        anchored_entity_labels=anchored_entity_labels or [],
        anchored_relation_labels=anchored_relation_labels or [],
        resolution_notes=resolution_notes,
    )


def test_reduce_entities_dedup_by_label() -> None:
    low = _entity(aliases=["A"], confidence=0.5, reasoning="low")
    high = _entity(aliases=["B"], confidence=0.9, reasoning="high")

    reduced = reduce_extractions([ExtractionResult(entities=[low, high])])

    assert len(reduced.entities) == 1
    entity = reduced.entities[0]
    assert entity.aliases == ["A", "B"]
    assert entity.alignment.confidence == 0.9
    assert entity.alignment.reasoning == "high"


def test_reduce_entities_attributes_merge() -> None:
    first = _entity(attributes={"a": 1})
    second = _entity(attributes={"a": 2, "b": 3})

    reduced = reduce_extractions(
        [ExtractionResult(entities=[first]), ExtractionResult(entities=[second])]
    )

    assert len(reduced.entities) == 1
    assert reduced.entities[0].attributes == {"a": 2, "b": 3}


def test_reduce_entities_description_short_takes_longest() -> None:
    short = _entity(description_short="短描述")
    long = _entity(description_short="这是一段更长的实体短描述")

    reduced = reduce_extractions([ExtractionResult(entities=[short, long])])

    assert len(reduced.entities) == 1
    assert reduced.entities[0].description_short == "这是一段更长的实体短描述"


def test_reduce_relations_dedup_by_triple() -> None:
    first = _relation(label="支付", description_detailed="第一段")
    second = _relation(label="支付", description_detailed="第二段更详细")

    reduced = reduce_extractions(
        [ExtractionResult(relations=[first]), ExtractionResult(relations=[second])]
    )

    assert len(reduced.relations) == 1
    assert reduced.relations[0].src_label == "患者"
    assert reduced.relations[0].dst_label == "商保公司"
    assert reduced.relations[0].label == "支付"


def test_reduce_relations_keeps_longest_description() -> None:
    short = _relation(description_detailed="短")
    long = _relation(description_detailed="这是一段更长的关系详细描述")

    reduced = reduce_extractions([ExtractionResult(relations=[short, long])])

    assert len(reduced.relations) == 1
    assert reduced.relations[0].description_detailed == "这是一段更长的关系详细描述"


def test_reduce_groups_member_union_preserves_order() -> None:
    first = _group(member_labels=["A", "B"])
    second = _group(member_labels=["B", "C"])

    reduced = reduce_extractions([ExtractionResult(groups=[first, second])])

    assert len(reduced.groups) == 1
    assert reduced.groups[0].member_labels == ["A", "B", "C"]


def test_reduce_issues_severity_takes_max() -> None:
    low = _issue(severity=Severity.LOW)
    high = _issue(severity=Severity.HIGH)

    reduced = reduce_extractions([ExtractionResult(issues=[low, high])])

    assert len(reduced.issues) == 1
    assert reduced.issues[0].severity == Severity.HIGH


def test_reduce_issues_anchors_union() -> None:
    first = _issue(
        anchored_entity_labels=["医保局", "患者"],
        anchored_relation_labels=["医保局 -> 患者 | 支付"],
    )
    second = _issue(
        anchored_entity_labels=["患者", "商保公司"],
        anchored_relation_labels=["医保局 -> 患者 | 支付", "患者 -> 商保公司 | 购买"],
    )

    reduced = reduce_extractions([ExtractionResult(issues=[first, second])])

    assert len(reduced.issues) == 1
    assert reduced.issues[0].anchored_entity_labels == ["医保局", "患者", "商保公司"]
    assert reduced.issues[0].anchored_relation_labels == [
        "医保局 -> 患者 | 支付",
        "患者 -> 商保公司 | 购买",
    ]


def test_reduce_preserves_chunk_meta_concat() -> None:
    parts = [
        ExtractionResult(
            chunk_meta=[
                ChunkMeta(chunk_index=0, char_offset_start=0, char_offset_end=10)
            ]
        ),
        ExtractionResult(
            chunk_meta=[
                ChunkMeta(chunk_index=1, char_offset_start=10, char_offset_end=20)
            ]
        ),
        ExtractionResult(
            chunk_meta=[
                ChunkMeta(chunk_index=2, char_offset_start=20, char_offset_end=30)
            ]
        ),
    ]

    reduced = reduce_extractions(parts)

    assert [meta.chunk_index for meta in reduced.chunk_meta] == [0, 1, 2]


def test_reduce_preserves_raw_responses_no_dedup() -> None:
    parts = [
        ExtractionResult(raw_llm_responses=["same response"]),
        ExtractionResult(raw_llm_responses=["same response"]),
    ]

    reduced = reduce_extractions(parts)

    assert reduced.raw_llm_responses == ["same response", "same response"]


def test_reduce_empty_parts_returns_empty_and_single_part_runs_dedup() -> None:
    assert reduce_extractions([]) == ExtractionResult()

    first = _entity(label="重复实体", aliases=["A"])
    second = _entity(label="重复实体", aliases=["B"])

    reduced = reduce_extractions([ExtractionResult(entities=[first, second])])

    assert len(reduced.entities) == 1
    assert reduced.entities[0].aliases == ["A", "B"]
