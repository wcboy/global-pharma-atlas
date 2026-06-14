"""
FX Rate Converter — backed by PBoC daily exchange rate CSV (003_PR.csv).

All rates in the CSV are RMB-based, formatted as "100 FOREIGN = X RMB" or
"100 RMB = Y FOREIGN" depending on the column.

We normalise everything to: 1 LOCAL_CURRENCY = ? USD.
"""

import csv
import os

from bot003.config import SETTINGS

# Column header → (direction, iso_currency)
# Direction: 'to_rmb' means column value = how much RMB per 100 units of that currency
# Direction: 'from_rmb' means column value = how many units per 100 RMB
_COL_MAP = {
    "100USDRMB": ("to_rmb", "USD"),
    "100EURRMB": ("to_rmb", "EUR"),
    "100JPYRMB": ("to_rmb", "JPY"),
    "100HKDRMB": ("to_rmb", "HKD"),
    "100GBPRMB": ("to_rmb", "GBP"),
    "100AUDRMB": ("to_rmb", "AUD"),
    "100NZDRMB": ("to_rmb", "NZD"),
    "100SGDRMB": ("to_rmb", "SGD"),
    "100CHFRMB": ("to_rmb", "CHF"),
    "100CADRMB": ("to_rmb", "CAD"),
    "100RMBKRW": ("from_rmb", "KRW"),
    "100RMBTHB": ("from_rmb", "THB"),
}

# Country code → currency ISO
COUNTRY_CURRENCY = {
    "AU": "AUD",
    "CN": "CNY",
    "DE": "EUR",
    "FR": "EUR",
    "IT": "EUR",
    "JP": "JPY",
    "KR": "KRW",
    "TW": "TWD",
    "UK": "GBP",
    "US": "USD",
}

# Default CSV path comes from SETTINGS.fx_csv (config.py owns the env read).
# This keeps the "only config.py touches os.environ" invariant intact (T2.6).
# `os.path.normpath` is kept on the caller-provided override to preserve the
# pre-T2.6 normalisation behaviour for ad-hoc tests / scripts that pass a
# raw string.


