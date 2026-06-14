"""Country-level price-kind taxonomy shared by Cross-Country routes."""

from __future__ import annotations

PRICE_KINDS_ALL = ("支付基准", "出厂价", "零售价", "挂网价")

COUNTRY_PRICE_KINDS: dict[str, tuple[str, ...]] = {
    "TW": ("支付基准",),
    "JP": ("支付基准",),
    "UK": ("支付基准",),
    "DE": ("支付基准", "零售价"),
    "CA_BC": ("支付基准",),
    "US": ("支付基准",),
    "US_NADAC": ("支付基准",),
    "FR": ("支付基准",),
    "IT": ("支付基准", "出厂价", "零售价"),
    "AU": ("出厂价", "支付基准"),
    "CN": ("挂网价",),
    "KR": ("支付基准",),
    "TR": ("零售价", "支付基准"),
}


def countries_for_price_kinds(selected_kinds: list[str]) -> list[str] | None:
    """Return countries with at least one selected price kind.

    ``None`` means no country filter is needed, either because nothing was
    selected or because all canonical kinds were selected.
    """
    selected = {kind for kind in selected_kinds if kind in PRICE_KINDS_ALL}
    if not selected or selected == set(PRICE_KINDS_ALL):
        return None
    return sorted(
        country for country, kinds in COUNTRY_PRICE_KINDS.items() if selected.intersection(kinds)
    )
