"""v2 email charts (matplotlib) for gas and ERCOT power.

Same visual system as the Texas weather chart: KPI strip on top, thin marks,
recessive grid, weekend/holiday shading, selective direct labels, text in ink.
The old Pillow renderers in app.py stay untouched for rollback.
"""

from __future__ import annotations

import datetime as dt
from io import BytesIO
from typing import Callable, Sequence

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

INK = "#191919"
INK_2 = "#666666"
MUTED = "#9a9a9a"
GRID = "#e6e6e6"
SHADE = "#f4f4f4"
TILE = "#f7f7f7"
BLUE = "#2370cd"       # primary series (NYMEX / Katy / DA)
BLUE_LIGHT = "#9dc8f7"
ORANGE = "#e07b28"     # second series (RT)
NEUTRAL = "#3d3d3d"    # reference levels (settle, IFERC)
UP = "#ec4647"         # diverging: positive
DOWN = "#257de0"       # diverging: negative
NAN = float("nan")

MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# --------------------------------------------------------------------------- helpers
def month_start(day: dt.date) -> dt.date:
    return day.replace(day=1)


def prev_month_start(day: dt.date) -> dt.date:
    first = month_start(day)
    return (first - dt.timedelta(days=1)).replace(day=1)


def next_month_start(day: dt.date) -> dt.date:
    first = month_start(day)
    return (first + dt.timedelta(days=32)).replace(day=1)


def contract_label(day: dt.date | None) -> str:
    return f"{MONTH_ABBR[day.month]} '{day.year % 100:02d}" if day else "front"


def days_between(start: dt.date, end: dt.date) -> list[dt.date]:
    out = []
    cur = start
    while cur <= end:
        out.append(cur)
        cur += dt.timedelta(days=1)
    return out


def arrow(diff: float, eps: float) -> str:
    return "▲" if diff > eps else ("▼" if diff < -eps else "■")


