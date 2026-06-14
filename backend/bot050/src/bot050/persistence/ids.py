"""ULID-based primary key generation.

ULIDs are used in place of UUIDs because they sort lexically by creation
time, which keeps DuckDB index pages tidy and makes log inspection easier.
"""

from __future__ import annotations

from ulid import ULID

# Single-process monotonic guard. python-ulid's ULID() uses fresh random bytes
# per call, so two ULIDs minted within the same millisecond can sort out of
# creation order. We track the last issued ULID and bump its integer
# representation when the candidate is not strictly greater. This is single-
# threaded by design — sufficient for FastAPI's per-process async workers.
_last: ULID | None = None


def new_id() -> str:
    global _last
    candidate = ULID()
    if _last is not None and candidate <= _last:
        incremented = int.from_bytes(_last.bytes, "big") + 1
        candidate = ULID.from_int(incremented)
    _last = candidate
    return str(candidate)
