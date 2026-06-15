"""Baidu_Search — 百度千帆多模式检索（Agentic Experts 专用 MCP 工具类）。

Host: ``https://qianfan.baidubce.com`` · Auth: ``Authorization: Bearer <API_KEY>``.

Set ``QIANFAN_API_KEY`` (and optionally ``QIANFAN_BASE_URL``). Do not commit real keys.

Modes (``access_mode``) map to documented REST surfaces so the agent can pick the
right trade-off (quota / latency / output shape):

- ``web_search`` — ``POST /v2/ai_search/web_search`` — 实时网页 references（标题/URL/摘要）。
- ``ai_search_chat`` — ``POST /v2/ai_search/chat/completions`` — 智能搜索 + 模型总结；
  支持 ``search_source``、``resource_type_filter``、``enable_deep_search`` 等扩展字段。
- ``web_summary`` — ``POST /v2/ai_search/web_summary`` — 高性能版网页摘要（偏快）。
- ``knowledgebases_search`` — ``POST /v2/knowledgebases/search`` — 知识库 RAG（需 ``knowledge_base_id``）。
- ``chat_completions`` — ``POST /v2/chat/completions`` — 标准 OpenAI 式对话（非联网，可用于后处理）。

See repo memory doc *api_services.md* section **Baidu Qianfan API** for quotas and endpoints.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool

logger = logging.getLogger(__name__)

_DEFAULT_BASE = "https://qianfan.baidubce.com"
_DEFAULT_MODEL = "ernie-4.5-turbo-128k"
_TIMEOUT = max(10, int(os.environ.get("QIANFAN_HTTP_TIMEOUT", "90")))


def _headers(api_key: str) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }


def _merge_extra(base: dict[str, Any], extra: dict[str, Any] | None) -> dict[str, Any]:
    if not extra:
        return dict(base)
    out = dict(base)
    for k, v in extra.items():
        if v is not None:
            out[k] = v
    return out


class BaiduSearchTool(BaseTool):
    """Registered as ``Baidu_Search`` for MCP / UI naming parity with user request."""

    name = "Baidu_Search"
    description = (
        "百度千帆（Baidu Qianfan）检索网关：中文互联网与政策线索优先。"
        "涉及 **中文医保/药政/集采/卫健委/药监局** 等落地细节时，优先于通用 `web_search` 调用本工具。"
        "通过 ``access_mode`` 选择千帆访问形态（网页 references、智能搜索总结、知识库 RAG、纯对话等）。"
        "需配置环境变量 ``QIANFAN_API_KEY``。"
    )
    input_schema = {
        "query": {
            "type": "string",
            "required": True,
            "description": "检索主文本；政策场景请写清地区、机构、时间窗与同义词。",
        },
        "access_mode": {
            "type": "string",
            "required": False,
            "default": "web_search",
            "description": (
                "千帆访问模式: "
                "`web_search` | `ai_search_generations` | `ai_search_chat` | `web_summary` | "
                "`knowledgebases_search` | `chat_completions` "
                "（generations 为文档中的「智能搜索生成」路径，若平台返回 404 可改 `ai_search_chat`）"
            ),
        },
        "model": {
            "type": "string",
            "required": False,
            "default": _DEFAULT_MODEL,
            "description": "用于 ai_search_chat / chat_completions 的模型 id（如 ernie-4.5-turbo-128k）。",
        },
        "messages": {
            "type": "array",
            "required": False,
            "description": (
                "可选。仅 ``chat_completions`` 或需要多轮 ``ai_search_chat`` 时传入 "
                "OpenAI 风格 [{role, content}, ...]；省略则用单条 user=query。"
            ),
        },
        "knowledge_base_id": {
            "type": "string",
            "required": False,
            "description": (
                "`knowledgebases_search` 模式下必填：千帆 API 字段为 ``knowledgebase_ids`` 数组；"
                "此处填单个库 ID，工具会转为 `[id]` 发送（也可用 extra.knowledgebase_ids 覆盖）。"
            ),
        },
        "search_source": {
            "type": "string",
            "required": False,
            "default": "baidu_search_v2",
            "description": "智能搜索用引擎版本，建议 baidu_search_v2。",
        },
        "extra": {
            "type": "object",
            "required": False,
            "description": "合并进请求 JSON 的附加字段（如 resource_type_filter、enable_deep_search）。",
        },
    }

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        self.api_key = (api_key or os.environ.get("QIANFAN_API_KEY") or "").strip()
        self.base_url = (base_url or os.environ.get("QIANFAN_BASE_URL") or _DEFAULT_BASE).rstrip("/")

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        query = (payload.get("query") or "").strip()
        if not query:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="Missing required param: query",
            )
        if not self.api_key:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="QIANFAN_API_KEY is not set — cannot call Baidu Qianfan.",
            )

        mode = (payload.get("access_mode") or "web_search").strip().lower()
        model = (payload.get("model") or _DEFAULT_MODEL).strip()
        extra = payload.get("extra")
        if extra is not None and not isinstance(extra, dict):
            extra = None
        kb_id = (payload.get("knowledge_base_id") or "").strip()
        search_source = (payload.get("search_source") or "baidu_search_v2").strip()

        url: str
        body: dict[str, Any]

        if mode == "web_search":
            url = f"{self.base_url}/v2/ai_search/web_search"
            # Current Qianfan API expects OpenAI-style messages (plain ``query`` → 400 empty messages).
            body = _merge_extra({"messages": [{"role": "user", "content": query}]}, extra)
        elif mode == "ai_search_generations":
            url = f"{self.base_url}/v2/ai_search/generations"
            body = _merge_extra({"query": query}, extra)
        elif mode == "ai_search_chat":
            url = f"{self.base_url}/v2/ai_search/chat/completions"
            messages = payload.get("messages")
            if isinstance(messages, list) and len(messages) > 0:
                msg_list = messages
            else:
                msg_list = [{"role": "user", "content": query}]
            body = _merge_extra(
                {
                    "model": model,
                    "messages": msg_list,
                    "stream": False,
                    "search_source": search_source,
                },
                extra,
            )
        elif mode == "web_summary":
            url = f"{self.base_url}/v2/ai_search/web_summary"
            messages = payload.get("messages")
            if isinstance(messages, list) and len(messages) > 0:
                msg_list = messages
            else:
                msg_list = [{"role": "user", "content": query}]
            body = _merge_extra({"messages": msg_list, "stream": False}, extra)
        elif mode == "knowledgebases_search":
            url = f"{self.base_url}/v2/knowledgebases/search"
            kb_ids: list[str] = []
            if isinstance(extra, dict):
                raw_ids = extra.get("knowledgebase_ids")
                if isinstance(raw_ids, list):
                    kb_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
                elif isinstance(raw_ids, str) and raw_ids.strip():
                    kb_ids = [raw_ids.strip()]
            kid = kb_id or ""
            if not kid and isinstance(extra, dict):
                kid = str(extra.get("knowledge_base_id") or "").strip()
            if not kb_ids and kid.strip():
                kb_ids = [kid.strip()]
            if not kb_ids:
                return ToolExecutionResult(
                    tool_name=self.name,
                    status="failed",
                    error=(
                        "knowledgebases_search requires knowledge_base_id or extra.knowledgebase_ids "
                        "(Qianfan REST field name: knowledgebase_ids)."
                    ),
                )
            extra_clean: dict[str, Any] | None = None
            if isinstance(extra, dict):
                extra_clean = {
                    k: v
                    for k, v in extra.items()
                    if k not in ("knowledgebase_ids", "knowledge_base_id")
                }
            body = _merge_extra({"query": query, "knowledgebase_ids": kb_ids}, extra_clean)
        elif mode == "chat_completions":
            url = f"{self.base_url}/v2/chat/completions"
            messages = payload.get("messages")
            if isinstance(messages, list) and len(messages) > 0:
                msg_list = messages
            else:
                msg_list = [{"role": "user", "content": query}]
            body = _merge_extra({"model": model, "messages": msg_list, "stream": False}, extra)
        else:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=f"Unknown access_mode: {mode!r}. See tool schema for allowed values.",
            )

        try:
            with httpx.Client(timeout=_TIMEOUT, follow_redirects=True) as client:
                r = client.post(url, headers=_headers(self.api_key), json=body)
            if r.status_code >= 400:
                return ToolExecutionResult(
                    tool_name=self.name,
                    status="failed",
                    error=f"HTTP {r.status_code}: {(r.text or '')[:800]}",
                )
            try:
                data = r.json()
            except json.JSONDecodeError:
                return ToolExecutionResult(
                    tool_name=self.name,
                    status="partial",
                    output={"raw_text": (r.text or "")[:12000], "access_mode": mode, "url": url},
                )
        except httpx.HTTPError as exc:
            logger.warning("Baidu_Search HTTP error: %s", exc)
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
            )

        out: dict[str, Any] = {
            "query": query,
            "access_mode": mode,
            "provider": "baidu_qianfan",
            "request_url": url,
        }
        if mode == "web_search":
            refs = data.get("references") or data.get("search_results") or []
            out["references"] = refs[:40] if isinstance(refs, list) else refs
        elif mode == "ai_search_generations":
            refs = data.get("references") or data.get("search_results") or []
            if isinstance(refs, list) and refs:
                out["references"] = refs[:40]
            for key in ("answer", "content", "summary", "result"):
                if isinstance(data.get(key), str) and data[key].strip():
                    out["text"] = str(data[key])[:32000]
                    break
        elif mode in ("ai_search_chat", "web_summary", "chat_completions"):
            choices = data.get("choices") or []
            if choices and isinstance(choices, list):
                msg = (choices[0] or {}).get("message") or {}
                out["answer"] = (msg.get("content") or "")[:32000]
            else:
                out["response_keys"] = list(data.keys())[:50]
        else:
            out["result"] = data

        raw_s = json.dumps(data, ensure_ascii=False)
        if len(raw_s) > 45000:
            raw_s = raw_s[:45000] + "\n... [truncated for context]"
        out["raw_response_json"] = raw_s

        return ToolExecutionResult(
            tool_name=self.name,
            status="success",
            output=out,
        )