def style_axis(ax, dates: Sequence[dt.date], shaded: Callable[[dt.date], bool]) -> None:
    n = len(dates)
    ax.set_facecolor("white")
    for i, d in enumerate(dates):
        if shaded(d):
            ax.axvspan(i - 0.5, i + 0.5, color=SHADE, zorder=0, lw=0)
        if d.day == 1 and i > 0:
            ax.axvline(i - 0.5, color="#c4c4c4", lw=0.9, zorder=1)
    ax.grid(axis="y", color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color("#bdbdbd")
    ax.spines["bottom"].set_color("#bdbdbd")
    ax.tick_params(colors=INK_2, labelsize=8.6, length=0)
    ax.set_xlim(-0.6, n + 0.9)  # right room for last-value labels


def date_ticks(ax, dates: Sequence[dt.date]) -> None:
    idx = [i for i, d in enumerate(dates) if d.weekday() == 0 or d.day == 1]
    # drop a Monday that sits right next to a month start to avoid collisions
    keep = []
    for i in idx:
        if keep and i - keep[-1] < 3:
            if dates[i].day == 1:
                keep[-1] = i
            continue
        keep.append(i)
    ax.set_xticks(keep)
    ax.set_xticklabels(
        [f"{MONTH_ABBR[dates[i].month]} {dates[i].day}" if dates[i].day == 1 else f"{dates[i]:%m/%d}" for i in keep],
        fontsize=7.8,
    )


def month_labels(ax, dates: Sequence[dt.date], y: float = 0.985) -> None:
    starts = [i for i, d in enumerate(dates) if d.day == 1 or i == 0]
    for i in starts:
        ax.text(i - 0.35, y, f"{MONTH_ABBR[dates[i].month]} {dates[i].year}", transform=ax.get_xaxis_transform(),
                fontsize=7.8, color=MUTED, va="top")


def kpi_strip(ax, tiles: list[tuple[str, str, str]]) -> None:
    ax.axis("off")
    width = 1 / max(len(tiles), 1)
    for k, (label, value, sub) in enumerate(tiles):
        x0 = k * width
        ax.add_patch(plt.Rectangle((x0 + 0.004, 0.02), width - 0.012, 0.96, transform=ax.transAxes,
                                   facecolor=TILE, edgecolor="none"))
        ax.text(x0 + 0.02, 0.78, label, transform=ax.transAxes, fontsize=8.4, color=INK_2, va="center")
        ax.text(x0 + 0.02, 0.42, value, transform=ax.transAxes, fontsize=16, fontweight="bold", color=INK, va="center")
        ax.text(x0 + 0.02, 0.13, sub, transform=ax.transAxes, fontsize=8.2, color=INK_2, va="center")


def series(values: Sequence[float | None]) -> list[float]:
    return [NAN if v is None else v for v in values]


def connected(ax, values: Sequence[float | None], **kwargs) -> None:
    """Line through the non-missing points only (bridges weekends), markers on real points."""
    pts = [(i, v) for i, v in enumerate(values) if v is not None]
    if not pts:
        return
    xs, ys = zip(*pts)
    ax.plot(xs, ys, **kwargs)


def nice_ylim(ax, values: Sequence[float], pad_frac: float = 0.12, min_span: float = 0.2) -> tuple[float, float]:
    lo, hi = min(values), max(values)
    span = max(hi - lo, min_span)
    lo, hi = lo - span * pad_frac, hi + span * pad_frac * 1.6
    ax.set_ylim(lo, hi)
    return lo, hi


def legend_above(ax, ncol: int = 3, fontsize: float = 8.2) -> None:
    ax.legend(loc="lower left", ncol=ncol, frameon=False, fontsize=fontsize, handlelength=1.8,
              bbox_to_anchor=(0, 1.01), borderaxespad=0)


def finish(fig) -> bytes:
    buffer = BytesIO()
    fig.savefig(buffer, format="png", facecolor="white")
    plt.close(fig)
    return buffer.getvalue()


def header(fig, title: str, subtitle: str, now_ct: dt.datetime) -> None:
    fig.text(0.085, 0.958, title, fontsize=15, fontweight="bold", color=INK)
    fig.text(0.085, 0.932, subtitle, fontsize=9.5, color=INK_2)
    fig.text(0.975, 0.958, f"Run {now_ct:%Y-%m-%d %H:%M} CT", fontsize=9, color=INK_2, ha="right")


# --------------------------------------------------------------------------- gas
def render_gas_v2(
    rows: list,                      # app.GasRow, sorted by price_date
    holidays: set[dt.date],
    lds_for_month: Callable[[str], object | None],   # app.previous_month_lds_row bound to rows
    now_ct: dt.datetime,
    month: str | None = None,
    summary_only: bool = False,
):
    have = [r for r in rows if r.nymex_price is not None or r.katy_price is not None]
    if not have:
        raise ValueError("No gas rows with NYMEX or Katy prices")

    if month:
        year, mon = map(int, month[:7].split("-"))
        focus = dt.date(year, mon, 1)
        end = min(next_month_start(focus) - dt.timedelta(days=1), max(r.price_date for r in have))
    else:
        end = max(r.price_date for r in have)
        focus = month_start(end)
    start = prev_month_start(focus)
    dates = days_between(start, end)
    by_date = {r.price_date: r for r in rows}
    day_rows = [by_date.get(d) for d in dates]
    nymex = [r.nymex_price if r else None for r in day_rows]
    strip = [r.nymex_strip_date if r else None for r in day_rows]
    katy = [r.katy_price if r else None for r in day_rows]
    hsc = [r.hsc_monthly_price if r else None for r in day_rows]

    # monthly references: contract final settle (prior-month LDS) and IFERC HSC
    months = sorted({month_start(d) for d in dates})
    settle: dict[dt.date, float | None] = {}
    settle_date: dict[dt.date, dt.date | None] = {}
    iferc: dict[dt.date, float | None] = {}
    for m in months:
        lds = lds_for_month(f"{m.year:04d}-{m.month:02d}")
        settle[m] = getattr(lds, "nymex_price", None) if lds else None
        settle_date[m] = getattr(lds, "price_date", None) if lds else None
        vals = [h for d, h in zip(dates, hsc) if month_start(d) == m and h is not None]
        iferc[m] = vals[-1] if vals else None
    settle_line = [settle[month_start(d)] for d in dates]
    iferc_line = [iferc[month_start(d)] for d in dates]
    spread = [k - f if k is not None and f is not None else None for k, f in zip(katy, iferc_line)]

    # ---- KPIs: NYMEX prompt, LDS (current delivery month), IFERC HSC, Katy MTD avg
    today = now_ct.date()
    ny_pts = [(i, v) for i, v in enumerate(nymex) if v is not None]
    k_pts = [(i, v) for i, v in enumerate(katy) if v is not None]
    tiles: list[tuple[str, str, str, str]] = []
    facts: dict = {"asof": f"{end:%Y-%m-%d}"}
    cur_m = month_start(end)
    mon = MONTH_ABBR[cur_m.month]
    last = None
    if ny_pts:
        i_last, last = ny_pts[-1]
        facts["nymex"] = last
        same = [(i, v) for i, v in ny_pts[:-1] if strip[i] == strip[i_last]]
        sub = contract_label(strip[i_last])
        if same:
            d = last - same[-1][1]
            facts["nymex_pct"] = d / same[-1][1] * 100
            sub += f" · {arrow(d, 0.0005)} {d:+.3f} ({facts['nymex_pct']:+.1f}%) d/d"
        when = "today" if dates[i_last] == today else f"{dates[i_last]:%m/%d}"
        tiles.append(("nymex", f"NYMEX prompt ({when})", f"${last:.3f}", sub))
    if settle.get(cur_m) is not None:
        s_date = settle_date.get(cur_m)
        sub = f"settled {s_date:%m/%d}" if s_date else "final settle"
        if last is not None:
            sub += f" · prompt {last - settle[cur_m]:+.3f}"
        tiles.append(("lds", f"LDS ({mon} contract)", f"${settle[cur_m]:.3f}", sub))
    if iferc.get(cur_m) is not None:
        prev_m = prev_month_start(cur_m)
        prev = iferc.get(prev_m)
        sub = f"{MONTH_ABBR[prev_m.month]} {prev:.3f} · {iferc[cur_m] - prev:+.3f} m/m" if prev is not None else "monthly index"
        tiles.append(("iferc", f"IFERC HSC ({mon})", f"${iferc[cur_m]:.3f}", sub))
    if k_pts:
        facts["katy"] = k_pts[-1][1]
        mtd = [(i, v) for i, v in k_pts if month_start(dates[i]) == cur_m]
        if mtd:
            avg = sum(v for _, v in mtd) / len(mtd)
            sub = f"{len(mtd)} days"
            if iferc.get(cur_m) is not None:
                facts["katy_vs_iferc"] = avg - iferc[cur_m]
                sub += f" · {avg - iferc[cur_m]:+.3f} vs IFERC"
            tiles.append(("katy_mtd", f"Katy MTD avg ({mon})", f"${avg:.3f}", sub))
    if summary_only:
        return {"tiles": {k: {"label": l, "value": v, "sub": s} for k, l, v, s in tiles}, "facts": facts}
    tiles = [t[1:] for t in tiles]

    # ---- figure
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig = plt.figure(figsize=(9.2, 9.6), dpi=220, facecolor="white")
    grid = fig.add_gridspec(6, 1, height_ratios=[0.62, 0.2, 1.75, 0.2, 1.75, 0.95], hspace=0.1,
                            left=0.085, right=0.975, top=0.905, bottom=0.09)
    kpi_ax = fig.add_subplot(grid[0])
    ny_ax = fig.add_subplot(grid[2])
    k_ax = fig.add_subplot(grid[4], sharex=ny_ax)
    s_ax = fig.add_subplot(grid[5], sharex=ny_ax)
    header(fig, "Gas Prices — NYMEX & Houston Cash",
           f"Henry Hub front month · Katy daily vs HSC IFERC monthly · {dates[0]:%m/%d}–{dates[-1]:%m/%d/%Y} · $/MMBtu",
           now_ct)
    kpi_strip(kpi_ax, tiles)

    last_ny = max((d for d, v in zip(dates, nymex) if v is not None), default=end)
    no_settle = {d for d, v in zip(dates, nymex) if v is None and d <= last_ny}

    def off_day(d: dt.date) -> bool:
        return d.weekday() >= 5 or d in no_settle

    for ax in (ny_ax, k_ax, s_ax):
        style_axis(ax, dates, off_day)

    n = len(dates)
    # Panel 1: NYMEX
    connected(ny_ax, nymex, color=BLUE, lw=2, marker="o", markersize=3.4, zorder=4,
              label="NYMEX front-month settle")
    ny_ax.step(range(n), series(settle_line), where="mid", color=NEUTRAL, lw=1.4, ls=(0, (4, 2)), zorder=3,
               label="Contract final settle (delivery month)")
    vals = [v for v in nymex + settle_line if v is not None]
    if vals:
        lo, hi = nice_ylim(ny_ax, vals)
        # contract roll markers
        for i in range(1, n):
            if strip[i] and any(strip[j] for j in range(i)):
                prev_strip = next((strip[j] for j in range(i - 1, -1, -1) if strip[j]), None)
                if prev_strip and strip[i] != prev_strip:
                    ny_ax.annotate(f"roll → {contract_label(strip[i])}", xy=(i, nymex[i]), xytext=(i, hi - (hi - lo) * 0.06),
                                   fontsize=7.6, color=INK_2, ha="center", va="top",
                                   arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
        if ny_pts:
            i_last, last = ny_pts[-1]
            ny_ax.text(i_last + 0.3, last, f"{last:.3f}", fontsize=8.6, fontweight="bold", color=INK, va="center")
            i_max, v_max = max(ny_pts[:-1] or ny_pts, key=lambda p: p[1])
            i_min, v_min = min(ny_pts[:-1] or ny_pts, key=lambda p: p[1])
            refs = [r for r in settle.values() if r is not None]
            for i, v, va, dy in ((i_max, v_max, "bottom", 1), (i_min, v_min, "top", -1)):
                near_ref = any(abs(v + dy * (hi - lo) * 0.05 - r) < (hi - lo) * 0.05 for r in refs)
                if i != i_last and not near_ref:
                    ny_ax.text(i, v + dy * (hi - lo) * 0.03, f"{v:.3f}", fontsize=7.8, color=INK_2, ha="center", va=va)
        for m in months:
            if settle[m] is not None:
                last = max(i for i, d in enumerate(dates) if month_start(d) == m)
                ny_ax.text(last + 0.4, settle[m] - (hi - lo) * 0.025, f"{MONTH_ABBR[m.month]} settle {settle[m]:.3f}",
                           fontsize=7.6, color=NEUTRAL, va="top", ha="right")
    ny_ax.set_ylabel("$/MMBtu", fontsize=9, color=INK_2)
    legend_above(ny_ax, ncol=2)
    plt.setp(ny_ax.get_xticklabels(), visible=False)

    # Panel 2: Katy vs IFERC
    connected(k_ax, katy, color=BLUE, lw=2, marker="o", markersize=3.0, zorder=4, label="Katy daily (flow date)")
    k_ax.step(range(n), series(iferc_line), where="mid", color=NEUTRAL, lw=1.4, ls=(0, (4, 2)), zorder=3,
              label="HSC IFERC monthly index")
    vals = [v for v in katy + iferc_line if v is not None]
    if vals:
        lo, hi = nice_ylim(k_ax, vals)
        if k_pts:
            i_last, last = k_pts[-1]
            k_ax.text(i_last + 0.3, last, f"{last:.3f}", fontsize=8.6, fontweight="bold", color=INK, va="center")
            i_max, v_max = max(k_pts, key=lambda p: p[1])
            i_min, v_min = min(k_pts, key=lambda p: p[1])
            for i, v, va, dy in ((i_max, v_max, "bottom", 1), (i_min, v_min, "top", -1)):
                if i != i_last:
                    k_ax.text(i, v + dy * (hi - lo) * 0.03, f"{v:.3f}", fontsize=7.8, color=INK_2, ha="center", va=va)
        for m in months:
            if iferc[m] is not None:
                last = max(i for i, d in enumerate(dates) if month_start(d) == m)
                k_ax.text(last + 0.4, iferc[m] - (hi - lo) * 0.025, f"{MONTH_ABBR[m.month]} IFERC {iferc[m]:.3f}",
                          fontsize=7.6, color=NEUTRAL, va="top", ha="right")
    k_ax.set_ylabel("$/MMBtu", fontsize=9, color=INK_2)
    legend_above(k_ax, ncol=2)
    plt.setp(k_ax.get_xticklabels(), visible=False)

    # Panel 3: Katy − IFERC spread (diverging)
    sp = [v if v is not None else 0 for v in spread]
    s_ax.bar(range(n), sp, width=0.7, color=[UP if v > 0 else DOWN for v in sp], zorder=3, linewidth=0)
    lim = max([abs(v) for v in sp] + [0.1]) * 1.6
    s_ax.set_ylim(-lim, lim)
    s_ax.axhline(0, color=MUTED, lw=0.9, zorder=2)
    s_ax.set_ylabel("Katy − IFERC\n(+ = Katy above)", fontsize=8.6, color=INK_2)
    real = [(i, v) for i, v in enumerate(spread) if v is not None]
    if real:
        i_last, v_last = real[-1]
        s_ax.text(i_last, v_last + (lim * 0.06 if v_last >= 0 else -lim * 0.06), f"{v_last:+.3f}", ha="center",
                  va="bottom" if v_last >= 0 else "top", fontsize=8.0, color=INK, zorder=5)
    date_ticks(s_ax, dates)
    month_labels(ny_ax, dates)

    fig.text(0.085, 0.025,
             "NYMEX = Henry Hub front-month daily settle (business days) · Contract final settle = 3rd-last business day "
             "of the prior month · Shaded = weekend / no settle",
             fontsize=7.4, color=INK_2)
    return finish(fig)


# --------------------------------------------------------------------------- power
def render_power_v2(rows: list, now_ct: dt.datetime, month: str | None = None, summary_only: bool = False):
    """rows: app.PowerHourlyRow list (hourly, LZ_HOUSTON prices; ERCOT system load)."""
    today = now_ct.date()
    grouped: dict[dt.date, list] = {}
    for r in rows:
        grouped.setdefault(r.date, []).append(r)
    if not grouped:
        raise ValueError("No power rows")

    def complete(d: dt.date, attr: str) -> bool:
        n_hours = sum(1 for r in grouped.get(d, []) if getattr(r, attr) is not None)
        return n_hours >= 23 and d < today

    def avg(d: dt.date, attr: str) -> float | None:
        vals = [getattr(r, attr) for r in grouped.get(d, []) if getattr(r, attr) is not None]
        return sum(vals) / len(vals) if vals else None

    def peak(d: dt.date, attr: str) -> float | None:
        vals = [getattr(r, attr) for r in grouped.get(d, []) if getattr(r, attr) is not None]
        return max(vals) / 1000 if vals else None

    da_days = [d for d in grouped if sum(1 for r in grouped[d] if r.dam is not None) >= 23]
    if not da_days:
        raise ValueError("No complete DA days")
    if month:
        year, mon = map(int, month[:7].split("-"))
        focus = dt.date(year, mon, 1)
        end = min(next_month_start(focus) - dt.timedelta(days=1), max(da_days))
    else:
        end = max(da_days)
        focus = month_start(min(end, today))
    start = prev_month_start(focus)
    dates = days_between(start, end)
    n = len(dates)

    da = [avg(d, "dam") if sum(1 for r in grouped.get(d, []) if r.dam is not None) >= 23 else None for d in dates]
    rt = [avg(d, "rtm") if complete(d, "rtm") else None for d in dates]
    load = [peak(d, "demand") if complete(d, "demand") else None for d in dates]
    net = [peak(d, "net_load") if complete(d, "net_load") else None for d in dates]
    spread = [a - r if r is not None and a is not None else None for r, a in zip(rt, da)]  # DA − RT
    is_future = [d > today for d in dates]

    # ---- KPIs: month-to-date averages (DA, RT full days, DA − RT matched days, daily peak load)
    tiles: list[tuple[str, str, str, str]] = []
    facts: dict = {}
    da_pts = [(i, v) for i, v in enumerate(da) if v is not None]
    rt_pts = [(i, v) for i, v in enumerate(rt) if v is not None]
    ld_pts = [(i, v) for i, v in enumerate(load) if v is not None]
    if da_pts:  # latest DA (incl. tomorrow) for the email subject
        i, v = da_pts[-1]
        when = "tomorrow" if dates[i] == today + dt.timedelta(days=1) else ("today" if dates[i] == today else f"{dates[i]:%m/%d}")
        facts["da"], facts["da_when"] = v, when
        if len(da_pts) > 1:
            facts["da_change"] = v - da_pts[-2][1]
    # today's averages for the email subject (RT is partial until the day ends)
    facts["da_today"] = avg(today, "dam")
    rt_today = [r.rtm for r in grouped.get(today, []) if r.rtm is not None]
    facts["rt_today"] = sum(rt_today) / len(rt_today) if rt_today else None
    facts["rt_today_hours"] = len(rt_today)
    mon = MONTH_ABBR[focus.month]
    mtd = [i for i, d in enumerate(dates) if month_start(d) == focus and d <= today]

    def mavg(values):
        pts = [(i, values[i]) for i in mtd if values[i] is not None]
        return (sum(v for _, v in pts) / len(pts), pts) if pts else (None, [])

    da_avg, da_m = mavg(da)
    rt_avg, rt_m = mavg(rt)
    sp_avg, sp_m = mavg(spread)
    ld_avg, ld_m = mavg(load)
    facts.update({"da_mtd": da_avg, "rt_mtd": rt_avg, "da_rt_mtd": sp_avg, "peak_mtd": ld_avg})
    if da_avg is not None:
        tail = f" · tmrw {facts['da']:.2f}" if facts.get("da_when") == "tomorrow" else ""
        tiles.append(("da_mtd", f"DA MTD avg ({mon})", f"${da_avg:.2f}", f"{len(da_m)} days thru {dates[da_m[-1][0]]:%m/%d}{tail}"))
    else:
        tiles.append(("da_mtd", f"DA MTD avg ({mon})", "—", "no data yet"))
    if rt_avg is not None:
        tiles.append(("rt_mtd", f"RT MTD avg ({mon})", f"${rt_avg:.2f}", f"{len(rt_m)} full days thru {dates[rt_m[-1][0]]:%m/%d}"))
    else:
        tiles.append(("rt_mtd", f"RT MTD avg ({mon})", "—", "no full day yet"))
    if sp_avg is not None:
        tiles.append(("da_rt_mtd", f"DA − RT MTD avg ({mon})", f"{sp_avg:+.2f}", f"{len(sp_m)} days · + = DA above RT"))
    else:
        tiles.append(("da_rt_mtd", f"DA − RT MTD avg ({mon})", "—", "no full day yet"))
    if ld_avg is not None:
        j_hi, w_hi = max(ld_m, key=lambda p: p[1])
        tiles.append(("peak_mtd", f"Peak load MTD avg ({mon})", f"{ld_avg:.1f} GW", f"high {w_hi:.1f} GW ({dates[j_hi]:%m/%d})"))
    else:
        tiles.append(("peak_mtd", f"Peak load MTD avg ({mon})", "—", "no full day yet"))
    if summary_only:
        return {"tiles": {k: {"label": l, "value": v, "sub": s} for k, l, v, s in tiles}, "facts": facts}
    tiles = [t[1:] for t in tiles]

    # ---- figure
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig = plt.figure(figsize=(9.2, 9.6), dpi=220, facecolor="white")
    grid = fig.add_gridspec(6, 1, height_ratios=[0.62, 0.2, 1.9, 0.9, 0.2, 1.35], hspace=0.1,
                            left=0.085, right=0.975, top=0.905, bottom=0.09)
    kpi_ax = fig.add_subplot(grid[0])
    p_ax = fig.add_subplot(grid[2])
    s_ax = fig.add_subplot(grid[3], sharex=p_ax)
    l_ax = fig.add_subplot(grid[5], sharex=p_ax)
    header(fig, "ERCOT Power — LZ_HOUSTON",
           f"Daily average DA vs RT · DA−RT spread · daily peak load · {dates[0]:%m/%d}–{dates[-1]:%m/%d/%Y}", now_ct)
    kpi_strip(kpi_ax, tiles)

    def weekend(d: dt.date) -> bool:
        return d.weekday() >= 5

    for ax in (p_ax, s_ax, l_ax):
        style_axis(ax, dates, weekend)

    # Panel 1: prices; clip extreme RT spikes so normal days stay readable
    vals = sorted(v for v in da + rt if v is not None)
    p90 = vals[int(len(vals) * 0.9)] if vals else 0
    cap = max(p90 * 1.8, 40.0)
    clipped = max(vals) > cap if vals else False
    top = cap if clipped else (max(vals) if vals else 50)
    connected(p_ax, [min(v, cap) if v is not None else None for v in rt], color=ORANGE, lw=1.8,
              marker="o", markersize=3.0, zorder=4, label="RT avg (full days)")
    past_da = [v if not f else None for v, f in zip(da, is_future)]
    connected(p_ax, [min(v, cap) if v is not None else None for v in past_da], color=BLUE, lw=2,
              marker="o", markersize=3.0, zorder=5, label="DA avg")
    fut = [(i, v) for i, v in enumerate(da) if v is not None and is_future[i]]
    if fut:
        prev = [(i, v) for i, v in enumerate(past_da) if v is not None]
        xs = [p[0] for p in prev[-1:] + fut]
        ys = [min(p[1], cap) for p in prev[-1:] + fut]
        p_ax.plot(xs, ys, color=BLUE, lw=1.6, ls=(0, (3, 2)), zorder=5)
        p_ax.plot([p[0] for p in fut], [min(p[1], cap) for p in fut], lw=0, marker="o", markersize=4.2,
                  markerfacecolor="white", markeredgecolor=BLUE, markeredgewidth=1.4, zorder=6,
                  label="DA for tomorrow")
    low = min(vals) if vals else 0
    span = max(top - low, 10)
    p_ax.set_ylim(max(0, low - span * 0.15) if low >= 0 else low - span * 0.15, top + span * 0.18)
    if clipped:
        for i, v in enumerate(rt):
            if v is not None and v > cap:
                p_ax.text(i, cap + span * 0.02, f"▲ ${v:,.0f}", fontsize=7.6, color=ORANGE, ha="center", va="bottom")
    if da_pts:
        i, v = da_pts[-1]
        p_ax.text(i + 0.35, min(v, cap), f"{v:.1f}", fontsize=8.6, fontweight="bold", color=INK, va="center")
    if rt_pts:
        i, v = rt_pts[-1]
        if v <= cap:
            p_ax.text(i + 0.35, v, f"{v:.1f}", fontsize=8.2, color=INK, va="center")
    p_ax.set_ylabel("$/MWh", fontsize=9, color=INK_2)
    legend_above(p_ax, ncol=3)
    plt.setp(p_ax.get_xticklabels(), visible=False)
    month_labels(p_ax, dates)

    # Panel 2: DA − RT (diverging)
    sp = [v if v is not None else 0 for v in spread]
    lim = max([abs(v) for v in sp] + [3]) * 1.3
    s_cap = max(sorted(abs(v) for v in sp)[int(len(sp) * 0.9)] * 2.2, 5) if sp else 5
    lim = min(lim, s_cap * 1.3) * 1.25  # headroom so bar labels clear the corner notes
    s_ax.bar(range(n), [max(min(v, lim * 0.95), -lim * 0.95) for v in sp], width=0.7,
             color=[UP if v > 0 else DOWN for v in sp], zorder=3, linewidth=0)
    s_ax.set_ylim(-lim, lim)
    s_ax.axhline(0, color=MUTED, lw=0.9, zorder=2)
    s_ax.set_ylabel("DA − RT $/MWh\n(+ = DA above)", fontsize=8.6, color=INK_2)
    real = [(i, v) for i, v in enumerate(spread) if v is not None]
    if real:
        for i, v in {real[-1], max(real, key=lambda p: abs(p[1]))}:
            shown = max(min(v, lim * 0.95), -lim * 0.95)
            s_ax.text(i, shown + (lim * 0.06 if v >= 0 else -lim * 0.06), f"{v:+.1f}", ha="center",
                      va="bottom" if v >= 0 else "top", fontsize=7.8, color=INK, zorder=5)
    plt.setp(s_ax.get_xticklabels(), visible=False)

    # Panel 3: load (GW)
    connected(l_ax, load, color=BLUE, lw=2, marker="o", markersize=2.8, zorder=4, label="Peak load")
    connected(l_ax, net, color=BLUE_LIGHT, lw=2, marker="o", markersize=2.8, zorder=3,
              label="Peak net load (load − wind − solar)")
    lv = [v for v in load + net if v is not None]
    if lv:
        lo, hi = min(lv), max(lv)
        l_ax.set_ylim(lo - (hi - lo) * 0.15 - 1, hi + (hi - lo) * 0.25 + 1)
        if ld_pts:
            i, v = ld_pts[-1]
            l_ax.text(i + 0.35, v, f"{v:.1f}", fontsize=8.4, fontweight="bold", color=INK, va="center")
            j, w = max(ld_pts, key=lambda p: p[1])
            if j != i:
                l_ax.text(j, w + (hi - lo) * 0.05, f"{w:.1f}", fontsize=7.8, color=INK_2, ha="center", va="bottom")
    l_ax.set_ylabel("GW", fontsize=9, color=INK_2)
    legend_above(l_ax, ncol=2)
    date_ticks(l_ax, dates)

    fig.text(0.085, 0.025,
             "Prices = LZ_HOUSTON hourly settlement, simple daily average · RT and load shown for complete days only · "
             "Load = ERCOT system · Shaded = weekend",
             fontsize=7.4, color=INK_2)
    return finish(fig)
