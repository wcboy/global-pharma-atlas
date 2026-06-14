"""
PPP Adjustment Module — backed by World Bank PPP conversion factors (003_PPP.csv).

The CSV is wide-format: rows = countries, columns = years (1960-2024).
Value = "PPP conversion factor, GDP (LCU per international $)"
i.e., how many units of local currency buy the same basket as 1 international dollar.

Usage:
  adjusted = ppp.adjust(amount_local, country_code, year)
  → returns amount in international dollars (PPP-adjusted)
"""

import csv
import os

from bot003.config import SETTINGS

# Map our country codes to World Bank ISO3 codes
COUNTRY_ISO3 = {
    "AU": "AUS",
    "CN": "CHN",
    "DE": "DEU",
    "FR": "FRA",
    "IT": "ITA",
    "JP": "JPN",
    "KR": "KOR",
    "TW": "TWN",
    "UK": "GBR",
    "US": "USA",
    "US_NADAC": "USA",
}

# Default CSV path comes from SETTINGS.ppp_csv (config.py owns the env read).
# See T2.6 in the standardisation roadmap; previously this module read
# BOT003_PPP_CSV directly, violating the "config.py is the only os.environ
# consumer in src/bot003/" invariant.


class PPPAdjuster:
    """PPP adjustment using World Bank factors."""

    def __init__(self, csv_path: str | None = None):
        self.csv_path = os.path.normpath(csv_path) if csv_path else str(SETTINGS.ppp_csv)
        # {iso3_code: {year_str: ppp_factor}}
        self._factors: dict[str, dict[str, float]] = {}
        self._load()

    def _load(self):
        try:
            with open(self.csv_path, encoding="utf-8-sig") as f:
                lines = f.readlines()

            header_idx = None
            for i, line in enumerate(lines):
                if "Country Code" in line:
                    header_idx = i
                    break
            if header_idx is None:
                raise ValueError("Cannot find header row in PPP CSV")

            import io

            reader = csv.DictReader(io.StringIO("".join(lines[header_idx:])))
            year_cols = [
                h for h in (reader.fieldnames or []) if h.strip().isdigit() and len(h.strip()) == 4
            ]

            for row in reader:
                iso3 = row.get("Country Code", "").strip()
                if not iso3:
                    continue
                year_data = {}
                for y in year_cols:
                    val = row.get(y, "").strip()
                    if val:
                        try:
                            year_data[y] = float(val)
                        except ValueError:
                            pass
                if year_data:
                    self._factors[iso3] = year_data
        except Exception as e:
            print(f"Warning: Could not load PPP CSV {self.csv_path}: {e}")

        # Inject Taiwan PPP factors (not in World Bank for political reasons)
        if "TWN" not in self._factors:
            self._factors["TWN"] = {
                "2000": 20.78,
                "2001": 20.39,
                "2002": 20.13,
                "2003": 19.87,
                "2004": 19.41,
                "2005": 18.91,
                "2006": 18.31,
                "2007": 17.71,
                "2008": 17.11,
                "2009": 16.50,
                "2010": 15.89,
                "2011": 15.92,
                "2012": 15.96,
                "2013": 15.99,
                "2014": 16.02,
                "2015": 16.05,
                "2016": 15.77,
                "2017": 15.49,
                "2018": 15.21,
                "2019": 14.93,
                "2020": 14.65,
                "2021": 14.28,
                "2022": 13.91,
                "2023": 13.54,
                "2024": 13.50,
            }

    def get_factor(self, country: str, year: str | int) -> float | None:
        """Get PPP factor for a country and year."""
        iso3 = COUNTRY_ISO3.get(country, country)
        year_str = str(year).strip()
        data = self._factors.get(iso3)
        if not data:
            return None
        if year_str in data:
            return data[year_str]
        available = sorted(data.keys())
        if not available:
            return None
        if year_str < available[0]:
            return data[available[0]]
        if year_str > available[-1]:
            return data[available[-1]]
        import bisect

        idx = bisect.bisect_left(available, year_str)
        return data[available[max(0, idx - 1)]]

    def adjust(self, amount_local: float, country: str, year: str | int) -> float | None:
        """Convert local currency amount to PPP-adjusted international dollars."""
        factor = self.get_factor(country, year)
        if factor is None or factor == 0:
            return None
        return amount_local / factor

    def get_all_factors_for_api(self) -> dict:
        """Return factors relevant to our 10 countries for frontend caching."""
        result = {}
        for our_code, iso3 in COUNTRY_ISO3.items():
            data = self._factors.get(iso3, {})
            if data:
                result[our_code] = {k: round(v, 6) for k, v in data.items()}
        return result
