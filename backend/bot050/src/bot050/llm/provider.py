"""LLMProvider — the abstract surface every provider implements.

Spec §3.2. The dual-track strategy (Tool-Use vs JSON-Schema fallback)
lives in dual_track.py and is invoked by concrete implementations via
their __init__ wiring; the ABC itself stays narrow.

extract_from_chunk takes a `target_schema` parameter — this is the
generalization hook for D-phase problem extraction (different schema,
same chunk pipeline).

progress_cb is an optional async callable that providers MAY invoke
during streaming requests. The contract: each call receives a dict
describing one stream-level event (e.g. {"event": "tokens", "chars":
1234}). Implementations that don't support streaming silently ignore.
The endpoint layer translates these into SSE frames for the browser.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from pydantic import BaseModel

from bot050.llm.schemas import ExtractedEntity, ExtractionResult, SceneGenerationConstraints

if TYPE_CHECKING:
    from bot050.persistence.models import Entity, Scene

# (event_payload_dict) -> Awaitable[None]. Carries arbitrary keys; the
# convention is {"event": str, ...other fields}. Kept as a type alias so
# providers and endpoints share one signature without importing from
# each other.
ProgressCallback = "Callable[[dict[str, Any]], Awaitable[None]]"


class DocumentMeta(BaseModel):
    """Document context surfaced to the LLM during chunk extraction."""

    document_id: str
    title: str | None = None
    source_uri: str | None = None
    locale: str = "zh-CN"


class LLMProvider(ABC):
    @property
    @abstractmethod
    def supports_tool_use(self) -> bool: ...

    @abstractmethod
    async def generate_initial_scene(
        self,
        *,
        scene_name: str,
        scene_description: str,
        existing_entities: list[Entity],
        constraints: SceneGenerationConstraints,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult: ...

    @abstractmethod
    async def extract_from_chunk(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        scene: Scene,
        document_meta: DocumentMeta,
        target_schema: type[BaseModel] = ExtractionResult,
        progress_cb: ProgressCallback | None = None,
    ) -> BaseModel: ...

    # Phase 3 — KG-Gen-style two-stage extraction. SinglePassMethod uses
    # extract_from_chunk; TwoStageMethod uses these. Subclasses MUST
    # implement them (NotImplementedError-raising stubs are not
    # acceptable since runtime selection is via the
    # `extraction_method` setting, not a feature flag).
    @abstractmethod
    async def extract_entities_only(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        scene: Scene,
        document_meta: DocumentMeta,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult: ...

    @abstractmethod
    async def extract_relations_given_entities(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        known_entities: list[ExtractedEntity],
        scene: Scene,
        document_meta: DocumentMeta,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult: ...
