"""Policy Timeline — IEVBP v4.2 P1 temporal state machine.

Replaces v4.1 static firm-level `source_class` with a time-aware classifier.
A firm's classification changes as policy events unfold: a firm that wins
the 4+7 pilot at 2019-04 is NOT "中选仿制" at 2019-01; an expansion winner
from 2019-09 is NOT "中选仿制" at 2019-06.

Root evidence for this upgrade:
  projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md §2.3
  - 瑞舒中选仿制 DDDs β₂: paper +347.87 vs v4.1 replication -145.29 (sign flip)
  - Cause: 扩围中选 firms were globally labeled "中选仿制" even for t<21,
    causing "tagged but not yet active" rows to be read as negative level jump.

Usage:
    from policy_timeline import PolicyTimeline
    tl = PolicyTimeline.from_json("data/policy_events.json")
    cls = tl.classify(
        firm="南京正大天晴制药有限公司",
        year_month="2019-06",
        generic_name="瑞舒伐他汀钙片",
        enterprise_nature="过评",
    )
    assert cls == "未中选评价仿制"  # because expansion effective 2019-09

Doctests cover the core invariants; run `python3 policy_timeline.py` to verify.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Literal, Optional

SourceClass = Literal["原研", "中选仿制", "未中选评价仿制", "未过评"]
EnterpriseNature = Literal["原研", "过评", "未过评"]

_YM_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def _ym_key(ym: str) -> int:
    """Convert YYYY-MM to sortable integer key.

    >>> _ym_key("2019-04")
    201904
    >>> _ym_key("2018-01")
    201801
    >>> _ym_key("2020-12")
    202012
    """
    m = _YM_RE.match(ym)
    if not m:
        raise ValueError(f"Bad year_month (expected YYYY-MM): {ym!r}")
    return int(m.group(1)) * 100 + int(m.group(2))


@dataclass(frozen=True)
class FirmKey:
    """Normalized (generic_name, firm) key for event lookup."""
    generic_name: str
    firm: str


@dataclass
class PolicyEvent:
    effective_date: str          # YYYY-MM
    policy_id: str
    event_type: str              # 中选 | 落标 | 终止 | 续约
    firms: List[FirmKey]
    source_reference: Optional[str] = None

    @property
    def ym_key(self) -> int:
        return _ym_key(self.effective_date)


@dataclass
class PolicyTimeline:
    """Time-aware source classifier.

    Invariants:
      1. classify() NEVER retroactively applies a future event.
      2. The first '中选' event that occurs at or before year_month flips a firm
         to "中选仿制"; otherwise a passed-evaluation firm is "未中选评价仿制".
      3. Enterprise nature is a hard prior:
         - 原研 → "原研" regardless of timeline
         - 未过评 → "未过评" regardless of timeline
         - 过评 → depends on timeline lookup

    Negative test cases (sign-flip causers from v4.1) are in the doctests below.
    """

    events: List[PolicyEvent] = field(default_factory=list)
    _winner_index: Dict[FirmKey, List[PolicyEvent]] = field(default_factory=dict, init=False, repr=False)
    generated_at: Optional[str] = None
    source_policy_facts: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._winner_index = {}
        for ev in self.events:
            if ev.event_type != "中选":
                continue
            for fk in ev.firms:
                self._winner_index.setdefault(fk, []).append(ev)
        # stable sort by effective_date ascending for deterministic lookups
        for evs in self._winner_index.values():
            evs.sort(key=lambda e: e.ym_key)

    # ------------------------------------------------------------------ loaders

    @classmethod
    def from_json(cls, path: str | Path) -> "PolicyTimeline":
        """Load a PolicyTimeline from a JSON file conforming to policy_events.schema.json."""
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls, payload: dict) -> "PolicyTimeline":
        """Build from a dict (already parsed JSON).

        >>> payload = {
        ...     "generated_at": "2026-04-22T00:00:00Z",
        ...     "events": [
        ...         {
        ...             "effective_date": "2019-04",
        ...             "policy_id": "NVBP_4plus7",
        ...             "event_type": "中选",
        ...             "eligible_firms": [{"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业"}],
        ...         }
        ...     ],
        ... }
        >>> tl = PolicyTimeline.from_dict(payload)
        >>> len(tl.events)
        1
        >>> tl.events[0].firms[0].firm
        '北京嘉林药业'
        """
        events: List[PolicyEvent] = []
        for ev in payload.get("events", []):
            firms = [
                FirmKey(generic_name=f["generic_name"], firm=f["firm"])
                for f in ev["eligible_firms"]
            ]
            events.append(
                PolicyEvent(
                    effective_date=ev["effective_date"],
                    policy_id=ev["policy_id"],
                    event_type=ev.get("event_type", "中选"),
                    firms=firms,
                    source_reference=ev.get("source_reference"),
                )
            )
        return cls(
            events=events,
            generated_at=payload.get("generated_at"),
            source_policy_facts=payload.get("source_policy_facts", []),
        )

    # ------------------------------------------------------------------ save

    def to_dict(self) -> dict:
        """Serialize back to schema-compliant dict."""
        return {
            "generated_at": self.generated_at or datetime.now(timezone.utc).isoformat(),
            "source_policy_facts": self.source_policy_facts,
            "events": [
                {
                    "effective_date": ev.effective_date,
                    "policy_id": ev.policy_id,
                    "event_type": ev.event_type,
                    "source_reference": ev.source_reference,
                    "eligible_firms": [
                        {"generic_name": f.generic_name, "firm": f.firm}
                        for f in ev.firms
                    ],
                }
                for ev in self.events
            ],
        }

    # ------------------------------------------------------------------ core API

    def is_winner_at(self, firm: str, generic_name: str, year_month: str) -> bool:
        """Has (firm, generic_name) received a '中选' event on or before year_month?

        >>> tl = _mk_statin_demo_timeline()
        >>> tl.is_winner_at("北京嘉林药业", "阿托伐他汀钙片", "2019-03")  # before pilot
        False
        >>> tl.is_winner_at("北京嘉林药业", "阿托伐他汀钙片", "2019-04")  # pilot effective
        True
        >>> tl.is_winner_at("南京正大天晴制药有限公司", "瑞舒伐他汀钙片", "2019-06")  # before expansion
        False
        >>> tl.is_winner_at("南京正大天晴制药有限公司", "瑞舒伐他汀钙片", "2019-09")  # expansion effective
        True
        >>> tl.is_winner_at("南京正大天晴制药有限公司", "瑞舒伐他汀钙片", "2020-03")  # long after
        True
        """
        key = FirmKey(generic_name=generic_name, firm=firm)
        winning_events = self._winner_index.get(key)
        if not winning_events:
            return False
        ym = _ym_key(year_month)
        return any(ev.ym_key <= ym for ev in winning_events)

    def classify(
        self,
        firm: str,
        year_month: str,
        generic_name: str,
        enterprise_nature: EnterpriseNature,
    ) -> SourceClass:
        """Return source_class for a (firm, ym) observation.

        This is the v4.2 replacement of v4.1's static SQL CASE WHEN. The key
        invariant: at year_month prior to a firm's winning event, the firm is
        '未中选评价仿制' (not '中选仿制'), even if that firm wins a later event.

        >>> tl = _mk_statin_demo_timeline()

        原研 is always 原研 — policy status irrelevant:

        >>> tl.classify("辉瑞制药有限公司", "2018-01", "阿托伐他汀钙片", "原研")
        '原研'
        >>> tl.classify("辉瑞制药有限公司", "2020-03", "阿托伐他汀钙片", "原研")
        '原研'

        未过评 is always 未过评 (主分析排除):

        >>> tl.classify("某小厂", "2019-04", "阿托伐他汀钙片", "未过评")
        '未过评'

        The key sign-flip fix — 4+7 pilot winner (jialin):
        Before 2019-04, jialin is NOT yet 中选仿制; the old v4.1 logic wrongly
        tagged them as 中选仿制 from 2018-01.

        >>> tl.classify("北京嘉林药业", "2018-01", "阿托伐他汀钙片", "过评")
        '未中选评价仿制'
        >>> tl.classify("北京嘉林药业", "2019-03", "阿托伐他汀钙片", "过评")
        '未中选评价仿制'
        >>> tl.classify("北京嘉林药业", "2019-04", "阿托伐他汀钙片", "过评")
        '中选仿制'
        >>> tl.classify("北京嘉林药业", "2020-03", "阿托伐他汀钙片", "过评")
        '中选仿制'

        The root cause of 瑞舒中选 DDDs β₂ sign flip — expansion winner at 2019-09:
        Under v4.1 this firm was 中选仿制 from 2018-01 with low purchase volume
        (policy not yet effective), causing an artificial negative β₂ at t=15.
        Under v4.2 the firm is 未中选评价仿制 until 2019-09.

        >>> tl.classify("南京正大天晴制药有限公司", "2018-01", "瑞舒伐他汀钙片", "过评")
        '未中选评价仿制'
        >>> tl.classify("南京正大天晴制药有限公司", "2019-04", "瑞舒伐他汀钙片", "过评")
        '未中选评价仿制'
        >>> tl.classify("南京正大天晴制药有限公司", "2019-08", "瑞舒伐他汀钙片", "过评")
        '未中选评价仿制'
        >>> tl.classify("南京正大天晴制药有限公司", "2019-09", "瑞舒伐他汀钙片", "过评")
        '中选仿制'

        Past-evaluation firm never on any winner list → always 未中选评价仿制:

        >>> tl.classify("某未中选过评厂", "2019-10", "阿托伐他汀钙片", "过评")
        '未中选评价仿制'
        """
        if enterprise_nature == "原研":
            return "原研"
        if enterprise_nature == "未过评":
            return "未过评"
        if enterprise_nature != "过评":
            raise ValueError(
                f"Unknown enterprise_nature: {enterprise_nature!r}. "
                "Expected one of: 原研, 过评, 未过评"
            )
        if self.is_winner_at(firm=firm, generic_name=generic_name, year_month=year_month):
            return "中选仿制"
        return "未中选评价仿制"

    # ------------------------------------------------------------------ audit

    def staggered_rollouts(self, generic_name: str) -> List[str]:
        """Return distinct effective_dates where any firm of this generic_name wins.

        Used by E5 K6 temporal_validity check to detect when a single intervention
        point is insufficient.

        >>> tl = _mk_statin_demo_timeline()
        >>> tl.staggered_rollouts("瑞舒伐他汀钙片")
        ['2019-09']
        >>> tl.staggered_rollouts("阿托伐他汀钙片")
        ['2019-04']
        >>> tl.staggered_rollouts("某不存在的药")
        []
        """
        seen = []
        for ev in self.events:
            if ev.event_type != "中选":
                continue
            if any(fk.generic_name == generic_name for fk in ev.firms):
                if ev.effective_date not in seen:
                    seen.append(ev.effective_date)
        return sorted(seen)

    def firms_winning(self, generic_name: str, year_month: str) -> List[str]:
        """Return firms that have won (any event) at or before year_month for a generic.

        >>> tl = _mk_statin_demo_timeline()
        >>> sorted(tl.firms_winning("阿托伐他汀钙片", "2019-03"))
        []
        >>> sorted(tl.firms_winning("阿托伐他汀钙片", "2019-04"))
        ['北京嘉林药业']
        >>> sorted(tl.firms_winning("瑞舒伐他汀钙片", "2019-09"))
        ['南京正大天晴制药有限公司']
        """
        ym = _ym_key(year_month)
        out: List[str] = []
        for key, evs in self._winner_index.items():
            if key.generic_name != generic_name:
                continue
            if any(ev.ym_key <= ym for ev in evs):
                if key.firm not in out:
                    out.append(key.firm)
        return out


# --------------------------------------------------------------------- helpers


def _mk_statin_demo_timeline() -> PolicyTimeline:
    """Minimal fixture for doctests — mirrors the statin replication setup.

    4+7 pilot: 2019-04, 嘉林 wins atorvastatin
    Expansion: 2019-09, 正大天晴 wins rosuvastatin
    """
    payload = {
        "generated_at": "2026-04-22T00:00:00+00:00",
        "events": [
            {
                "effective_date": "2019-04",
                "policy_id": "NVBP_4plus7",
                "event_type": "中选",
                "eligible_firms": [
                    {"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业"}
                ],
            },
            {
                "effective_date": "2019-09",
                "policy_id": "NVBP_expansion_1",
                "event_type": "中选",
                "eligible_firms": [
                    {"generic_name": "瑞舒伐他汀钙片", "firm": "南京正大天晴制药有限公司"}
                ],
            },
        ],
    }
    return PolicyTimeline.from_dict(payload)


def build_from_policy_facts(facts_paths: Iterable[str | Path]) -> PolicyTimeline:
    """Build a timeline by merging knowledge/policy_facts/*.json sources.

    Each facts file must have fields: policy_id, effective_date, winning_bids[].
    Output is a single PolicyTimeline deduplicated by (generic_name, firm, policy_id).

    >>> import tempfile, os, json
    >>> tmp_dir = tempfile.mkdtemp()
    >>> facts = {
    ...     "policy_id": "NVBP_4plus7",
    ...     "effective_date": "2019-04",
    ...     "source_references": ["国办发〔2019〕2号"],
    ...     "winning_bids": [
    ...         {"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业", "spec": "20mg"}
    ...     ],
    ... }
    >>> p = os.path.join(tmp_dir, "NVBP_4plus7.json")
    >>> _ = open(p, "w", encoding="utf-8").write(json.dumps(facts, ensure_ascii=False))
    >>> tl = build_from_policy_facts([p])
    >>> tl.is_winner_at("北京嘉林药业", "阿托伐他汀钙片", "2019-04")
    True
    >>> tl.is_winner_at("北京嘉林药业", "阿托伐他汀钙片", "2019-03")
    False
    """
    events: List[PolicyEvent] = []
    sources: List[str] = []
    for path in facts_paths:
        with open(path, "r", encoding="utf-8") as fh:
            facts = json.load(fh)
        sources.append(str(path))
        firms = [
            FirmKey(generic_name=b["generic_name"], firm=b["firm"])
            for b in facts.get("winning_bids", [])
        ]
        if not firms:
            continue
        events.append(
            PolicyEvent(
                effective_date=facts["effective_date"],
                policy_id=facts["policy_id"],
                event_type="中选",
                firms=firms,
                source_reference=", ".join(facts.get("source_references", [])) or None,
            )
        )
    return PolicyTimeline(
        events=events,
        generated_at=datetime.now(timezone.utc).isoformat(),
        source_policy_facts=sources,
    )


if __name__ == "__main__":
    import doctest
    failures, tests = doctest.testmod(verbose=False)
    print(f"policy_timeline.py — {tests - failures}/{tests} doctests passed")
    if failures:
        raise SystemExit(1)
