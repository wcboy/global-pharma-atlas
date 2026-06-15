"""RunItsTool — ITS segmented regression analysis."""
from __future__ import annotations

import os
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig, run_script


class RunItsTool(BaseTool):
    name = "run_its_analysis"
    description = "Run Interrupted Time Series segmented regression via script or inline statsmodels."
    input_schema = {
        "csv_path": {"type": "string", "required": True},
        "intervention": {"type": "string", "required": False},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        csv_path = payload.get("csv_path")
        if not csv_path:
            return ToolExecutionResult(tool_name=self.name, status="failed", error="Missing required param: csv_path")
        if not os.path.exists(csv_path):
            return ToolExecutionResult(tool_name=self.name, status="failed", error=f"CSV not found: {csv_path}")

        intervention = payload.get("intervention")

        # Tier 1: dedicated script
        script = os.path.join(self.config.bot_root, "scripts", "run_its.py")
        if os.path.exists(script):
            args = ["--csv", csv_path]
            if intervention:
                args += ["--intervention", intervention]
            result = run_script(self.config.venv_python, self.config.bot_root,
                                script, args, timeout=300)
            if result["exit_code"] == 0:
                return ToolExecutionResult(
                    tool_name=self.name, status="success",
                    output={"csv": csv_path, "output": result["stdout"][:1000]},
                )
            else:
                return ToolExecutionResult(
                    tool_name=self.name, status="failed", error=result["stderr"],
                )

        # Tier 2: inline statsmodels OLS
        import pandas as pd
        import statsmodels.api as sm

        df = pd.read_csv(csv_path)
        required_cols = {"time", "outcome", "intervention"}
        if not required_cols.issubset(set(df.columns)):
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"CSV must have columns {required_cols}, found {list(df.columns)}",
            )

        df["time_after"] = df["time"] * df["intervention"]
        X = sm.add_constant(df[["time", "intervention", "time_after"]])
        model = sm.OLS(df["outcome"], X).fit()

        report_dir = os.path.join(self.config.data_dir, "reports")
        os.makedirs(report_dir, exist_ok=True)
        report_path = os.path.join(report_dir, "its_results.txt")
        with open(report_path, "w") as f:
            f.write(model.summary().as_text())

        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={
                "csv": csv_path,
                "r_squared": round(model.rsquared, 4),
                "coefficients": {
                    "const": round(model.params["const"], 4),
                    "time": round(model.params["time"], 4),
                    "intervention": round(model.params["intervention"], 4),
                    "time_after": round(model.params["time_after"], 4),
                },
                "report": report_path,
            },
        )
