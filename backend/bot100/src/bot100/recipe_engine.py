"""
BOT100 Recipe Engine — YAML workflow orchestrator.

Loads multi-step research workflows from YAML recipe files and executes them
as coordinated task chains through EventQueue. Handles step dependencies,
variable substitution, failure policies, and progress aggregation.

Recipe Format (YAML):
    version: 1
    title: "Deep Research Pipeline"
    description: "Full policy scrape → parse → analyze → broadcast cycle"
    variables:
      url:
        required: true
        description: "Target policy page URL"
      csv_path:
        required: false
        default: "data/output.csv"
    steps:
      - name: "scrape"
        action: scrape_policy
        params:
          url: "{{url}}"
        on_fail: abort          # abort | continue | retry:N
        timeout: 300            # seconds
      - name: "analyze"
        action: run_its_analysis
        params:
          csv_path: "{{csv_path}}"
        depends_on: ["scrape"]
        on_fail: continue

Usage:
    engine = RecipeEngine(event_queue=queue, recipes_dir="recipes/")
    run_id = engine.execute("deep_research", variables={"url": "https://..."})
    status = engine.get_run_status(run_id)
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

logger = logging.getLogger("BOT100_RecipeEngine")


# ---------------------------------------------------------------------------
#  Data Models
# ---------------------------------------------------------------------------

@dataclass
class RecipeStep:
    """A single step within a recipe workflow."""
    name: str
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    on_fail: str = "abort"      # "abort" | "continue" | "retry:N"
    timeout: int = 300          # seconds

    def max_retries(self) -> int:
        """Parse retry count from on_fail policy. 0 for non-retry policies."""
        if self.on_fail.startswith("retry:"):
            try:
                return int(self.on_fail.split(":")[1])
            except (ValueError, IndexError):
                return 1
        return 0


@dataclass
class Recipe:
    """Parsed recipe definition with resolved metadata."""
    name: str
    title: str
    description: str
    version: int
    variables: dict[str, dict[str, Any]]   # variable_name -> {required, default, description}
    steps: list[RecipeStep]
    source_path: str = ""


@dataclass
class StepRun:
    """Runtime state for a single step execution."""
    step: RecipeStep
    task_id: str | None = None
    status: str = "pending"     # pending | running | completed | failed | skipped
    result: dict | None = None
    error: str | None = None
    retries: int = 0
    started_at: float = 0
    ended_at: float = 0


@dataclass
class RecipeRun:
    """Runtime state for an entire recipe execution."""
    run_id: str
    recipe_name: str
    variables: dict[str, Any]
    step_runs: dict[str, StepRun]   # step_name -> StepRun
    status: str = "pending"         # pending | running | completed | failed | aborted
    started_at: float = 0
    ended_at: float = 0
    error: str | None = None


# ---------------------------------------------------------------------------
#  Variable Resolution
# ---------------------------------------------------------------------------

_VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")


def _resolve_variables(obj: Any, variables: dict[str, Any]) -> Any:
    """
    Recursively resolve {{variable}} placeholders in strings, lists, and dicts.
    Raises ValueError for unresolved required variables.
    """
    if isinstance(obj, str):
        def _replace(m):
            var_name = m.group(1)
            if var_name not in variables:
                raise ValueError(f"Unresolved variable: {{{{{var_name}}}}}")
            return str(variables[var_name])
        return _VAR_PATTERN.sub(_replace, obj)
    elif isinstance(obj, dict):
        return {k: _resolve_variables(v, variables) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_resolve_variables(item, variables) for item in obj]
    return obj


# ---------------------------------------------------------------------------
#  Recipe Engine
# ---------------------------------------------------------------------------

class RecipeEngine:
    """
    Loads YAML recipes, validates variables, and orchestrates multi-step
    execution through EventQueue with dependency tracking.

    Thread-safe: multiple recipes can run concurrently. Each run gets its own
    RecipeRun instance and is tracked independently.
    """

    def __init__(
        self,
        event_queue,
        recipes_dir: str = "recipes",
        notify_callback: Callable[[str, dict], None] | None = None,
    ):
        self._queue = event_queue
        self._recipes_dir = recipes_dir
        self._notify = notify_callback
        self._runs: dict[str, RecipeRun] = {}   # run_id -> RecipeRun
        self._lock = threading.Lock()
        self._recipes: dict[str, Recipe] = {}   # recipe_name -> Recipe (cached)

        # Pre-load recipes on init
        self._load_all_recipes()

    # ------------------------------------------------------------------
    #  Recipe Loading
    # ------------------------------------------------------------------

    def _load_all_recipes(self) -> None:
        """Scan recipes_dir and pre-load all valid YAML recipes."""
        if not os.path.isdir(self._recipes_dir):
            logger.warning(f"Recipes directory not found: {self._recipes_dir}")
            return

        for fname in os.listdir(self._recipes_dir):
            if fname.endswith((".yaml", ".yml")):
                try:
                    recipe = self._parse_recipe_file(
                        os.path.join(self._recipes_dir, fname)
                    )
                    self._recipes[recipe.name] = recipe
                    logger.info(f"Loaded recipe: {recipe.name} ({len(recipe.steps)} steps)")
                except Exception as e:
                    logger.error(f"Failed to load recipe {fname}: {e}")

    def _parse_recipe_file(self, path: str) -> Recipe:
        """Parse a single YAML recipe file into a Recipe object."""
        if yaml is None:
            raise ImportError(
                "PyYAML is required for recipe support. "
                "Install via: pip install pyyaml"
            )

        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if not isinstance(data, dict):
            raise ValueError(f"Recipe file must be a YAML dict: {path}")

        # Extract recipe name from filename (e.g., "deep_research.yaml" -> "deep_research")
        base_name = os.path.splitext(os.path.basename(path))[0]

        # Parse variable definitions
        raw_vars = data.get("variables", {})
        variables: dict[str, dict[str, Any]] = {}
        for vname, vdef in raw_vars.items():
            if isinstance(vdef, dict):
                variables[vname] = vdef
            else:
                # Simple format: just a default value
                variables[vname] = {"required": False, "default": vdef}

        # Parse steps
        raw_steps = data.get("steps", [])
        steps: list[RecipeStep] = []
        for i, s in enumerate(raw_steps):
            steps.append(RecipeStep(
                name=s.get("name", f"step_{i}"),
                action=s.get("action", ""),
                params=s.get("params", {}),
                depends_on=s.get("depends_on", []),
                on_fail=s.get("on_fail", "abort"),
                timeout=s.get("timeout", 300),
            ))

        # Validate step names are unique
        names = [s.name for s in steps]
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate step names in recipe: {path}")

        # Validate depends_on references
        name_set = set(names)
        for s in steps:
            for dep in s.depends_on:
                if dep not in name_set:
                    raise ValueError(
                        f"Step '{s.name}' depends on unknown step '{dep}' in {path}"
                    )

        return Recipe(
            name=base_name,
            title=data.get("title", base_name),
            description=data.get("description", ""),
            version=data.get("version", 1),
            variables=variables,
            steps=steps,
            source_path=path,
        )

    # ------------------------------------------------------------------
    #  Public API
    # ------------------------------------------------------------------

    def list_recipes(self) -> list[dict[str, Any]]:
        """Return metadata for all loaded recipes."""
        return [
            {
                "name": r.name,
                "title": r.title,
                "description": r.description,
                "step_count": len(r.steps),
                "variables": {
                    k: {
                        "required": v.get("required", False),
                        "description": v.get("description", ""),
                        "default": v.get("default"),
                    }
                    for k, v in r.variables.items()
                },
            }
            for r in self._recipes.values()
        ]

    def reload_recipes(self) -> int:
        """Re-scan and reload all recipes from disk. Returns count loaded."""
        self._recipes.clear()
        self._load_all_recipes()
        return len(self._recipes)

    def execute(
        self,
        recipe_name: str,
        variables: dict[str, Any] | None = None,
        priority: int = 5,
    ) -> str:
        """
        Start executing a named recipe with the given variables.

        Returns a run_id that can be used with get_run_status().
        Raises ValueError for unknown recipe or missing required variables.
        """
        recipe = self._recipes.get(recipe_name)
        if not recipe:
            available = ", ".join(self._recipes.keys()) or "(none)"
            raise ValueError(
                f"Unknown recipe: '{recipe_name}'. Available: {available}"
            )

        # Merge defaults with provided variables
        resolved_vars: dict[str, Any] = {}
        for vname, vdef in recipe.variables.items():
            if variables and vname in variables:
                resolved_vars[vname] = variables[vname]
            elif "default" in vdef:
                resolved_vars[vname] = vdef["default"]
            elif vdef.get("required", False):
                raise ValueError(
                    f"Missing required variable '{vname}' for recipe '{recipe_name}'"
                )

        # Add any extra variables not in spec (pass-through)
        if variables:
            for k, v in variables.items():
                if k not in resolved_vars:
                    resolved_vars[k] = v

        # Create run
        run_id = f"recipe_{uuid4().hex[:8]}"
        step_runs: dict[str, StepRun] = {}
        for step in recipe.steps:
            step_runs[step.name] = StepRun(step=step)

        run = RecipeRun(
            run_id=run_id,
            recipe_name=recipe_name,
            variables=resolved_vars,
            step_runs=step_runs,
            status="running",
            started_at=time.time(),
        )

        with self._lock:
            self._runs[run_id] = run

        # Launch execution in background thread
        executor = threading.Thread(
            target=self._execute_run,
            args=(run, recipe, resolved_vars, priority),
            daemon=True,
            name=f"Recipe_{run_id}",
        )
        executor.start()

        logger.info(
            f"Recipe '{recipe_name}' started: run_id={run_id}, "
            f"steps={len(recipe.steps)}, vars={list(resolved_vars.keys())}"
        )
        return run_id

    def get_run_status(self, run_id: str) -> dict[str, Any] | None:
        """Get current status of a recipe run."""
        with self._lock:
            run = self._runs.get(run_id)
        if not run:
            return None

        steps = []
        for name, sr in run.step_runs.items():
            step_dict: dict[str, Any] = {
                "name": name,
                "action": sr.step.action,
                "status": sr.status,
                "task_id": sr.task_id,
            }
            if sr.error:
                step_dict["error"] = sr.error
            if sr.started_at:
                step_dict["duration_s"] = round(
                    (sr.ended_at or time.time()) - sr.started_at, 1
                )
            steps.append(step_dict)

        return {
            "run_id": run.run_id,
            "recipe": run.recipe_name,
            "status": run.status,
            "started_at": run.started_at,
            "ended_at": run.ended_at or None,
            "elapsed_s": round(
                (run.ended_at or time.time()) - run.started_at, 1
            ),
            "steps": steps,
            "error": run.error,
        }

    # ------------------------------------------------------------------
    #  Internal Execution Engine
    # ------------------------------------------------------------------

    def _execute_run(
        self,
        run: RecipeRun,
        recipe: Recipe,
        variables: dict[str, Any],
        priority: int,
    ) -> None:
        """
        Execute recipe steps respecting dependency order.

        Uses topological ordering: a step runs only when all its dependencies
        have completed successfully. Steps with no dependencies run immediately.
        """
        completed: set[str] = set()
        failed: set[str] = set()

        # Build step lookup
        {s.name: s for s in recipe.steps}

        while len(completed) + len(failed) < len(recipe.steps):
            # Find runnable steps (dependencies met, not yet started)
            runnable = []
            for step in recipe.steps:
                sr = run.step_runs[step.name]
                if sr.status != "pending":
                    continue
                # Check all dependencies are completed
                deps_met = all(d in completed for d in step.depends_on)
                # Check if any dependency failed and policy is abort
                deps_failed = any(d in failed for d in step.depends_on)

                if deps_failed:
                    # Dependency failed — skip this step
                    sr.status = "skipped"
                    sr.error = f"Dependency failed: {[d for d in step.depends_on if d in failed]}"
                    failed.add(step.name)
                    logger.warning(
                        f"[{run.run_id}] Step '{step.name}' skipped: "
                        f"dependency failed"
                    )
                    continue

                if deps_met:
                    runnable.append(step)

            if not runnable:
                # No progress possible — check for deadlock
                pending = [
                    s.name for s in recipe.steps
                    if run.step_runs[s.name].status == "pending"
                ]
                if pending:
                    error_msg = f"Recipe deadlocked: steps {pending} cannot run"
                    run.error = error_msg
                    run.status = "failed"
                    run.ended_at = time.time()
                    logger.error(f"[{run.run_id}] {error_msg}")
                    return
                break

            # Execute runnable steps sequentially (within a recipe, steps are
            # ordered; parallel execution is handled across recipes/tasks)
            for step in runnable:
                sr = run.step_runs[step.name]
                success = self._execute_step(run, sr, variables, priority)

                if success:
                    completed.add(step.name)
                else:
                    if step.on_fail == "abort":
                        run.status = "aborted"
                        run.error = f"Step '{step.name}' failed (on_fail=abort)"
                        run.ended_at = time.time()
                        logger.error(
                            f"[{run.run_id}] Recipe aborted at step '{step.name}'"
                        )
                        return
                    elif step.on_fail == "continue":
                        failed.add(step.name)
                        logger.warning(
                            f"[{run.run_id}] Step '{step.name}' failed but "
                            f"continuing (on_fail=continue)"
                        )
                    elif step.on_fail.startswith("retry:"):
                        max_r = step.max_retries()
                        if sr.retries < max_r:
                            sr.retries += 1
                            sr.status = "pending"
                            sr.error = None
                            logger.info(
                                f"[{run.run_id}] Retrying step '{step.name}' "
                                f"({sr.retries}/{max_r})"
                            )
                        else:
                            failed.add(step.name)
                            logger.error(
                                f"[{run.run_id}] Step '{step.name}' exhausted "
                                f"retries ({max_r})"
                            )
                    else:
                        failed.add(step.name)

        # Final status
        if failed:
            run.status = "partial" if completed else "failed"
        else:
            run.status = "completed"
        run.ended_at = time.time()

        logger.info(
            f"[{run.run_id}] Recipe '{run.recipe_name}' finished: "
            f"status={run.status}, completed={len(completed)}, "
            f"failed={len(failed)}"
        )

    def _execute_step(
        self,
        run: RecipeRun,
        step_run: StepRun,
        variables: dict[str, Any],
        priority: int,
    ) -> bool:
        """
        Execute a single recipe step via EventQueue.

        1. Resolve variable placeholders in params.
        2. Submit task to EventQueue with target_bot='MCP'.
        3. Poll for completion within timeout.
        4. Return True if step succeeded.
        """
        step = step_run.step
        step_run.status = "running"
        step_run.started_at = time.time()

        # Resolve variables in params
        try:
            resolved_params = _resolve_variables(step.params, variables)
        except ValueError as e:
            step_run.status = "failed"
            step_run.error = f"Variable resolution error: {e}"
            step_run.ended_at = time.time()
            return False

        # Submit to queue
        logger.info(f"[{run.run_id}] Submitting step '{step.name}': action={step.action}")
        task_id = self._queue.enqueue(
            action=step.action,
            params=resolved_params,
            target_bot="MCP",
            priority=priority,
        )
        step_run.task_id = task_id

        # Poll for completion
        deadline = time.time() + step.timeout
        while time.time() < deadline:
            result = self._queue.get_result(task_id)
            if result is None:
                step_run.status = "failed"
                step_run.error = "Task disappeared from queue"
                step_run.ended_at = time.time()
                return False

            status = result.get("status", "")

            if status == "done":
                step_run.status = "completed"
                step_run.result = result.get("output")
                step_run.ended_at = time.time()
                return True
            elif status in ("failed", "cancelled"):
                step_run.status = "failed"
                step_run.error = result.get("error", f"Task ended with status: {status}")
                step_run.ended_at = time.time()
                return False

            # Still pending/running — wait and retry
            time.sleep(1.0)

        # Timeout
        step_run.status = "failed"
        step_run.error = f"Timeout after {step.timeout}s"
        step_run.ended_at = time.time()

        # Best-effort cancel of timed-out task
        try:
            self._queue.cancel(task_id)
        except Exception:
            pass

        return False