class FXConverter:
    """Exchange rate converter using PBoC daily rates."""

    def __init__(self, csv_path: str | None = None):
        self.csv_path = os.path.normpath(csv_path) if csv_path else str(SETTINGS.fx_csv)
        # {date_str: {currency_iso: rate_to_rmb_per_1_unit}}
        self._rates: dict[str, dict[str, float]] = {}
        self._sorted_dates: list[str] = []
        self._latest_rates: dict[str, float] = {}
        self._load()

    def _load(self):
        """Parse CSV into normalised rates: 1 unit of currency X = ? RMB."""
        try:
            with open(self.csv_path, encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                headers = reader.fieldnames
                if not headers or "DATE" not in [h.strip() for h in headers]:
                    next(reader, None)
                    f.seek(0)
                    lines = f.readlines()
                    header_idx = 0
                    for i, line in enumerate(lines):
                        if "DATE" in line:
                            header_idx = i
                            break
                    data_lines = lines[header_idx:]
                    import io

                    reader = csv.DictReader(io.StringIO("".join(data_lines)))

                for row in reader:
                    date_str = row.get("DATE", "").strip()
                    if not date_str or len(date_str) < 8:
                        continue
                    day_rates = {}
                    for col, (direction, iso) in _COL_MAP.items():
                        val_str = row.get(col, "").strip()
                        if not val_str:
                            continue
                        try:
                            val = float(val_str)
                        except ValueError:
                            continue
                        if direction == "to_rmb":
                            day_rates[iso] = val / 100.0
                        else:
                            if val > 0:
                                day_rates[iso] = 100.0 / val

                    day_rates["CNY"] = 1.0
                    if day_rates:
                        self._rates[date_str] = day_rates
        except Exception as e:
            print(f"Warning: Could not load FX CSV {self.csv_path}: {e}")

        # Synthesize TWD rates (PBoC doesn't publish TWD)
        _USD_TWD_ANNUAL = {
            "2005": 32.17,
            "2006": 32.53,
            "2007": 32.84,
            "2008": 31.52,
            "2009": 33.05,
            "2010": 31.64,
            "2011": 29.47,
            "2012": 29.61,
            "2013": 29.77,
            "2014": 30.37,
            "2015": 31.90,
            "2016": 32.32,
            "2017": 30.44,
            "2018": 30.16,
            "2019": 30.93,
            "2020": 29.58,
            "2021": 27.93,
            "2022": 29.81,
            "2023": 31.16,
            "2024": 32.04,
            "2025": 32.50,
            "2026": 32.50,
        }
        for date_str, day_rates in self._rates.items():
            if "TWD" in day_rates:
                continue
            usd_rmb = day_rates.get("USD")
            if usd_rmb is None:
                continue
            year = date_str[:4]
            usd_twd = _USD_TWD_ANNUAL.get(year, 32.0)
            day_rates["TWD"] = usd_rmb / usd_twd

        self._sorted_dates = sorted(self._rates.keys())
        if self._sorted_dates:
            self._latest_rates = self._rates[self._sorted_dates[-1]]

    def _find_closest_date(self, date_str: str) -> str | None:
        """Find the closest available date (binary search + backtrack)."""
        if date_str in self._rates:
            return date_str
        if not self._sorted_dates:
            return None
        import bisect

        idx = bisect.bisect_left(self._sorted_dates, date_str)
        if idx == 0:
            return self._sorted_dates[0]
        if idx >= len(self._sorted_dates):
            return self._sorted_dates[-1]
        before = self._sorted_dates[idx - 1]
        return before

    def to_rmb(
        self, amount: float, currency: str, date_str: str | None = None, mode: str = "historical"
    ) -> float | None:
        """Convert amount in given currency to RMB."""
        if currency == "CNY":
            return amount
        if mode == "latest" or date_str is None:
            rates = self._latest_rates
        else:
            closest = self._find_closest_date(date_str)
            rates = self._rates.get(closest, self._latest_rates) if closest else self._latest_rates
        rate = rates.get(currency)
        if rate is None:
            return None
        return amount * rate

    def to_usd(
        self, amount: float, currency: str, date_str: str | None = None, mode: str = "historical"
    ) -> float | None:
        """Convert amount in given currency to USD via RMB."""
        if currency == "USD":
            return amount
        if mode == "latest" or date_str is None:
            rates = self._latest_rates
        else:
            closest = self._find_closest_date(date_str)
            rates = self._rates.get(closest, self._latest_rates) if closest else self._latest_rates
        src_rate = rates.get(currency)
        usd_rate = rates.get("USD")
        if src_rate is None or usd_rate is None or usd_rate == 0:
            return None
        rmb_amount = amount * src_rate
        return rmb_amount / usd_rate

    def convert(
        self,
        amount: float,
        from_currency: str,
        to_currency: str,
        date_str: str | None = None,
        mode: str = "latest",
    ) -> float | None:
        """Convert ``amount`` from ``from_currency`` to ``to_currency``.

        Thin wrapper around :meth:`to_rmb` / :meth:`to_usd` that supports
        arbitrary currency pairs by round-tripping through RMB.

        Returns ``None`` if either currency is unknown (i.e. not present in the
        loaded rate table).
        """
        if from_currency == to_currency:
            return amount

        # Resolve which per-day rate table to use.
        if mode == "latest" or date_str is None:
            rates = self._latest_rates
        else:
            closest = self._find_closest_date(date_str)
            rates = self._rates.get(closest, self._latest_rates) if closest else self._latest_rates

        def _per_rmb(cur: str) -> float | None:
            if cur == "CNY":
                return 1.0
            return rates.get(cur)

        src = _per_rmb(from_currency)
        dst = _per_rmb(to_currency)
        if src is None or dst is None or dst == 0:
            return None
        # amount * src gives RMB; divide by dst to get units of target currency.
        return amount * src / dst

    def get_all_rates_for_api(self) -> dict:
        """Return all rates for frontend caching. Keyed monthly for efficiency."""
        monthly: dict[str, dict[str, float]] = {}
        for date_str, rates in self._rates.items():
            ym = date_str[:7]
            if ym not in monthly:
                monthly[ym] = {}
            monthly[ym] = {k: round(v, 6) for k, v in rates.items()}
        return {
            "monthly_rates": monthly,
            "latest": {k: round(v, 6) for k, v in self._latest_rates.items()},
            "country_currency": COUNTRY_CURRENCY,
        }
