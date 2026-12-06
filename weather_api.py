from datetime import datetime
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response


app = FastAPI()


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def round1(value: Any) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(number, 1)


def round2(value: Any) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(number, 2)


def cdd_from_mean(value: Any) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(max(number - 65, 0), 1)


def hdd_from_mean(value: Any) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(max(65 - number, 0), 1)


def normalize_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]

    if not isinstance(payload, dict):
        return []

    for key in ("rows", "data", "items"):
        rows = payload.get(key)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]

    return []


def row_region(row: dict[str, Any]) -> str:
    return str(row.get("region") or row.get("city") or "").strip()


def row_date(row: dict[str, Any]) -> str:
    return str(row.get("date") or "").strip()


def get_cdd(row: dict[str, Any]) -> float | None:
    direct = to_float(row.get("cdd"))
    if direct is not None:
        return round(direct, 1)
    return cdd_from_mean(row.get("temp_mean_f"))


def get_normal_cdd(row: dict[str, Any]) -> float | None:
    direct = to_float(row.get("normal_cdd"))
    if direct is not None:
        return round(direct, 1)
    return cdd_from_mean(row.get("normal_temp_mean_f"))


def get_hdd(row: dict[str, Any]) -> float | None:
    direct = to_float(row.get("hdd"))
    if direct is not None:
        return round(direct, 1)
    return hdd_from_mean(row.get("temp_mean_f"))


def get_normal_hdd(row: dict[str, Any]) -> float | None:
    direct = to_float(row.get("normal_hdd"))
    if direct is not None:
        return round(direct, 1)
    return hdd_from_mean(row.get("normal_temp_mean_f"))


METRICS = {
    "cdd": {"label": "CDD", "get": get_cdd, "get_normal": get_normal_cdd, "bands": True},
    "hdd": {"label": "HDD", "get": get_hdd, "get_normal": get_normal_hdd, "bands": False},
}


def get_precipitation(row: dict[str, Any]) -> float | None:
    for key in ("precipitation_in", "precip_in", "precipitation"):
        direct = to_float(row.get(key))
        if direct is not None:
            return round(direct, 2)
    return None


def get_normal_precipitation(row: dict[str, Any]) -> float | None:
    for key in ("normal_precipitation_in", "normal_precip_in", "normal_precipitation"):
        direct = to_float(row.get(key))
        if direct is not None:
            return round(direct, 2)
    return None


def selected_average_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    average_names = {
        "texas 4-city average",
        "texas avg",
        "texas average",
    }

    selected = [
        row
        for row in rows
        if row_region(row).lower() in average_names and row_date(row)
    ]

    if selected:
        return sorted(selected, key=row_date)

    fallback = [
        row
        for row in rows
        if "texas" in row_region(row).lower()
        and ("avg" in row_region(row).lower() or "average" in row_region(row).lower())
        and row_date(row)
    ]
    return sorted(fallback, key=row_date)


