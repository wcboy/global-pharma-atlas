"""
BOT100 Harness — Role Switch Orchestrator

Enables E1/E3/E4 sub-experts to switch roles within the same session,
maintaining context continuity for interactive tasks.

Usage:
    orchestrator = RoleSwitchOrchestrator(bot_root="/path/to/BOT100")
    prompt = orchestrator.switch_to("IEVBP", "E1_strategist")
    # Inject prompt into current LLM context
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_RoleSwitch")


@dataclass
class RoleContext:
    """Current role context for a sub-expert."""
    expert_id: str
    role_file: str
    definition: str
    stage_id: str | None = None
    allowed_tools: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    knowledge_files: list[str] = field(default_factory=list)


class RoleSwitchOrchestrator:
    """
    Orchestrates role switching for sub-experts that use Role-Switch
    execution mechanism (E1 Strategist, E3 DataArchitect, E4 Analyst).

    Role-Switch vs True Fission:
    - Role-Switch: Same session, context shared, zero cold-start overhead
    - True Fission: Independent subagent, context isolated, for parallel/audit

    When to use Role-Switch:
    - Multi-turn interactive tasks (E1's 5-round dialogue)
    - Tasks requiring context from previous turns
    - Sequential stages within same expert (E4's S5→S6→S7)
    """

    # Expert ID to council directory mapping
    EXPERT_COUNCIL_DIR = {
        "IEVBP": "ievbp",
    }

    # Stage to expert mapping (from pipeline.json)
    STAGE_OWNERS = {
        "S0_REQUIREMENT_DIALOGUE": "E1_strategist",
        "S0_SCOPE_CONFIRMATION": "E1_strategist",
        "S1_SCRAPING": "E2_collector",  # True Fission
        "S2_CLEANING": "E2_collector",  # True Fission
        "S3_LLM_EXTRACTION": "E2_collector",  # True Fission
        "S4_DATABASE_CONSTRUCTION": "E3_data_architect",
        "S5_ITS_MODELING": "E4_analyst",
        "S6_VISUALIZATION": "E4_analyst",
        "S7_REPORT": "E4_analyst",
    }

    # Role-switch capable experts (E1, E3, E4)
    ROLE_SWITCH_EXPERTS = {"E1_strategist", "E3_data_architect", "E4_analyst"}

    def __init__(self, bot_root: str):
        """
        Initialize the orchestrator.

        Args:
            bot_root: Path to BOT100 root directory
        """
        self.bot_root = Path(bot_root)
        self.current_role: RoleContext | None = None
        self.role_history: list[RoleContext] = []

    @property
    def skills_dir(self) -> Path:
        """Path to .agents/skills directory."""
        return self.bot_root / ".agents" / "skills"

    def get_council_path(self, expert_group: str) -> Path:
        """Get the council directory for an expert group."""
        self.EXPERT_COUNCIL_DIR.get(expert_group, expert_group.lower())
        return (self.skills_dir / "prospec" / "experts" / expert_group / "council")

    def switch_to(
        self,
        expert_group: str,
        role_name: str,
        stage_id: str | None = None,
        additional_context: dict[str, Any] | None = None,
    ) -> str:
        """
        Switch to a specified sub-expert role.

        Args:
            expert_group: Expert group ID (e.g., "IEVBP")
            role_name: Role file name without extension (e.g., "E1_strategist")
            stage_id: Optional stage being executed
            additional_context: Optional additional context to inject

        Returns:
            Prompt string to inject into LLM context

        Raises:
            ValueError: If role is not role-switch capable
            FileNotFoundError: If role definition file not found
        """
        # Validate role-switch capability
        if role_name not in self.ROLE_SWITCH_EXPERTS:
            raise ValueError(
                f"Role '{role_name}' is not role-switch capable. "
                f"Role-switch experts: {self.ROLE_SWITCH_EXPERTS}. "
                f"For {role_name}, use True Fission (Agent tool)."
            )

        # Load role definition
        role_file = f"{role_name}.md"
        role_path = self.get_council_path(expert_group) / role_file

        if not role_path.exists():
            raise FileNotFoundError(f"Role definition not found: {role_path}")

        role_definition = role_path.read_text(encoding="utf-8")

        # Parse role constraints from definition
        allowed_tools = self._parse_allowed_tools(role_definition)
        constraints = self._parse_constraints(role_definition)
        knowledge_files = self._get_knowledge_files(expert_group, role_name)

        # Create role context
        self.current_role = RoleContext(
            expert_id=role_name,
            role_file=role_file,
            definition=role_definition,
            stage_id=stage_id,
            allowed_tools=allowed_tools,
            constraints=constraints,
            knowledge_files=knowledge_files,
        )

        # Track history
        self.role_history.append(self.current_role)

        logger.info(f"Switched to role: {role_name} for stage: {stage_id}")

        # Build injection prompt
        return self._build_injection_prompt(additional_context)

    def switch_for_stage(
        self,
        expert_group: str,
        stage_id: str,
        additional_context: dict[str, Any] | None = None,
    ) -> str:
        """
        Switch to the appropriate role for a given stage.

        Args:
            expert_group: Expert group ID (e.g., "IEVBP")
            stage_id: Stage identifier (e.g., "S0_REQUIREMENT_DIALOGUE")
            additional_context: Optional additional context

        Returns:
            Prompt string to inject

        Raises:
            ValueError: If stage requires True Fission expert
        """
        role_name = self.STAGE_OWNERS.get(stage_id)

        if role_name is None:
            raise ValueError(f"Unknown stage: {stage_id}")

        if role_name not in self.ROLE_SWITCH_EXPERTS:
            raise ValueError(
                f"Stage '{stage_id}' is owned by '{role_name}' which requires "
                f"True Fission (Agent tool), not Role-Switch."
            )

        return self.switch_to(expert_group, role_name, stage_id, additional_context)

    def get_current_context(self) -> RoleContext | None:
        """Get the current role context."""
        return self.current_role

    def get_allowed_tools(self) -> list[str]:
        """Get tools allowed for current role."""
        if self.current_role is None:
            return []
        return self.current_role.allowed_tools

    def check_tool_permission(self, tool_name: str) -> bool:
        """Check if a tool is allowed for current role."""
        if self.current_role is None:
            return True  # No role active, allow all
        return tool_name in self.current_role.allowed_tools or not self.current_role.allowed_tools

    def load_knowledge(self) -> dict[str, str]:
        """
        Load knowledge files for the current role.

        Returns:
            Dict mapping filename to content
        """
        if self.current_role is None:
            return {}

        knowledge_dir = (
            self.skills_dir / "prospec" / "experts" /
            self._get_expert_group_for_role(self.current_role.expert_id) / "knowledge"
        )

        knowledge = {}
        for filename in self.current_role.knowledge_files:
            path = knowledge_dir / filename
            if path.exists():
                knowledge[filename] = path.read_text(encoding="utf-8")
            else:
                logger.warning(f"Knowledge file not found: {path}")

        return knowledge

    def reset(self) -> None:
        """Reset to no active role."""
        self.current_role = None
        logger.info("Role reset to none")

    def _build_injection_prompt(
        self,
        additional_context: dict[str, Any] | None = None,
    ) -> str:
        """Build the prompt to inject into LLM context."""
        if self.current_role is None:
            return ""

        lines = [
            "## Role Switch Notification",
            "",
            f"You have switched to **{self.current_role.expert_id}** role.",
            "",
            "### Role Definition",
            "",
            self.current_role.definition[:8000],  # Truncate to avoid context bloat
        ]

        if self.current_role.stage_id:
            lines.extend([
                "",
                f"### Current Stage: {self.current_role.stage_id}",
            ])

        if self.current_role.constraints:
            lines.extend([
                "",
                "### Constraints",
            ])
            for constraint in self.current_role.constraints:
                lines.append(f"- {constraint}")

        if additional_context:
            lines.extend([
                "",
                "### Additional Context",
            ])
            for key, value in additional_context.items():
                lines.append(f"- **{key}**: {value}")

        lines.extend([
            "",
            "### Instructions",
            "- Execute only the stages assigned to this role",
            "- Use only the tools allowed for this role",
            "- Follow the output standards defined for this role",
            "- When complete, report back for role transition or termination",
        ])

        return "\n".join(lines)

    def _parse_allowed_tools(self, definition: str) -> list[str]:
        """Parse allowed tools from role definition."""
        tools = []
        in_tools_section = False

        for line in definition.split("\n"):
            if "## Tools" in line or "### Tools" in line or "**Tools**" in line:
                in_tools_section = True
                continue
            if in_tools_section and line.startswith("##"):
                break
            if in_tools_section and line.strip().startswith("-"):
                # Extract tool name from markdown list
                tool_match = line.strip().lstrip("- ").split("|")[0].strip()
                if tool_match and not tool_match.startswith("["):
                    tools.append(tool_match)
            if in_tools_section and "`" in line:
                # Extract tool name from code span
                import re
                matches = re.findall(r"`([^`]+)`", line)
                tools.extend(matches)

        return list(set(tools))  # Dedupe

    def _parse_constraints(self, definition: str) -> list[str]:
        """Parse constraints from role definition."""
        constraints = []
        in_constraints_section = False

        for line in definition.split("\n"):
            if "## Constraints" in line or "### Constraints" in line:
                in_constraints_section = True
                continue
            if in_constraints_section and line.startswith("##"):
                break
            if in_constraints_section and line.strip().startswith("-"):
                constraints.append(line.strip().lstrip("- "))
            if in_constraints_section and "❌" in line:
                constraints.append(line.strip())

        return constraints

    def _get_knowledge_files(self, expert_group: str, role_name: str) -> list[str]:
        """Get knowledge files relevant to a role."""
        # All IEVBP roles have access to knowledge files
        if expert_group == "IEVBP":
            return [
                "LEARNINGS.md",
                "ERRORS.md",
                "failure_logs.json",
                "cleaning_playbook.md",
            ]
        return []

    def _get_expert_group_for_role(self, role_name: str) -> str:
        """Get the expert group for a role name."""
        # Currently only IEVBP is implemented
        return "IEVBP"


# Convenience functions for common operations

def create_e1_context(bot_root: str, stage_id: str = "S0_REQUIREMENT_DIALOGUE") -> dict[str, Any]:
    """
    Create context for E1 Strategist role switch.

    Args:
        bot_root: Path to BOT100 root
        stage_id: Stage being executed

    Returns:
        Dict with role context and injection prompt
    """
    orchestrator = RoleSwitchOrchestrator(bot_root)
    prompt = orchestrator.switch_to("IEVBP", "E1_strategist", stage_id)
    return {
        "orchestrator": orchestrator,
        "prompt": prompt,
        "role": orchestrator.current_role,
    }


def create_e3_context(bot_root: str, stage_id: str = "S4_DATABASE_CONSTRUCTION") -> dict[str, Any]:
    """
    Create context for E3 DataArchitect role switch.

    Args:
        bot_root: Path to BOT100 root
        stage_id: Stage being executed

    Returns:
        Dict with role context and injection prompt
    """
    orchestrator = RoleSwitchOrchestrator(bot_root)
    prompt = orchestrator.switch_to("IEVBP", "E3_data_architect", stage_id)
    return {
        "orchestrator": orchestrator,
        "prompt": prompt,
        "role": orchestrator.current_role,
    }


def create_e4_context(bot_root: str, stage_id: str = "S5_ITS_MODELING") -> dict[str, Any]:
    """
    Create context for E4 Analyst role switch.

    Args:
        bot_root: Path to BOT100 root
        stage_id: Stage being executed

    Returns:
        Dict with role context and injection prompt
    """
    orchestrator = RoleSwitchOrchestrator(bot_root)
    prompt = orchestrator.switch_to("IEVBP", "E4_analyst", stage_id)
    return {
        "orchestrator": orchestrator,
        "prompt": prompt,
        "role": orchestrator.current_role,
    }
