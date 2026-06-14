"""Choropleth geo maps: China provinces + world countries.

Migrated from ``skills_original/geo_map_skill.py``. Renders PNG/HTML
choropleths directly from bundled GeoJSON using matplotlib polygon
patches. No Plotly or external CDN topojson fetch is required, so the
maps work fully offline (kaleido 1.x + Plotly's built-in geo renderer
was attempting to fetch ``cdn.plot.ly/un/world_110m.json`` which fails
in sandboxed environments).

Public API:
    generate_china_map(province_data, *, metric_label, output_path)
    generate_world_map(country_data, *, metric_label, output_path)

Both take a ``{region_key: value}`` mapping, normalise the keys to
match the GeoJSON feature identifier, and write a PNG.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import numpy as np

from bot003.viz._theme import apply_mpl_theme

_GEODATA_DIR = Path(__file__).parent / "_geodata"
_CHINA_GEOJSON_PATH = _GEODATA_DIR / "china_provinces.geojson"
_WORLD_GEOJSON_PATH = _GEODATA_DIR / "world_countries.geojson"


# ── China province name normalisation ────────────────────────────────

_CN_TO_EN: dict[str, str] = {
    "北京": "Beijing",
    "北京市": "Beijing",
    "天津": "Tianjin",
    "天津市": "Tianjin",
    "上海": "Shanghai",
    "上海市": "Shanghai",
    "重庆": "Chongqing",
    "重庆市": "Chongqing",
    "河北": "Hebei",
    "河北省": "Hebei",
    "山西": "Shanxi",
    "山西省": "Shanxi",
    "辽宁": "Liaoning",
    "辽宁省": "Liaoning",
    "吉林": "Jilin",
    "吉林省": "Jilin",
    "黑龙江": "Heilongjiang",
    "黑龙江省": "Heilongjiang",
    "江苏": "Jiangsu",
    "江苏省": "Jiangsu",
    "浙江": "Zhejiang",
    "浙江省": "Zhejiang",
    "安徽": "Anhui",
    "安徽省": "Anhui",
    "福建": "Fujian",
    "福建省": "Fujian",
    "江西": "Jiangxi",
    "江西省": "Jiangxi",
    "山东": "Shandong",
    "山东省": "Shandong",
    "河南": "Henan",
    "河南省": "Henan",
    "湖北": "Hubei",
    "湖北省": "Hubei",
    "湖南": "Hunan",
    "湖南省": "Hunan",
    "广东": "Guangdong",
    "广东省": "Guangdong",
    "海南": "Hainan",
    "海南省": "Hainan",
    "四川": "Sichuan",
    "四川省": "Sichuan",
    "贵州": "Guizhou",
    "贵州省": "Guizhou",
    "云南": "Yunnan",
    "云南省": "Yunnan",
    "陕西": "Shaanxi",
    "陕西省": "Shaanxi",
    "甘肃": "Gansu",
    "甘肃省": "Gansu",
    # GeoJSON spells Qinghai as "Qianghai" (sic) — preserve archive behaviour.
    "青海": "Qianghai",
    "青海省": "Qianghai",
    "台湾": "Taiwan",
    "台湾省": "Taiwan",
    "内蒙古": "Inner Mongolia",
    "内蒙古自治区": "Inner Mongolia",
    "广西": "Guangxi",
    "广西壮族自治区": "Guangxi",
    "西藏": "Tibet",
    "西藏自治区": "Tibet",
    "宁夏": "Ningxia",
    "宁夏回族自治区": "Ningxia",
    "新疆": "Xinjiang",
    "新疆维吾尔自治区": "Xinjiang",
    "香港": "Hongkong",
    "香港特别行政区": "Hongkong",
    "澳门": "Macau",
    "澳门特别行政区": "Macau",
}
_EN_LOWER: dict[str, str] = {v.lower(): v for v in set(_CN_TO_EN.values())}


def _normalize_province(name: str) -> str:
    name = str(name).strip()
    if name in _CN_TO_EN:
        return _CN_TO_EN[name]
    low = name.lower()
    if low in _EN_LOWER:
        return _EN_LOWER[low]
    return name


# ── ISO-2 → ISO-3 mapping (for world-map input flexibility) ──────────

_ISO2_TO_ISO3: dict[str, str] = {
    "AF": "AFG",
    "AL": "ALB",
    "DZ": "DZA",
    "AR": "ARG",
    "AU": "AUS",
    "AT": "AUT",
    "BD": "BGD",
    "BE": "BEL",
    "BR": "BRA",
    "CA": "CAN",
    "CH": "CHE",
    "CL": "CHL",
    "CN": "CHN",
    "CO": "COL",
    "CZ": "CZE",
    "DE": "DEU",
    "DK": "DNK",
    "EG": "EGY",
    "ES": "ESP",
    "ET": "ETH",
    "FI": "FIN",
    "FR": "FRA",
    "GB": "GBR",
    "GR": "GRC",
    "HK": "HKG",
    "ID": "IDN",
    "IE": "IRL",
    "IL": "ISR",
    "IN": "IND",
    "IQ": "IRQ",
    "IR": "IRN",
    "IS": "ISL",
    "IT": "ITA",
    "JP": "JPN",
    "KE": "KEN",
    "KR": "KOR",
    "KW": "KWT",
    "MX": "MEX",
    "MY": "MYS",
    "NG": "NGA",
    "NL": "NLD",
    "NO": "NOR",
    "NZ": "NZL",
    "PE": "PER",
    "PH": "PHL",
    "PK": "PAK",
    "PL": "POL",
    "PT": "PRT",
    "RO": "ROU",
    "RU": "RUS",
    "SA": "SAU",
    "SE": "SWE",
    "SG": "SGP",
    "TH": "THA",
    "TR": "TUR",
    "TW": "TWN",
    "UA": "UKR",
    "US": "USA",
    "VE": "VEN",
    "VN": "VNM",
    "ZA": "ZAF",
}


def _to_iso3(code_or_name: str) -> str:
    s = str(code_or_name).strip().upper()
    if len(s) == 2 and s in _ISO2_TO_ISO3:
        return _ISO2_TO_ISO3[s]
    return s


# ── Low-level GeoJSON → matplotlib polygon rendering ─────────────────


def _iter_polygons(geometry: dict) -> Iterable[list[Sequence[float]]]:
    """Yield each polygon (list of (x, y) rings) from a GeoJSON geometry."""
    gtype = geometry.get("type")
    coords = geometry.get("coordinates", [])
    if gtype == "Polygon":
        yield coords
    elif gtype == "MultiPolygon":
        yield from coords
    # Other geometry types (Point, LineString, ...) are not supported
    # for choropleth fills — ignore silently.


def _render_choropleth(
    geojson: dict,
    feature_id_fn,
    values: Mapping[str, float],
    output_path: str,
    *,
    title: str,
    bounds: tuple[float, float, float, float] | None = None,
) -> None:
    """Render a choropleth PNG/HTML from a GeoJSON + value dict.

    ``feature_id_fn(feature)`` returns the lookup key for one feature.
    ``values`` maps keys → numeric value; features whose key is missing
    are drawn in grey. ``bounds`` is ``(xmin, ymin, xmax, ymax)`` in
    lon/lat — if None, derived from the data.
    """
    import matplotlib.pyplot as plt
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import Polygon as MplPolygon

    apply_mpl_theme()
    fig, ax = plt.subplots(figsize=(12, 7))

    # Split features by whether they have a value assigned.
    colored_patches: list[MplPolygon] = []
    colored_vals: list[float] = []
    grey_patches: list[MplPolygon] = []

    xmin = ymin = float("inf")
    xmax = ymax = float("-inf")

    for feat in geojson.get("features", []):
        key = feature_id_fn(feat)
        geom = feat.get("geometry") or {}
        for poly in _iter_polygons(geom):
            if not poly:
                continue
            outer = poly[0]  # use outer ring; ignore holes for simplicity
            if not outer:
                continue
            arr = np.asarray(outer, dtype=float)
            # GeoJSON coords are [lon, lat].
            xmin = min(xmin, float(arr[:, 0].min()))
            ymin = min(ymin, float(arr[:, 1].min()))
            xmax = max(xmax, float(arr[:, 0].max()))
            ymax = max(ymax, float(arr[:, 1].max()))
            patch = MplPolygon(arr, closed=True)
            if key in values:
                colored_patches.append(patch)
                colored_vals.append(float(values[key]))
            else:
                grey_patches.append(patch)

    if grey_patches:
        pc_grey = PatchCollection(
            grey_patches, facecolor="#e5e7eb", edgecolor="#9ca3af", linewidth=0.3
        )
        ax.add_collection(pc_grey)
    if colored_patches:
        pc = PatchCollection(colored_patches, cmap="YlOrRd", edgecolor="#4b5563", linewidth=0.3)
        pc.set_array(np.asarray(colored_vals))
        ax.add_collection(pc)
        fig.colorbar(pc, ax=ax, fraction=0.03, pad=0.02)

    # Use bounds from data unless caller provided a fixed window.
    if bounds is not None:
        xmin, ymin, xmax, ymax = bounds
    pad_x = (xmax - xmin) * 0.02
    pad_y = (ymax - ymin) * 0.02
    ax.set_xlim(xmin - pad_x, xmax + pad_x)
    ax.set_ylim(ymin - pad_y, ymax + pad_y)
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title(title)

    if output_path.lower().endswith(".html"):
        # Rare fallback: embed PNG bytes as a data URI.
        import base64
        import io

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", dpi=120)
        plt.close(fig)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(f'<html><body><img src="data:image/png;base64,{b64}"/></body></html>')
    else:
        fig.savefig(output_path, bbox_inches="tight", dpi=120)
        plt.close(fig)


# ── Public API ───────────────────────────────────────────────────────


def generate_china_map(
    province_data: Mapping[str, float],
    output_path: str,
    metric_label: str = "Value",
) -> dict:
    """Choropleth of mainland China provinces (+ HK/Macau/Taiwan).

    ``province_data`` keys may be Chinese (``"北京"``, ``"广东省"``) or
    English (``"Beijing"``, ``"Guangdong"``). Keys are normalised to
    match the GeoJSON ``properties.name`` field.
    """
    if not _CHINA_GEOJSON_PATH.exists():
        raise FileNotFoundError(f"China provinces GeoJSON missing: {_CHINA_GEOJSON_PATH}")
    with _CHINA_GEOJSON_PATH.open("r", encoding="utf-8") as f:
        geojson = json.load(f)

    normalised = {_normalize_province(k): float(v) for k, v in province_data.items()}
    _render_choropleth(
        geojson,
        lambda feat: feat.get("properties", {}).get("name", ""),
        normalised,
        output_path,
        title=f"China — {metric_label}",
    )
    return {"path": output_path}


def generate_world_map(
    country_data: Mapping[str, float],
    output_path: str,
    metric_label: str = "Value",
) -> dict:
    """World country choropleth.

    ``country_data`` keys may be ISO-2 (``"US"``), ISO-3 (``"USA"``),
    or country names. Keys are normalised to ISO-3 to match the bundled
    GeoJSON ``id`` field.
    """
    if not _WORLD_GEOJSON_PATH.exists():
        raise FileNotFoundError(f"World countries GeoJSON missing: {_WORLD_GEOJSON_PATH}")
    with _WORLD_GEOJSON_PATH.open("r", encoding="utf-8") as f:
        geojson = json.load(f)

    normalised = {_to_iso3(k): float(v) for k, v in country_data.items()}
    # GeoJSON from world.geo.json uses ISO-3 as the feature id.
    _render_choropleth(
        geojson,
        lambda feat: str(feat.get("id", "")).upper(),
        normalised,
        output_path,
        title=f"World — {metric_label}",
        bounds=(-180.0, -60.0, 180.0, 85.0),
    )
    return {"path": output_path}
