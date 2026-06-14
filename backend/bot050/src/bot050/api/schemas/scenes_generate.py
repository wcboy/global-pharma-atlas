"""DTOs for POST /api/scenes/{id}/generate.

Returns both the raw `ExtractionResult` (for backward compat / debug) and the
post-alignment `AlignedExtractionResult` (with system decisions + summary).
M9 frontend reads `aligned.summary.can_auto_accept` to choose review modal vs
silent merge.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from bot050.alignment.types import AlignedExtractionResult  # noqa: TC001 — Pydantic field type
from bot050.llm.schemas import ExtractionResult, SceneGenerationConstraints
from bot050.persistence.types import TriggerMode  # noqa: TC001 — Pydantic field type


class SceneGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=4000)
    constraints: SceneGenerationConstraints = Field(default_factory=SceneGenerationConstraints)
    trigger_mode: TriggerMode = TriggerMode.D2


class SceneGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    job_id: str
    extraction: ExtractionResult
    aligned: AlignedExtractionResult
