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


def cdd_from_mean(value: Any) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(max(number - 65, 0), 1)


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


def build_chart_png(rows: list[dict[str, Any]]) -> bytes:
    selected = selected_average_rows(rows)
    if not selected:
        raise ValueError("No Texas average rows found. Expected region 'Texas 4-city average'.")

    labels = [row_date(row)[5:] if len(row_date(row)) >= 10 else row_date(row) for row in selected]
    cdd_values = [get_cdd(row) for row in selected]
    normal_cdd = [get_normal_cdd(row) for row in selected]
    actual_cdd = [
        value if str(row.get("data_type", "")).lower() == "actual" else None
        for row, value in zip(selected, cdd_values)
    ]
    forecast_cdd = [
        value if str(row.get("data_type", "")).lower() == "forecast" else None
        for row, value in zip(selected, cdd_values)
    ]
    departures = [
        round1(cdd - normal)
        if cdd is not None and normal is not None
        else None
        for cdd, normal in zip(cdd_values, normal_cdd)
    ]

    x = list(range(len(labels)))
    fig, ax = plt.subplots(figsize=(17, 8.5), dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    all_cdd = [v for v in cdd_values + normal_cdd if v is not None]
    y_max = max(30, max(all_cdd + [23]) + 3)

    ax.axhspan(20, 23, color="#facc15", alpha=0.16, label="Caution 20-23 CDD")
    ax.axhspan(23, y_max, color="#ef4444", alpha=0.10, label="Warning 23+ CDD")

    def nan_series(values: list[float | None]) -> list[float]:
        return [float("nan") if value is None else value for value in values]

    ax.plot(
        x,
        nan_series(actual_cdd),
        color="#2563eb",
        linewidth=3.2,
        marker="o",
        markersize=5.2,
        label="Actual CDD",
        zorder=6,
    )
    ax.plot(
        x,
        nan_series(forecast_cdd),
        color="#dc2626",
        linewidth=3.2,
        linestyle="--",
        marker="o",
        markersize=5.2,
        label="Forecast CDD",
        zorder=6,
    )
    ax.plot(
        x,
        nan_series(normal_cdd),
        color="#4b5563",
        linewidth=2.4,
        linestyle=":",
        marker="o",
        markersize=4.2,
        label="Normal CDD",
        zorder=5,
    )

    for index, value in enumerate(cdd_values):
        if value is None:
            continue
        color = "#2563eb" if actual_cdd[index] is not None else "#dc2626"
        ax.text(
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
            ax.text(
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
    ax.set_title(
        f"Texas 4-City Average CDD vs Normal ({first_date} to {last_date})\nGenerated {run_date}",
        fontsize=17,
        fontweight="bold",
        pad=20,
    )
    ax.set_ylabel("CDD, base 65F", fontsize=11)
    ax.set_ylim(0, y_max)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=9)
    ax.tick_params(axis="y", labelsize=9)
    ax.grid(axis="y", linestyle="--", alpha=0.28)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    handles, names = ax.get_legend_handles_labels()
    unique = dict(zip(names, handles))
    ax.legend(
        unique.values(),
        unique.keys(),
        loc="upper center",
        bbox_to_anchor=(0.5, -0.16),
        ncol=5,
        frameon=False,
        fontsize=9,
    )

    note = "CDD level: Caution = 20 to 23, Warning = 23+"
    fig.text(0.5, 0.02, note, ha="center", fontsize=9, color="#4b5563")
    fig.subplots_adjust(left=0.07, right=0.98, top=0.86, bottom=0.26)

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


@app.post("/create-cdd-chart")
async def create_cdd_chart(request: Request):
    try:
        payload = await request.json()
        rows = normalize_rows(payload)
        chart_png = build_chart_png(rows)
    except Exception as exc:
        return JSONResponse(
            status_code=400,
            content={
                "status": "failed",
                "message": str(exc),
            },
        )

    filename = f"texas_cdd_chart_{datetime.now().strftime('%Y%m%d')}.png"
    return Response(
        content=chart_png,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
