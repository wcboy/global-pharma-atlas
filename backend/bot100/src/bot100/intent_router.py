"""
BOT100 Intent Router — Natural Language Expert Matching

Routes user intent to appropriate Expert based on:
1. Layer 0: Explicit expert specification bypass
2. Layer 1: Weighted keyword + semantic pattern matching
3. Layer 2: LLM disambiguation for ambiguous matches

Usage:
    router = IntentRouter(bot_root="/path/to/BOT100")
    match = router.match("我要分析集采政策效果")
    print(match.expert_id)  # "IEVBP"
    print(match.requires_pre_create)  # True
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class IntentMatch:
    """Result of intent routing for a user input."""
    expert_id: str
    confidence: float
    matched_keywords: list[str] = field(default_factory=list)
    matched_patterns: list[str] = field(default_factory=list)
    requires_pre_create: bool = False
    pre_create_config: dict[str, Any] | None = None
    is_explicit: bool = False
    expert_description: str = ""


class IntentRouter:
    """
    Natural language intent router for Expert matching.

    Attributes:
        bot_root: Path to BOT100 project root
        config: Loaded intent_router.json configuration
        experts_index: Mapping of expert_id to expert metadata
    """

    def __init__(self, bot_root: str):
        self.bot_root = Path(bot_root)
        self.router_config_path = self.bot_root / ".agents/skills/prospec/experts/intent_router.json"
        self.config = self._load_config()

    def _load_config(self) -> dict:
        """Load intent_router.json configuration."""
        if not self.router_config_path.exists():
            return {"experts": [], "fallback_behavior": {}, "routing_layers": {}}

        with open(self.router_config_path, encoding="utf-8") as f:
            return json.load(f)

    def match(self, user_input: str, llm_client: Any | None = None) -> IntentMatch:
        """
        Main routing logic with 3-layer matching.

        Args:
            user_input: Natural language input from user
            llm_client: Optional LLM client for disambiguation (Layer 2)

        Returns:
            IntentMatch with expert_id and pre_create configuration
        """
        # Layer 0: Check for explicit expert specification
        explicit_match = self._check_explicit_expert(user_input)
        if explicit_match:
            return explicit_match

        # Layer 1: Keyword + semantic pattern matching
        keyword_matches = self._keyword_matching(user_input)

        if len(keyword_matches) == 1 and keyword_matches[0].confidence >= 0.5:
            # Single confident match
            return keyword_matches[0]

        elif len(keyword_matches) >= 2:
            # Multiple matches - check if any are above threshold
            above_threshold = [m for m in keyword_matches if m.confidence >= 0.5]

            if len(above_threshold) == 1:
                # Only one above threshold
                return above_threshold[0]

            elif len(above_threshold) >= 2:
                # Ambiguous - Layer 2: LLM disambiguation
                if llm_client:
                    return self._llm_disambiguation(user_input, above_threshold, llm_client)
                else:
                    # No LLM client - return highest confidence
                    return max(above_threshold, key=lambda x: x.confidence)

        # No match - fallback
        return self._handle_no_match(user_input)

    def _check_explicit_expert(self, user_input: str) -> IntentMatch | None:
        """
        Layer 0: Check if user explicitly specified an expert.

        Patterns like "用 IEVBP 分析..." or "/HE_EVAL" bypass keyword matching.
        """
        explicit_config = self.config.get("explicit_expert_bypass", {})
        patterns = explicit_config.get("patterns", [])

        for expert_config in self.config.get("experts", []):
            if not expert_config.get("enabled", True):
                continue

            expert_id = expert_config["expert_id"]

            for pattern_template in patterns:
                # Replace {expert_id} placeholder with actual expert_id
                pattern = pattern_template.replace("{expert_id}", expert_id)

                if re.search(pattern, user_input, re.IGNORECASE):
                    pre_create = expert_config.get("pre_create", {"enabled": False})

                    return IntentMatch(
                        expert_id=expert_id,
                        confidence=1.0,
                        matched_keywords=[],
                        matched_patterns=[pattern],
                        requires_pre_create=pre_create.get("enabled", False),
                        pre_create_config=pre_create if pre_create.get("enabled") else None,
                        is_explicit=True,
                        expert_description=expert_config.get("description", "")
                    )

        return None

    def _keyword_matching(self, user_input: str) -> list[IntentMatch]:
        """
        Layer 1: Weighted keyword + semantic pattern matching.

        Weights:
        - primary: 0.4
        - secondary: 0.2
        - tertiary: 0.1
        - semantic_patterns: 0.3
        """
        matches = []
        user_input_lower = user_input.lower()

        weights = self.config.get("routing_layers", {}).get("layer_1_keywords", {}).get(
            "weights",
            {"primary": 0.4, "secondary": 0.2, "tertiary": 0.1, "semantic_patterns": 0.3}
        )

        for expert_config in self.config.get("experts", []):
            if not expert_config.get("enabled", True):
                continue

            expert_id = expert_config["expert_id"]
            matched_keywords = []
            matched_patterns = []
            confidence = 0.0

            # Check primary keywords (weight: 0.4)
            primary = expert_config.get("trigger_keywords", {}).get("primary", [])
            for kw in primary:
                if kw.lower() in user_input_lower:
                    matched_keywords.append(kw)
                    confidence += weights.get("primary", 0.4)

            # Check secondary keywords (weight: 0.2)
            secondary = expert_config.get("trigger_keywords", {}).get("secondary", [])
            for kw in secondary:
                if kw.lower() in user_input_lower:
                    matched_keywords.append(kw)
                    confidence += weights.get("secondary", 0.2)

            # Check tertiary keywords (weight: 0.1)
            tertiary = expert_config.get("trigger_keywords", {}).get("tertiary", [])
            for kw in tertiary:
                if kw.lower() in user_input_lower:
                    matched_keywords.append(kw)
                    confidence += weights.get("tertiary", 0.1)

            # Check semantic patterns (weight: 0.3)
            patterns = expert_config.get("semantic_patterns", [])
            for pattern in patterns:
                try:
                    if re.search(pattern, user_input, re.IGNORECASE):
                        matched_patterns.append(pattern)
                        confidence += weights.get("semantic_patterns", 0.3)
                except re.error:
                    # Invalid regex pattern, skip
                    pass

            # Deduplicate keywords
            matched_keywords = list(set(matched_keywords))

            if confidence > 0:
                pre_create = expert_config.get("pre_create", {"enabled": False})

                matches.append(IntentMatch(
                    expert_id=expert_id,
                    confidence=min(confidence, 1.0),  # Cap at 1.0
                    matched_keywords=matched_keywords,
                    matched_patterns=matched_patterns,
                    requires_pre_create=pre_create.get("enabled", False),
                    pre_create_config=pre_create if pre_create.get("enabled") else None,
                    is_explicit=False,
                    expert_description=expert_config.get("description", "")
                ))

        # Sort by confidence descending
        return sorted(matches, key=lambda x: x.confidence, reverse=True)

    def _llm_disambiguation(
        self,
        user_input: str,
        matches: list[IntentMatch],
        llm_client: Any
    ) -> IntentMatch:
        """
        Layer 2: Use LLM to disambiguate between multiple expert matches.

        Args:
            user_input: Original user input
            matches: List of IntentMatch objects with confidence > threshold
            llm_client: LLM client with generate/chat method

        Returns:
            Single IntentMatch selected by LLM
        """
        prompt_template = self.config.get("routing_layers", {}).get("layer_2_llm", {}).get(
            "prompt_template",
            "用户输入：{user_input}\n\n匹配到的专家：\n{matched_experts}\n\n请判断最匹配的专家ID，只返回专家ID。"
        )

        # Build expert descriptions
        expert_descriptions = []
        for i, m in enumerate(matches, 1):
            expert_descriptions.append(
                f"{i}. {m.expert_id} (置信度: {m.confidence:.2f})\n"
                f"   匹配关键词: {', '.join(m.matched_keywords[:5])}\n"
                f"   描述: {m.expert_description}"
            )

        prompt = prompt_template.format(
            user_input=user_input,
            matched_experts="\n".join(expert_descriptions)
        )

        try:
            # Call LLM (implementation depends on llm_client interface)
            if hasattr(llm_client, 'generate'):
                response = llm_client.generate(prompt)
            elif hasattr(llm_client, 'chat'):
                response = llm_client.chat(prompt)
            elif hasattr(llm_client, 'invoke'):
                response = llm_client.invoke(prompt)
            else:
                # Fallback to highest confidence
                return matches[0]

            # Parse response to extract expert_id
            response_text = response if isinstance(response, str) else str(response)

            for match in matches:
                if match.expert_id in response_text:
                    return match

            # If no expert_id found in response, return highest confidence
            return matches[0]

        except Exception:
            # On error, return highest confidence match
            return matches[0]

    def _handle_no_match(self, user_input: str) -> IntentMatch:
        """Handle case where no expert matches."""
        return IntentMatch(
            expert_id="UNKNOWN",
            confidence=0.0,
            matched_keywords=[],
            matched_patterns=[],
            requires_pre_create=False,
            pre_create_config=None,
            is_explicit=False,
            expert_description=""
        )

    def get_fallback_message(self) -> str:
        """Get fallback message for no-match scenario."""
        return self.config.get("fallback_behavior", {}).get("no_match", {}).get(
            "message",
            "我无法识别您的研究需求，请明确指定研究方法或专家。"
        )

    def get_all_experts(self) -> list[dict[str, Any]]:
        """Get list of all enabled experts with their configurations."""
        return [
            {
                "expert_id": e["expert_id"],
                "description": e.get("description", ""),
                "pre_create_enabled": e.get("pre_create", {}).get("enabled", False)
            }
            for e in self.config.get("experts", [])
            if e.get("enabled", True)
        ]


# Convenience function for quick routing
def route_intent(user_input: str, bot_root: str = None, llm_client: Any = None) -> IntentMatch:
    """
    Convenience function for quick intent routing.

    Args:
        user_input: Natural language input from user
        bot_root: Path to BOT100 project root (auto-detected if None)
        llm_client: Optional LLM client for disambiguation

    Returns:
        IntentMatch with expert_id and pre_create configuration
    """
    if bot_root is None:
        # Try to auto-detect bot_root
        current = Path.cwd()
        while current != current.parent:
            if (current / ".agents" / "skills" / "prospec").exists():
                bot_root = str(current)
                break
            current = current.parent

        if bot_root is None:
            raise ValueError("Could not auto-detect BOT100 root. Please provide bot_root parameter.")

    router = IntentRouter(bot_root)
    return router.match(user_input, llm_client)


if __name__ == "__main__":
    # Test the router

    test_inputs = [
        "我要分析集采政策对药品价格的影响",
        "用 HE_EVAL 评价某药品的成本效果",
        "研究药品价格变化",
        "今天天气怎么样",
        "帮我做一个博弈论分析",
    ]

    router = IntentRouter(bot_root=str(Path(__file__).parent.parent.parent))

    print("=" * 60)
    print("BOT100 Intent Router Test")
    print("=" * 60)

    for inp in test_inputs:
        match = router.match(inp)
        print(f"\n输入: {inp}")
        print(f"匹配专家: {match.expert_id}")
        print(f"置信度: {match.confidence:.2f}")
        print(f"匹配关键词: {match.matched_keywords}")
        print(f"需要预对话: {match.requires_pre_create}")
        print(f"显式指定: {match.is_explicit}")
        print("-" * 40)
