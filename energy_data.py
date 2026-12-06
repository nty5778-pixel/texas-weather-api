"""Gas / ERCOT power rows from the Price Tracker Google Sheet (public CSV export).

Ported from nty5778-pixel/energy-price-charts app.py so the v2 email charts can
run on this service (which auto-deploys on push).
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass

SHEET_ID = os.getenv("ENERGY_SHEET_ID", "1g-yuKuUhSd3nU7eDiLWFgxOcbuFkBWmWH0wZvGg6B9I")
GAS_GID = os.getenv("ENERGY_GAS_GID", "969659245")
POWER_GID = os.getenv("ENERGY_POWER_GID", "2119869267")


@dataclass
class GasRow:
    price_date: dt.date
    nymex_strip_date: dt.date | None
    nymex_price: float | None
    katy_price: float | None
    hsc_monthly_price: float | None


@dataclass
class PowerHourlyRow:
    date: dt.date
    hour: int | None
    dam: float | None
    rtm: float | None
    demand: float | None
    net_load: float | None


def csv_url(gid: str) -> str:
    query = urllib.parse.urlencode({"format": "csv", "gid": gid})
    return f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?{query}"


def fetch_csv_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "LAI-Energy-Chart/2.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read().decode("utf-8-sig")


def pick(row: dict, *names: str) -> str:
    for name in names:
        value = row.get(name)
        if value not in (None, ""):
            return value
    return ""


def parse_date(value: str | None) -> dt.date | None:
    text = str(value or "").strip()
    try:
        return dt.date.fromisoformat(text[:10]) if text else None
    except ValueError:
        return None


def parse_float(value: str | None) -> float | None:
    text = str(value or "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


def parse_int(value: str | None) -> int | None:
    number = parse_float(value)
    return int(number) if number is not None else None


def fetch_gas_rows() -> list[GasRow]:
    rows = []
    for src in csv.DictReader(io.StringIO(fetch_csv_text(csv_url(GAS_GID)))):
        day = parse_date(pick(src, "PriceDate", "Price Date", "Date", "date"))
        if day is None:
            continue
        rows.append(GasRow(
            price_date=day,
            nymex_strip_date=parse_date(pick(src, "NYMEX_StripDate_Final", "NYMEX_StripDate")),
            nymex_price=parse_float(pick(src, "NYMEX_Price_Final", "NYMEX_Price")),
            katy_price=parse_float(pick(src, "RegionalPrice_Katy_Final", "RegionalPrice_Katy")),
            hsc_monthly_price=parse_float(pick(src, "RegionalPrice_HoustonShipChl_Monthly_Final",
                                               "RegionalPrice_HoustonShipChl_Monthly")),
        ))
    return sorted(rows, key=lambda r: r.price_date)


def fetch_power_rows() -> list[PowerHourlyRow]:
    rows = []
    for src in csv.DictReader(io.StringIO(fetch_csv_text(csv_url(POWER_GID)))):
        day = parse_date(pick(src, "Date", "PriceDate", "date")) or parse_date(pick(src, "DateTime", "Datetime"))
        if day is None:
            continue
        rows.append(PowerHourlyRow(
            date=day,
            hour=parse_int(pick(src, "Hour", "HE", "hour")),
            dam=parse_float(pick(src, "DAM", "DA", "DA_Price")),
            rtm=parse_float(pick(src, "RTM", "RT", "RT_Price")),
            demand=parse_float(pick(src, "Demand")),
            net_load=parse_float(pick(src, "Netload", "NetLoad", "Net Load")),
        ))
    return sorted(rows, key=lambda r: (r.date, r.hour if r.hour is not None else 99))


# ---- US market holidays / contract last trading day
def nth_weekday(year: int, month: int, weekday: int, nth: int) -> dt.date:
    day = dt.date(year, month, 1)
    return day + dt.timedelta(days=(weekday - day.weekday()) % 7 + 7 * (nth - 1))


def last_weekday(year: int, month: int, weekday: int) -> dt.date:
    end = (dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)) - dt.timedelta(days=1)
    return end - dt.timedelta(days=(end.weekday() - weekday) % 7)


def observed(year: int, month: int, day: int) -> dt.date:
    holiday = dt.date(year, month, day)
    if holiday.weekday() == 5:
        return holiday - dt.timedelta(days=1)
    if holiday.weekday() == 6:
        return holiday + dt.timedelta(days=1)
    return holiday


def us_market_holidays(year: int) -> set[dt.date]:
    return {
        observed(year, 1, 1), nth_weekday(year, 1, 0, 3), nth_weekday(year, 2, 0, 3),
        last_weekday(year, 5, 0), observed(year, 6, 19), observed(year, 7, 4),
        nth_weekday(year, 9, 0, 1), nth_weekday(year, 10, 0, 2), observed(year, 11, 11),
        nth_weekday(year, 11, 3, 4), observed(year, 12, 25),
    }


def previous_month_lds_row(rows: list[GasRow], month: str) -> GasRow | None:
    """NYMEX settle on the 3rd-last business day of the month before `month` (YYYY-MM) = final settle."""
    year, mon = map(int, month.split("-"))
    start = dt.date(year, mon, 1)
    prev_start = dt.date(year - 1, 12, 1) if mon == 1 else dt.date(year, mon - 1, 1)
    holidays = us_market_holidays(prev_start.year) | us_market_holidays(start.year)
    prev = [r for r in rows if prev_start <= r.price_date < start and r.nymex_price is not None
            and r.price_date.weekday() < 5 and r.price_date not in holidays]
    return prev[-3] if len(prev) >= 3 else None
