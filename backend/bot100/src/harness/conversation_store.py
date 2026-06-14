"""
BOT100 Harness — ConversationStore

Persists multi-turn chat conversations as append-only JSONL under
``BOT100_HOME/data/conversations/{conv_id}/``.

Layout per conversation:
    {conv_id}/
        meta.json           — title, provider, counts, calibration anchor
        messages.jsonl      — append-only, one ChatMessage per line
        files/              — uploaded files (id-prefixed names)
        checkpoints/        — pre-/compact snapshots, branch points

Design notes
------------
- JSONL append wins over a single messages.json: crash-resilient, safe under
  concurrent writes, no rewrite-amplification as conversations grow.
- ``meta.json`` is written via tmp + os.replace (atomic on POSIX).
- ``conv_id`` is a 16-hex-char UUID slice; collision-free for any realistic
  conversation count and validates against a strict regex on every entry.
- All paths re-resolve and assert they stay under the conversations root —
  defence in depth even though conv_id is server-generated.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

logger = logging.getLogger("BOT100_ConversationStore")

_CONV_ID_RE = re.compile(r"^[a-f0-9]{16}$")
_FILE_ID_RE = re.compile(r"^[a-f0-9]{12}$")


@dataclass
class FileMeta:
    file_id: str
    filename: str
    size: int
    mime_type: str
    created_at: str


@dataclass
class ConversationMeta:
    conv_id: str
    title: str
    provider: str | None
    system: str
    created_at: str
    updated_at: str
    message_count: int = 0
    total_tokens: int = 0           # last calibrated input_tokens from provider usage
    calibration_ratio: float = 1.0  # multiplier applied to local cl100k_base estimate
    files: list[FileMeta] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _validate_conv_id(conv_id: str) -> None:
    if not isinstance(conv_id, str) or not _CONV_ID_RE.match(conv_id):
        raise ValueError(f"Invalid conv_id: {conv_id!r}")


def _validate_file_id(file_id: str) -> None:
    if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
        raise ValueError(f"Invalid file_id: {file_id!r}")


def _safe_filename(name: str) -> str:
    """Strip path separators and dangerous chars; keep CJK + alphanumerics + .-_ space."""
    base = os.path.basename(name or "")
    if not base:
        return "untitled"
    cleaned = re.sub(r"[^A-Za-z0-9._\-一-鿿 ]", "_", base).strip()
    return cleaned[:120] if cleaned else "untitled"


class ConversationStore:
    """
    Lifecycle:
        store = ConversationStore(data_dir="/path/to/data")
        meta = store.create(title="Round 1", provider="MIMO", system="...")
        store.append_message(meta.conv_id, {"role": "user", "content": "hi"})
        msgs = store.read_messages(meta.conv_id)

    All file operations stay under ``data/conversations/{conv_id}/`` —
    the public surface only accepts validated conv_id + file_id strings,
    never raw paths.
    """

    def __init__(self, data_dir: str):
        self._data_dir = os.path.realpath(data_dir)
        self._root = os.path.join(self._data_dir, "conversations")
        os.makedirs(self._root, exist_ok=True)
        self._root_real = os.path.realpath(self._root)

    # ── Path helpers (sandbox-enforced) ──────────────────────────────────

    def _conv_dir(self, conv_id: str) -> str:
        _validate_conv_id(conv_id)
        path = os.path.realpath(os.path.join(self._root, conv_id))
        # Defensive: refuse any path that escapes the conversations root,
        # even though _CONV_ID_RE already filters out path separators.
        if not path.startswith(self._root_real + os.sep):
            raise ValueError(f"Refusing to escape sandbox: {conv_id}")
        return path

    def _meta_path(self, conv_id: str) -> str:
        return os.path.join(self._conv_dir(conv_id), "meta.json")

    def _messages_path(self, conv_id: str) -> str:
        return os.path.join(self._conv_dir(conv_id), "messages.jsonl")

    def _files_dir(self, conv_id: str) -> str:
        return os.path.join(self._conv_dir(conv_id), "files")

    def _checkpoints_dir(self, conv_id: str) -> str:
        return os.path.join(self._conv_dir(conv_id), "checkpoints")

    # ── CRUD ─────────────────────────────────────────────────────────────

    def create(
        self,
        title: str = "",
        provider: str | None = None,
        system: str = "",
    ) -> ConversationMeta:
        conv_id = uuid4().hex[:16]
        # Re-roll on collision (vanishingly unlikely with 64 bits of entropy)
        while os.path.exists(os.path.join(self._root, conv_id)):
            conv_id = uuid4().hex[:16]
        d = self._conv_dir(conv_id)
        os.makedirs(d, exist_ok=True)
        os.makedirs(self._files_dir(conv_id), exist_ok=True)
        os.makedirs(self._checkpoints_dir(conv_id), exist_ok=True)
        Path(self._messages_path(conv_id)).touch()

        now = _now_iso()
        meta = ConversationMeta(
            conv_id=conv_id,
            title=title.strip() or "新对话",
            provider=provider,
            system=system,
            created_at=now,
            updated_at=now,
        )
        self._write_meta(meta)
        logger.info("Conversation created: %s (provider=%s)", conv_id, provider)
        return meta

    def get_meta(self, conv_id: str) -> ConversationMeta | None:
        try:
            path = self._meta_path(conv_id)
        except ValueError:
            return None
        if not os.path.exists(path):
            return None
        return self._read_meta(path)

    def update_meta(self, conv_id: str, **fields: Any) -> ConversationMeta | None:
        meta = self.get_meta(conv_id)
        if meta is None:
            return None
        allowed = {
            "title", "provider", "system",
            "message_count", "total_tokens", "calibration_ratio",
        }
        changed = False
        for k, v in fields.items():
            if k in allowed and v is not None:
                setattr(meta, k, v)
                changed = True
        if changed:
            meta.updated_at = _now_iso()
            self._write_meta(meta)
        return meta

    def delete(self, conv_id: str) -> bool:
        try:
            d = self._conv_dir(conv_id)
        except ValueError:
            return False
        if not os.path.exists(d):
            return False
        shutil.rmtree(d)
        logger.info("Conversation deleted: %s", conv_id)
        return True

    def list_conversations(
        self,
        limit: int = 100,
        search: str = "",
    ) -> list[ConversationMeta]:
        """Return conversations sorted by updated_at desc.

        ``search`` is a case-insensitive substring matched against the title
        first; if absent there, scans the head of messages.jsonl (cheap
        full-text-lite without indexing).
        """
        out: list[ConversationMeta] = []
        if not os.path.isdir(self._root):
            return out
        needle = search.lower().strip() if search else ""

        for entry in os.scandir(self._root):
            if not entry.is_dir():
                continue
            if entry.name.startswith("_"):  # _archive/, _trash/, etc.
                continue
            if not _CONV_ID_RE.match(entry.name):
                continue
            meta_path = os.path.join(entry.path, "meta.json")
            if not os.path.exists(meta_path):
                continue
            try:
                meta = self._read_meta(meta_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Skipping %s: %s", entry.name, exc)
                continue
            if needle:
                hay_title = (meta.title or "").lower()
                if needle not in hay_title:
                    try:
                        with open(self._messages_path(meta.conv_id), "rb") as f:
                            chunk = f.read(8192).decode("utf-8", errors="ignore")
                        if needle not in chunk.lower():
                            continue
                    except OSError:
                        continue
            out.append(meta)

        out.sort(key=lambda m: m.updated_at, reverse=True)
        return out[:limit]

    # ── Messages (append-only JSONL) ─────────────────────────────────────

    def append_message(self, conv_id: str, message: dict[str, Any]) -> None:
        """Atomically append one message to messages.jsonl + bump meta."""
        path = self._messages_path(conv_id)
        line = json.dumps(message, ensure_ascii=False) + "\n"
        with open(path, "ab") as f:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                f.write(line.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

        meta = self.get_meta(conv_id)
        if meta is not None:
            meta.message_count += 1
            meta.updated_at = _now_iso()
            self._write_meta(meta)

    def append_messages(self, conv_id: str, messages: list[dict[str, Any]]) -> None:
        """Batch append (single lock acquisition)."""
        if not messages:
            return
        path = self._messages_path(conv_id)
        payload = "".join(
            json.dumps(m, ensure_ascii=False) + "\n" for m in messages
        )
        with open(path, "ab") as f:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                f.write(payload.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

        meta = self.get_meta(conv_id)
        if meta is not None:
            meta.message_count += len(messages)
            meta.updated_at = _now_iso()
            self._write_meta(meta)

    def read_messages(self, conv_id: str) -> list[dict[str, Any]]:
        path = self._messages_path(conv_id)
        if not os.path.exists(path):
            return []
        out: list[dict[str, Any]] = []
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    logger.warning("JSONL decode error in %s: %s", path, exc)
                    continue
        return out

    def replace_messages(
        self,
        conv_id: str,
        messages: list[dict[str, Any]],
    ) -> None:
        """Atomically rewrite messages.jsonl with a new ordered list.

        Used by ``compact_conversation`` after summarising old turns.
        Implementation: write to a temp file in the same directory then
        ``os.replace`` (atomic on POSIX). Holds an exclusive flock on the
        live file for the duration to block concurrent appends.
        """
        path = self._messages_path(conv_id)
        tmp = path + ".tmp"
        # Acquire flock on the live file BEFORE swapping so concurrent
        # appenders block while we rewrite.
        with open(path, "ab") as live:
            try:
                fcntl.flock(live.fileno(), fcntl.LOCK_EX)
                with open(tmp, "wb") as f:
                    for m in messages:
                        f.write((json.dumps(m, ensure_ascii=False) + "\n").encode("utf-8"))
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
            finally:
                # Note: live file descriptor refers to the (now-replaced) inode;
                # unlock anyway for clarity. Replacement does not break flock
                # semantics on the open fd.
                fcntl.flock(live.fileno(), fcntl.LOCK_UN)

        meta = self.get_meta(conv_id)
        if meta is not None:
            meta.message_count = len(messages)
            meta.updated_at = _now_iso()
            self._write_meta(meta)

    def truncate_messages(self, conv_id: str, keep_count: int) -> str:
        """Drop messages.jsonl tail so only the first ``keep_count`` rows survive.

        Saves the full pre-truncation message log to a checkpoint first, so
        the operation is reversible (returns the new ckpt_id). Reuses
        ``replace_messages`` for the atomic rewrite — that path already holds
        a flock during swap, so concurrent appenders block instead of
        interleaving with the truncation.

        Raises ``ValueError`` for an out-of-range keep_count. A keep_count
        equal to current message_count is a no-op (still snapshots).
        """
        if not isinstance(keep_count, int) or keep_count < 0:
            raise ValueError(f"keep_count must be non-negative int, got {keep_count!r}")
        full = self.read_messages(conv_id)
        if keep_count > len(full):
            raise ValueError(
                f"keep_count={keep_count} exceeds message_count={len(full)} for {conv_id}"
            )
        ckpt_id = self.save_checkpoint(
            conv_id,
            "pre_rewind",
            {"messages": full, "truncated_to": keep_count},
        )
        if keep_count != len(full):
            self.replace_messages(conv_id, full[:keep_count])
        return ckpt_id

    # ── Checkpoints (for /compact + future branching) ───────────────────

    def save_checkpoint(self, conv_id: str, name: str, payload: dict[str, Any]) -> str:
        d = self._checkpoints_dir(conv_id)
        os.makedirs(d, exist_ok=True)
        safe_name = re.sub(r"[^A-Za-z0-9_\-]", "_", name)[:50] or "checkpoint"
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        ckpt_id = f"{ts}_{uuid4().hex[:6]}_{safe_name}"
        ckpt_path = os.path.join(d, f"{ckpt_id}.json")
        # Re-assert path stays under checkpoints dir
        if not os.path.realpath(ckpt_path).startswith(os.path.realpath(d) + os.sep):
            raise ValueError("Refusing to write checkpoint outside dir")
        with open(ckpt_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return ckpt_id

    def list_checkpoints(self, conv_id: str) -> list[dict[str, Any]]:
        d = self._checkpoints_dir(conv_id)
        if not os.path.isdir(d):
            return []
        out: list[dict[str, Any]] = []
        for entry in os.scandir(d):
            if entry.name.endswith(".json"):
                out.append({
                    "ckpt_id": entry.name[:-5],
                    "created_at": datetime.fromtimestamp(
                        entry.stat().st_mtime, UTC
                    ).isoformat(),
                })
        out.sort(key=lambda x: x["created_at"], reverse=True)
        return out

    # ── Files (per-conversation upload sandbox) ─────────────────────────

    def add_file(
        self,
        conv_id: str,
        filename: str,
        data: bytes,
        mime_type: str = "application/octet-stream",
    ) -> FileMeta:
        meta = self.get_meta(conv_id)
        if meta is None:
            raise FileNotFoundError(f"Conversation {conv_id} does not exist")
        files_dir = self._files_dir(conv_id)
        os.makedirs(files_dir, exist_ok=True)

        file_id = uuid4().hex[:12]
        safe = _safe_filename(filename)
        stored_name = f"{file_id}_{safe}"
        target = os.path.join(files_dir, stored_name)
        # Re-resolve and assert sandbox containment
        if not os.path.realpath(target).startswith(os.path.realpath(files_dir) + os.sep):
            raise ValueError("Refusing to write outside files dir")
        with open(target, "wb") as f:
            f.write(data)

        fm = FileMeta(
            file_id=file_id,
            filename=safe,
            size=len(data),
            mime_type=mime_type,
            created_at=_now_iso(),
        )
        meta.files.append(fm)
        meta.updated_at = _now_iso()
        self._write_meta(meta)
        return fm

    def get_file_path(self, conv_id: str, file_id: str) -> str | None:
        try:
            _validate_file_id(file_id)
        except ValueError:
            return None
        meta = self.get_meta(conv_id)
        if meta is None:
            return None
        for fm in meta.files:
            if fm.file_id == file_id:
                files_dir = self._files_dir(conv_id)
                target = os.path.join(files_dir, f"{file_id}_{fm.filename}")
                if (
                    os.path.exists(target)
                    and os.path.realpath(target).startswith(
                        os.path.realpath(files_dir) + os.sep
                    )
                ):
                    return target
                return None
        return None

    def get_file_meta(self, conv_id: str, file_id: str) -> FileMeta | None:
        meta = self.get_meta(conv_id)
        if meta is None:
            return None
        for fm in meta.files:
            if fm.file_id == file_id:
                return fm
        return None

    def remove_file(self, conv_id: str, file_id: str) -> bool:
        path = self.get_file_path(conv_id, file_id)
        meta = self.get_meta(conv_id)
        if path is None or meta is None:
            return False
        try:
            os.remove(path)
        except OSError:
            return False
        meta.files = [f for f in meta.files if f.file_id != file_id]
        meta.updated_at = _now_iso()
        self._write_meta(meta)
        return True

    # ── Internal: meta.json read/write ──────────────────────────────────

    def _write_meta(self, meta: ConversationMeta) -> None:
        path = self._meta_path(meta.conv_id)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta.as_dict(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def _read_meta(self, path: str) -> ConversationMeta:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        files = [FileMeta(**fm) for fm in data.get("files", [])]
        return ConversationMeta(
            conv_id=data["conv_id"],
            title=data.get("title", ""),
            provider=data.get("provider"),
            system=data.get("system", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            message_count=data.get("message_count", 0),
            total_tokens=data.get("total_tokens", 0),
            calibration_ratio=data.get("calibration_ratio", 1.0),
            files=files,
        )
