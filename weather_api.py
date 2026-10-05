from datetime import datetime
from io import BytesIO
from typing import Any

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