def build_chart_png(rows: list[dict[str, Any]], metric: str = "cdd") -> bytes:
    spec = METRICS[metric]
    name = spec["label"]
    selected = selected_average_rows(rows)
    if not selected:
        raise ValueError("No Texas average rows found. Expected region 'Texas 4-city average'.")

    labels = [row_date(row)[5:] if len(row_date(row)) >= 10 else row_date(row) for row in selected]
    cdd_values = [spec["get"](row) for row in selected]
    normal_cdd = [spec["get_normal"](row) for row in selected]
    actual_cdd = [
        value if str(row.get("data_type", "")).lower() == "actual" else None
        for row, value in zip(selected, cdd_values)
    ]
    forecast_cdd = [
        value if str(row.get("data_type", "")).lower() == "forecast" else None
        for row, value in zip(selected, cdd_values)
    ]
    precipitation = [get_precipitation(row) for row in selected]
    normal_precipitation = [get_normal_precipitation(row) for row in selected]
    actual_precipitation = [
        value if str(row.get("data_type", "")).lower() == "actual" else None
        for row, value in zip(selected, precipitation)
    ]
    forecast_precipitation = [
        value if str(row.get("data_type", "")).lower() == "forecast" else None
        for row, value in zip(selected, precipitation)
    ]
    departures = [
        round1(cdd - normal)
        if cdd is not None and normal is not None
        else None
        for cdd, normal in zip(cdd_values, normal_cdd)
    ]

    x = list(range(len(labels)))
    fig, (cdd_ax, precip_ax) = plt.subplots(
        2,
        1,
        figsize=(17, 10.8),
        dpi=150,
        gridspec_kw={"height_ratios": [2.2, 1.0]},
        sharex=True,
    )
    fig.patch.set_facecolor("white")
    cdd_ax.set_facecolor("white")
    precip_ax.set_facecolor("white")

    all_cdd = [v for v in cdd_values + normal_cdd if v is not None]
    if spec["bands"]:
        y_max = max(30, max(all_cdd + [23]) + 3)
        cdd_ax.axhspan(20, 23, color="#facc15", alpha=0.16, label="Caution 20-23 CDD")
        cdd_ax.axhspan(23, y_max, color="#ef4444", alpha=0.10, label="Warning 23+ CDD")
    else:
        y_max = max(10, max(all_cdd + [0]) + 4)

    def nan_series(values: list[float | None]) -> list[float]:
        return [float("nan") if value is None else value for value in values]

    cdd_ax.plot(
        x,
        nan_series(actual_cdd),
        color="#2563eb",
        linewidth=3.2,
        marker="o",
        markersize=5.2,
        label=f"Actual {name}",
        zorder=6,
    )
    cdd_ax.plot(
        x,
        nan_series(forecast_cdd),
        color="#dc2626",
        linewidth=3.2,
        linestyle="--",
        marker="o",
        markersize=5.2,
        label=f"Forecast {name}",
        zorder=6,
    )
    cdd_ax.plot(
        x,
        nan_series(normal_cdd),
        color="#4b5563",
        linewidth=2.4,
        linestyle=":",
        marker="o",
        markersize=4.2,
        label=f"Normal {name}",
        zorder=5,
    )

    for index, value in enumerate(cdd_values):
        if value is None:
            continue
        color = "#2563eb" if actual_cdd[index] is not None else "#dc2626"
        cdd_ax.text(
            index,
            value + 0.42,
            f"{value:.1f}",
            ha="center",
            va="bottom",
            fontsize=8,
            color=color,
            fontweight="bold",
        )

    for index, departure in enumerate(departures):
        cdd_value = cdd_values[index]
        if departure is not None and cdd_value is not None:
            cdd_ax.text(
                index,
                cdd_value + 1.35,
                f"{departure:+.1f}",
                ha="center",
                va="bottom",
                fontsize=8,
                color="#b91c1c" if departure >= 0 else "#1d4ed8",
            )

    run_date = datetime.now().strftime("%Y-%m-%d")
    first_date = row_date(selected[0])
    last_date = row_date(selected[-1])
    cdd_ax.set_title(
        f"Texas 4-City Average {name} vs Normal ({first_date} to {last_date})\nGenerated {run_date}",
        fontsize=17,
        fontweight="bold",
        pad=20,
    )
    cdd_ax.set_ylabel(f"{name}, base 65F", fontsize=11)
    cdd_ax.set_ylim(0, y_max)
    cdd_ax.tick_params(axis="y", labelsize=9)
    cdd_ax.grid(axis="y", linestyle="--", alpha=0.28)
    cdd_ax.spines["top"].set_visible(False)
    cdd_ax.spines["right"].set_visible(False)

    precip_width = 0.72
    precip_ax.bar(
        x,
        [0 if value is None else value for value in actual_precipitation],
        width=precip_width,
        color="#0f766e",
        alpha=0.78,
        label="Actual Precip",
    )
    precip_ax.bar(
        x,
        [0 if value is None else value for value in forecast_precipitation],
        width=precip_width,
        color="#38bdf8",
        alpha=0.78,
        label="Forecast Precip",
    )
    precip_ax.plot(
        x,
        nan_series(normal_precipitation),
        color="#64748b",
        linewidth=2.0,
        linestyle=":",
        marker="o",
        markersize=3.8,
        label="Normal Precip",
        zorder=5,
    )

    for index, value in enumerate(precipitation):
        if value is not None and value >= 0.01:
            color = "#0f766e" if actual_precipitation[index] is not None else "#0369a1"
            precip_ax.text(
                index,
                value + 0.015,
                f"{value:.2f}",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=color,
            )

    precip_values = [v for v in precipitation + normal_precipitation if v is not None]
    precip_y_max = max(0.25, max(precip_values + [0.1]) * 1.35)
    precip_ax.set_ylabel("Precip, inch", fontsize=11)
    precip_ax.set_ylim(0, precip_y_max)
    precip_ax.set_xticks(x)
    precip_ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=9)
    precip_ax.tick_params(axis="y", labelsize=9)
    precip_ax.grid(axis="y", linestyle="--", alpha=0.28)
    precip_ax.spines["top"].set_visible(False)
    precip_ax.spines["right"].set_visible(False)

    handles = []
    names = []
    for axis in (cdd_ax, precip_ax):
        axis_handles, axis_names = axis.get_legend_handles_labels()
        handles.extend(axis_handles)
        names.extend(axis_names)
    unique = dict(zip(names, handles))
    fig.legend(
        unique.values(),
        unique.keys(),
        loc="upper center",
        bbox_to_anchor=(0.5, 0.055),
        ncol=8,
        frameon=False,
        fontsize=8.5,
    )

    note = "CDD level: Caution = 20 to 23, Warning = 23+" if spec["bands"] else "HDD = max(0, 65F - daily mean temp)"
    fig.text(0.5, 0.018, note, ha="center", fontsize=9, color="#4b5563")
    fig.subplots_adjust(left=0.07, right=0.98, top=0.86, bottom=0.17, hspace=0.12)

    buffer = BytesIO()
    fig.savefig(buffer, format="png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buffer.seek(0)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Seasonal weather chart (/create-weather-chart)
#   KPI strip + degree days (HDD or CDD, auto by season) + mean-temp departure
#   + daily temperature range with freeze / heat reference lines.
# ---------------------------------------------------------------------------

CT = ZoneInfo("America/Chicago")

INK = "#191919"
INK_2 = "#666666"
GRID = "#e5e5e5"
WEEKEND = "#f4f4f4"
ACTUAL = "#2370cd"      # blue 500
FORECAST = "#9dc8f7"    # blue 200 (same hue, lighter = forecast)
NORMAL = "#3d3d3d"
WARM = "#ec4647"        # diverging red pole
COLD = "#257de0"        # diverging blue pole
RANGE = "#b6d5f8"
CRITICAL = "#dc3c3d"
SERIOUS = "#f18a59"


def get_low(row: dict[str, Any]) -> float | None:
    for key in ("temp_min_f", "temp_low_f", "min_temp_f"):
        value = to_float(row.get(key))
        if value is not None:
            return value
    return None


def pick_metric(selected: list[dict[str, Any]]) -> str:
    hdd = sum(get_normal_hdd(row) or 0 for row in selected)
    cdd = sum(get_normal_cdd(row) or 0 for row in selected)
    return "hdd" if hdd >= cdd else "cdd"


def build_weather_png(rows: list[dict[str, Any]], metric: str = "auto") -> bytes:
    selected = selected_average_rows(rows)
    if not selected:
        raise ValueError("No Texas average rows found. Expected region 'Texas 4-city average'.")
    if metric not in METRICS:
        metric = pick_metric(selected)
    spec = METRICS[metric]
    name = spec["label"]
    is_heat = metric == "cdd"

    n = len(selected)
    x = list(range(n))
    dates = [datetime.strptime(row_date(r)[:10], "%Y-%m-%d") for r in selected]
    is_actual = [str(r.get("data_type", "")).lower() == "actual" for r in selected]
    dd = [spec["get"](r) for r in selected]
    dd_normal = [spec["get_normal"](r) for r in selected]
    mean = [to_float(r.get("temp_mean_f")) for r in selected]
    mean_normal = [to_float(r.get("normal_temp_mean_f")) for r in selected]
    highs = [to_float(r.get("temp_max_f")) for r in selected]
    lows = [get_low(r) for r in selected]
    has_lows = any(v is not None for v in lows)
    departure = [
        (m - nm) if m is not None and nm is not None else None
        for m, nm in zip(mean, mean_normal)
    ]
    first_fc = next((i for i, a in enumerate(is_actual) if not a), n)

    # ---- KPI numbers -------------------------------------------------------
    def window_sum(idx: list[int]) -> tuple[float, float]:
        a = sum(dd[i] or 0 for i in idx)
        b = sum(dd_normal[i] or 0 for i in idx)
        return a, b

    fc_idx = [i for i in range(first_fc, n)]
    kpis = []
    for label, idx in (
        ("Next 7 days", fc_idx[:7]),
        (f"Next {len(fc_idx)} days", fc_idx),
        ("Month-to-date", [i for i in range(first_fc) if dates[i].month == dates[first_fc - 1].month]),
    ):
        if not idx:
            continue
        a, b = window_sum(idx)
        kpis.append((f"{label} {name}", f"{a:.0f}", a - b, b))

    if fc_idx:
        if is_heat:
            src = [(highs[i], i) for i in fc_idx if highs[i] is not None]
            val, i = max(src) if src else (None, None)
            extreme = ("Hottest day ahead", f"{val:.0f}°F", dates[i].strftime("%a %m/%d") + " high") if val is not None else None
        else:
            series = lows if has_lows else mean
            src = [(series[i], i) for i in fc_idx if series[i] is not None]
            val, i = min(src) if src else (None, None)
            word = "low" if has_lows else "mean"
            extreme = ("Coldest day ahead", f"{val:.0f}°F", dates[i].strftime("%a %m/%d") + f" {word}") if val is not None else None
    else:
        extreme = None

    # ---- figure ------------------------------------------------------------
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig = plt.figure(figsize=(9.2, 9.6), dpi=220, facecolor="white")
    # rows: KPI, spacer (legend), degree days, departure, spacer (legend), temperature
    grid = fig.add_gridspec(
        6, 1, height_ratios=[0.62, 0.2, 2.1, 1.05, 0.2, 1.45], hspace=0.1,
        left=0.085, right=0.975, top=0.905, bottom=0.10,
    )
    kpi_ax = fig.add_subplot(grid[0])
    dd_ax = fig.add_subplot(grid[2])
    dep_ax = fig.add_subplot(grid[3], sharex=dd_ax)
    t_ax = fig.add_subplot(grid[5], sharex=dd_ax)

    now_ct = datetime.now(CT)
    # metric may be forced by month rule (Apr/Oct send both), so describe the metric, not the season
    season = "Cooling degree days" if is_heat else "Heating degree days"
    fig.text(0.085, 0.958, f"Texas Weather — {name} vs Normal", fontsize=15, fontweight="bold", color=INK)
    fig.text(
        0.085, 0.932,
        f"{season} · 4-city average · actual {dates[0]:%m/%d}–{dates[first_fc - 1]:%m/%d}"
        + (f" · forecast {dates[first_fc]:%m/%d}–{dates[-1]:%m/%d}" if first_fc < n else "")
        if first_fc > 0 else
        f"{season} · 4-city average · forecast {dates[0]:%m/%d}–{dates[-1]:%m/%d}",
        fontsize=9.5, color=INK_2,
    )
    fig.text(0.975, 0.958, f"Run {now_ct:%Y-%m-%d %H:%M} CT", fontsize=9, color=INK_2, ha="right")

    # KPI strip
    kpi_ax.axis("off")
    tiles = kpis + ([extreme] if extreme else [])
    width = 1 / max(len(tiles), 1)
    for k, tile in enumerate(tiles):
        x0 = k * width
        kpi_ax.add_patch(plt.Rectangle((x0 + 0.004, 0.02), width - 0.012, 0.96, transform=kpi_ax.transAxes,
                                       facecolor="#f7f7f7", edgecolor="none"))
        kpi_ax.text(x0 + 0.02, 0.78, tile[0], transform=kpi_ax.transAxes, fontsize=8.6, color=INK_2, va="center")
        kpi_ax.text(x0 + 0.02, 0.42, tile[1], transform=kpi_ax.transAxes, fontsize=16, fontweight="bold", color=INK, va="center")
        if len(tile) == 4:
            _, _, diff, normal = tile
            pct = f" ({diff / normal * 100:+.0f}%)" if normal >= 5 else ""
            colder = (diff > 0) != is_heat  # more HDD = colder; more CDD = hotter
            arrow = "▲" if diff > 0.5 else ("▼" if diff < -0.5 else "■")
            color = INK_2 if abs(diff) <= 0.5 else (COLD if colder else WARM)
            kpi_ax.text(x0 + 0.02, 0.13, f"{arrow} {diff:+.0f}{pct} vs normal {normal:.0f}",
                        transform=kpi_ax.transAxes, fontsize=8.4, color=color, va="center")
        else:
            kpi_ax.text(x0 + 0.02, 0.13, tile[2], transform=kpi_ax.transAxes, fontsize=8.4, color=INK_2, va="center")

    # shared decorations
    for ax in (dd_ax, dep_ax, t_ax):
        ax.set_facecolor("white")
        for i, d in enumerate(dates):
            if d.weekday() >= 5:
                ax.axvspan(i - 0.5, i + 0.5, color=WEEKEND, zorder=0, lw=0)
        if 0 < first_fc < n:
            ax.axvline(first_fc - 0.5, color="#9a9a9a", lw=1.1, ls=(0, (4, 3)), zorder=1)
        ax.grid(axis="y", color=GRID, lw=0.8, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color("#bdbdbd")
        ax.spines["bottom"].set_color("#bdbdbd")
        ax.tick_params(colors=INK_2, labelsize=8.6, length=0)
        ax.set_xlim(-0.6, n - 0.4)

    # Panel 1: degree days
    dd_vals = [v or 0 for v in dd]
    dd_ax.bar([i for i in x if is_actual[i]], [dd_vals[i] for i in x if is_actual[i]],
              width=0.7, color=ACTUAL, label=f"Actual {name}", zorder=3)
    dd_ax.bar([i for i in x if not is_actual[i]], [dd_vals[i] for i in x if not is_actual[i]],
              width=0.7, color=FORECAST, hatch="////", edgecolor="white", linewidth=0,
              label=f"Forecast {name}", zorder=3)
    dd_ax.step(x, [v if v is not None else float("nan") for v in dd_normal], where="mid",
               color=NORMAL, lw=1.8, label=f"Normal {name} (1991–2020)", zorder=4)
    top = max(dd_vals + [v or 0 for v in dd_normal] + [5])
    dd_ax.set_ylim(0, top * 1.22)
    dd_ax.set_ylabel(f"{name} (base 65°F)", fontsize=9, color=INK_2)
    # selective labels: last actual and peak forecast
    label_idx = set()
    if first_fc > 0:
        label_idx.add(first_fc - 1)
    if first_fc < n:
        label_idx.add(max(range(first_fc, n), key=lambda i: dd_vals[i]))
    for i in label_idx:
        if dd_vals[i] > 0:
            dd_ax.text(i, dd_vals[i] + top * 0.025, f"{dd_vals[i]:.0f}", ha="center", va="bottom",
                       fontsize=8.6, color=INK, fontweight="bold", zorder=5)
    # zero-degree-day days: small gray mark so they don't read as missing data
    for i in x:
        if dd[i] is not None and dd_vals[i] < 0.05:
            dd_ax.text(i, top * 0.015, "0", ha="center", va="bottom", fontsize=7.4, color="#9a9a9a", zorder=5)
    if 0 < first_fc < n:
        dd_ax.text(first_fc - 0.35, top * 1.17, "Forecast →", fontsize=8.4, color=INK_2, va="top")
    dd_ax.legend(loc="lower left", ncol=3, frameon=False, fontsize=8.4, handlelength=1.6,
                 bbox_to_anchor=(0, 1.01), borderaxespad=0)
    plt.setp(dd_ax.get_xticklabels(), visible=False)

    # Panel 2: mean temperature departure (diverging)
    dep_vals = [v if v is not None else 0 for v in departure]
    colors = [WARM if v > 0 else COLD for v in dep_vals]
    for i in x:
        dep_ax.bar(i, dep_vals[i], width=0.7, color=colors[i], alpha=1.0 if is_actual[i] else 0.5,
                   hatch=None if is_actual[i] else "////", edgecolor="white", linewidth=0, zorder=3)
    lim = max([abs(v) for v in dep_vals] + [6]) * 1.25
    dep_ax.set_ylim(-lim, lim)
    dep_ax.axhline(0, color="#9a9a9a", lw=0.9, zorder=2)
    dep_ax.set_ylabel("Mean temp vs\nnormal (°F)", fontsize=9, color=INK_2)
    dep_ax.text(0.003, 0.96, "warmer ▲", transform=dep_ax.transAxes, fontsize=7.8, color=WARM, va="top")
    dep_ax.text(0.003, 0.04, "colder ▼", transform=dep_ax.transAxes, fontsize=7.8, color=COLD, va="bottom")
    for i in (max(x, key=lambda i: dep_vals[i]), min(x, key=lambda i: dep_vals[i])):
        v = dep_vals[i]
        if abs(v) >= 3:
            dep_ax.text(i, v + (lim * 0.05 if v > 0 else -lim * 0.05), f"{v:+.0f}°", ha="center",
                        va="bottom" if v > 0 else "top", fontsize=8.2, color=INK, zorder=5)
    plt.setp(dep_ax.get_xticklabels(), visible=False)

    # Panel 3: daily temperature range + reference lines
    nan = float("nan")
    if has_lows:
        for i in x:
            if lows[i] is not None and highs[i] is not None:
                t_ax.vlines(i, lows[i], highs[i], color=ACTUAL if is_actual[i] else RANGE, lw=5.5,
                            zorder=3, capstyle="round")
        t_ax.plot([], [], color=RANGE, lw=5.5, label="Daily low–high")
    else:
        t_ax.plot(x, [v if v is not None else nan for v in highs], color=ACTUAL, lw=1.8, label="Daily high", zorder=3)
    t_ax.plot(x, [v if v is not None else nan for v in mean], color=INK, lw=0, marker="o", markersize=3.6,
              label="Daily mean", zorder=4)
    t_ax.plot(x, [v if v is not None else nan for v in mean_normal], color=NORMAL, lw=1.4, ls=(0, (4, 2)),
              label="Normal mean", zorder=2)
    temps = [v for v in highs + lows + mean + mean_normal if v is not None]
    lo, hi = min(temps), max(temps)
    refs = [(100, "100°F", SERIOUS), (105, "105°F", CRITICAL)] if is_heat else [(32, "32°F freeze", SERIOUS), (20, "20°F hard freeze", CRITICAL)]
    shown = []
    for value, text, color in refs:
        near = (hi >= value - 8) if is_heat else (lo <= value + 8)
        if near:
            t_ax.axhline(value, color=color, lw=1.2, ls=(0, (2, 2)), zorder=2)
            t_ax.text(n - 0.45, value, f" {text}", fontsize=7.8, color=color, va="bottom", ha="right")
            shown.append(value)
    if shown:
        lo, hi = min([lo] + shown), max([hi] + shown)
    pad = (hi - lo) * 0.12 + 2
    t_ax.set_ylim(lo - pad, hi + pad)
    t_ax.set_ylabel("Temperature (°F)", fontsize=9, color=INK_2)
    if not shown:
        if is_heat:
            note = f"No 100°F days in the window (peak {max(v for v in highs if v is not None):.0f}°F)"
        else:
            base = lows if has_lows else mean
            note = f"No freeze risk in the window (lowest {min(v for v in base if v is not None):.0f}°F)"
        t_ax.text(0.995, 0.05, note, transform=t_ax.transAxes, fontsize=7.8, color=INK_2, ha="right", va="bottom")
    t_ax.legend(loc="lower left", ncol=3, frameon=False, fontsize=8.0, handlelength=1.6,
                bbox_to_anchor=(0, 1.01), borderaxespad=0)
    t_ax.set_xticks(x)
    t_ax.set_xticklabels([f"{d:%a}\n{d:%m/%d}" for d in dates], fontsize=7.6)

    fig.text(
        0.085, 0.03,
        "Houston · Dallas · Austin · San Antonio simple average · Normal = 1991–2020 · Source: Open-Meteo · "
        "Shaded = weekend",
        fontsize=7.6, color=INK_2,
    )

    buffer = BytesIO()
    fig.savefig(buffer, format="png", facecolor="white")
    plt.close(fig)
    buffer.seek(0)
    return buffer.getvalue()


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "message": "Texas weather chart API is running",
    }


async def chart_response(request: Request, metric: str):
    try:
        payload = await request.json()
        rows = normalize_rows(payload)
        chart_png = build_chart_png(rows, metric)
    except Exception as exc:
        return JSONResponse(
            status_code=400,
            content={
                "status": "failed",
                "message": str(exc),
            },
        )

    filename = f"texas_{metric}_chart_{datetime.now().strftime('%Y%m%d')}.png"
    return Response(
        content=chart_png,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/create-cdd-chart")
async def create_cdd_chart(request: Request):
    return await chart_response(request, "cdd")


@app.post("/create-hdd-chart")
async def create_hdd_chart(request: Request):
    return await chart_response(request, "hdd")


@app.post("/create-weather-chart")
async def create_weather_chart(request: Request, metric: str = "auto"):
    """Seasonal chart: metric=auto (HDD in heating season, CDD in cooling season), hdd or cdd."""
    try:
        payload = await request.json()
        rows = normalize_rows(payload)
        chart_png = build_weather_png(rows, metric.lower())
    except Exception as exc:
        return JSONResponse(status_code=400, content={"status": "failed", "message": str(exc)})

    filename = f"texas_weather_chart_{datetime.now(CT).strftime('%Y%m%d')}.png"
    return Response(
        content=chart_png,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Gas & ERCOT power email charts (v2). Data: Price Tracker Google Sheet.
# Moved here from energy-price-charts because this service auto-deploys on push.
def _energy_month(month: str | None) -> str | None:
    return None if not month or month.lower() == "current" else month[:7]


def _png(content: bytes, name: str) -> Response:
    return Response(content=content, media_type="image/png",
                    headers={"Content-Disposition": f'inline; filename="{name}"'})


@app.get("/energy/gas.png")
def energy_gas_png(month: str = "current"):
    import charts_v2
    import energy_data

    now_ct = datetime.now(CT)
    try:
        rows = energy_data.fetch_gas_rows()
        years = {r.price_date.year for r in rows} | {now_ct.year}
        holidays = set().union(*(energy_data.us_market_holidays(y) for y in years))
        png = charts_v2.render_gas_v2(rows, holidays, lambda m: energy_data.previous_month_lds_row(rows, m),
                                      now_ct, _energy_month(month))
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": f"{type(exc).__name__}: {exc}"})
    return _png(png, f"gas-{now_ct:%Y-%m-%d}.png")


@app.get("/energy/power.png")
def energy_power_png(month: str = "current"):
    import charts_v2
    import energy_data

    now_ct = datetime.now(CT)
    try:
        png = charts_v2.render_power_v2(energy_data.fetch_power_rows(), now_ct, _energy_month(month))
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": f"{type(exc).__name__}: {exc}"})
    return _png(png, f"power-{now_ct:%Y-%m-%d}.png")


# ---------------------------------------------------------------------------
# Email body summaries (numbers match the chart KPI strips)
def _arrow(diff: float, eps: float) -> str:
    return "▲" if diff > eps else ("▼" if diff < -eps else "■")


def weather_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    selected = selected_average_rows(rows)
    if not selected:
        raise ValueError("No Texas average rows found.")
    dates = [datetime.strptime(row_date(r)[:10], "%Y-%m-%d") for r in selected]
    is_actual = [str(r.get("data_type", "")).lower() == "actual" for r in selected]
    fc = [i for i, a in enumerate(is_actual) if not a]
    next7 = fc[:7]
    tiles: dict[str, dict[str, str]] = {}
    facts: dict[str, Any] = {}
    for metric in ("hdd", "cdd"):
        spec = METRICS[metric]
        a = sum(spec["get"](selected[i]) or 0 for i in next7)
        b = sum(spec["get_normal"](selected[i]) or 0 for i in next7)
        d = a - b
        pct = f" ({d / b * 100:+.0f}%)" if b >= 5 else ""
        facts[f"{metric}_next7"], facts[f"{metric}_next7_normal"] = a, b
        tiles[metric] = {"label": f"Next 7 days {spec['label']}", "value": f"{a:.0f}",
                         "sub": f"{_arrow(d, 0.5)} {d:+.0f}{pct} vs normal {b:.0f}"}
    lows = [get_low(r) for r in selected]
    highs = [to_float(r.get("temp_max_f")) for r in selected]
    means = [to_float(r.get("temp_mean_f")) for r in selected]
    normals = [to_float(r.get("normal_temp_mean_f")) for r in selected]
    low_src = lows if any(lows[i] is not None for i in fc) else means
    cold = min(((low_src[i], i) for i in fc if low_src[i] is not None), default=None)
    hot = max(((highs[i], i) for i in fc if highs[i] is not None), default=None)
    if cold:
        tiles["coldest"] = {"label": "Coldest day ahead", "value": f"{cold[0]:.0f}°F",
                            "sub": f"{dates[cold[1]]:%a %m/%d} " + ("low" if low_src is lows else "mean")}
        facts["coldest"] = cold[0]
    if hot:
        tiles["hottest"] = {"label": "Hottest day ahead", "value": f"{hot[0]:.0f}°F",
                            "sub": f"{dates[hot[1]]:%a %m/%d} high"}
        facts["hottest"] = hot[0]
    deps = [means[i] - normals[i] for i in next7 if means[i] is not None and normals[i] is not None]
    if deps:
        dep = sum(deps) / len(deps)
        facts["next7_departure"] = dep
        if abs(dep) < 2:
            headline = "Next 7 days near normal"
        else:
            headline = f"Next 7 days {abs(dep):.0f}°F {'warmer' if dep > 0 else 'colder'} than normal"
        if cold and cold[0] <= 32:
            headline += f" · freeze risk {dates[cold[1]]:%a %m/%d} ({cold[0]:.0f}°F)"
        elif hot and hot[0] >= 100:
            headline += f" · {hot[0]:.0f}°F {dates[hot[1]]:%a %m/%d}"
    else:
        headline = "Texas weather update"
    window = f"{dates[fc[0]]:%m/%d}–{dates[fc[-1]]:%m/%d}" if fc else ""
    return {"headline": headline, "forecast_window": window, "tiles": tiles, "facts": facts}


@app.post("/weather-summary")
async def weather_summary_endpoint(request: Request):
    try:
        return weather_summary(normalize_rows(await request.json()))
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": f"{type(exc).__name__}: {exc}"})


def energy_headline(gas: dict, power: dict) -> str:
    g, p = gas.get("facts", {}), power.get("facts", {})
    parts = []
    if "nymex_pct" in g:
        pct = g["nymex_pct"]
        parts.append("NYMEX flat" if abs(pct) < 0.5 else f"NYMEX {'up' if pct > 0 else 'down'} {abs(pct):.1f}%")
    if "katy_vs_iferc" in g:
        k = g["katy_vs_iferc"]
        parts.append("Katy near IFERC" if abs(k) < 0.05 else f"Katy {abs(k):.2f} {'over' if k > 0 else 'under'} IFERC")
    if "da" in p:
        ch = p.get("da_change")
        tail = "" if ch is None else f" ({_arrow(ch, 0.05)}{abs(ch):.2f})"
        parts.append(f"DA {p.get('da_when', '')} ${p['da']:.2f}{tail}")
    return " · ".join(parts) or "Gas and power update"


@app.get("/energy/summary.json")
def energy_summary(month: str = "current"):
    import charts_v2
    import energy_data

    now_ct = datetime.now(CT)
    try:
        g_rows = energy_data.fetch_gas_rows()
        years = {r.price_date.year for r in g_rows} | {now_ct.year}
        holidays = set().union(*(energy_data.us_market_holidays(y) for y in years))
        gas = charts_v2.render_gas_v2(g_rows, holidays, lambda m: energy_data.previous_month_lds_row(g_rows, m),
                                      now_ct, _energy_month(month), summary_only=True)
        power = charts_v2.render_power_v2(energy_data.fetch_power_rows(), now_ct, _energy_month(month),
                                          summary_only=True)
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": f"{type(exc).__name__}: {exc}"})
    return {"run_ct": f"{now_ct:%Y-%m-%d %H:%M}", "run_label": f"{now_ct:%a %m/%d · %H:%M} CT",
            "headline": energy_headline(gas, power), "gas": gas, "power": power}
