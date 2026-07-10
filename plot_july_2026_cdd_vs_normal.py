import csv
import sys
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import open_meteo_actual_forecast_vs_normal_july_2026_update as weather_update

INPUT = weather_update.OUTPUT_AVG
OUTPUT_CSV = weather_update.OUTPUT_DIR / f"open_meteo_texas_july_2026_cdd_vs_normal_through_{weather_update.FORECAST_END}.csv"
OUTPUT_PNG = weather_update.OUTPUT_DIR / f"open_meteo_texas_july_2026_cdd_vs_normal_through_{weather_update.FORECAST_END}.png"
BASE_TEMP_F = 65.0
CDD_CAUTION = 20.0
CDD_WARNING = 23.0


def cdd(temp_mean_f):
    return round(max(0.0, temp_mean_f - BASE_TEMP_F), 3)


def load_rows():
    rows = []
    with INPUT.open(encoding="utf-8") as csv_file:
        for row in csv.DictReader(csv_file):
            actual_or_forecast_cdd = cdd(float(row["temp_mean_f"]))
            normal_cdd = cdd(float(row["normal_temp_mean_f"]))
            rows.append(
                {
                    "date": row["date"],
                    "data_type": row["data_type"],
                    "temp_mean_f": float(row["temp_mean_f"]),
                    "normal_temp_mean_f": float(row["normal_temp_mean_f"]),
                    "cdd": actual_or_forecast_cdd,
                    "normal_cdd": normal_cdd,
                    "cdd_departure": round(actual_or_forecast_cdd - normal_cdd, 3),
                    "precipitation_in": float(row["precipitation_in"]),
                    "normal_precipitation_in": float(row["normal_precipitation_in"]),
                }
            )
    return rows


def write_csv(rows):
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def plot(rows):
    dates = [datetime.strptime(row["date"], "%Y-%m-%d") for row in rows]
    labels = [f"{date.strftime('%b')} {date.day}" for date in dates]
    x = list(range(len(rows)))
    actual_x = [idx for idx, row in enumerate(rows) if row["data_type"] == "actual"]
    forecast_x = [idx for idx, row in enumerate(rows) if row["data_type"] == "forecast"]

    cdds = [row["cdd"] for row in rows]
    normal_cdds = [row["normal_cdd"] for row in rows]
    departures = [row["cdd_departure"] for row in rows]
    precip = [row["precipitation_in"] for row in rows]
    normal_precip = [row["normal_precipitation_in"] for row in rows]

    plt.rcParams.update({"font.size": 11, "axes.titlesize": 15, "axes.labelsize": 11, "legend.fontsize": 10})
    fig, (cdd_ax, precip_ax) = plt.subplots(
        2,
        1,
        figsize=(max(13.5, len(rows) * 0.78), 8.2),
        gridspec_kw={"height_ratios": [2.0, 1]},
    )
    fig.subplots_adjust(top=0.80, bottom=0.12, hspace=0.18)
    fig.suptitle(
        "Open-Meteo Texas 4-City Average: July 2026 CDD vs 1991-2020 Normal",
        y=0.91,
        fontsize=15,
    )

    cdd_ax.axvspan(-0.5, len(actual_x) - 0.5, color="#e0f2fe", alpha=0.55)
    cdd_ax.axvspan(len(actual_x) - 0.5, len(rows) - 0.5, color="#fff7ed", alpha=0.62)
    precip_ax.axvspan(-0.5, len(actual_x) - 0.5, color="#e0f2fe", alpha=0.55)
    precip_ax.axvspan(len(actual_x) - 0.5, len(rows) - 0.5, color="#fff7ed", alpha=0.62)

    cdd_top = max(cdds) + 2.8
    cdd_ax.axhspan(CDD_CAUTION, CDD_WARNING, color="#fef3c7", alpha=0.5, zorder=0)
    cdd_ax.axhspan(CDD_WARNING, cdd_top, color="#fee2e2", alpha=0.45, zorder=0)
    cdd_ax.axhline(CDD_CAUTION, color="#d97706", linestyle=":", linewidth=1.4)
    cdd_ax.axhline(CDD_WARNING, color="#dc2626", linestyle=":", linewidth=1.4)
    cdd_ax.text(
        len(rows) - 0.3,
        (CDD_CAUTION + CDD_WARNING) / 2,
        "Caution 20-23",
        ha="right",
        va="center",
        color="#92400e",
        fontsize=10,
        weight="bold",
    )
    cdd_ax.text(
        len(rows) - 0.3,
        CDD_WARNING + 0.45,
        "Warning 23+",
        ha="right",
        va="bottom",
        color="#991b1b",
        fontsize=10,
        weight="bold",
    )

    cdd_ax.plot(x, normal_cdds, marker="o", linewidth=2.0, color="#60a5fa", linestyle="--", label="Normal CDD")
    cdd_ax.plot(actual_x, [cdds[i] for i in actual_x], marker="o", linewidth=2.5, color="#0369a1", label="Actual CDD")
    cdd_ax.plot(forecast_x, [cdds[i] for i in forecast_x], marker="o", linewidth=2.5, color="#dc2626", label="Forecast CDD")

    for idx, dep in enumerate(departures):
        cdd_ax.annotate(
            f"{dep:+.1f}",
            (idx, cdds[idx]),
            textcoords="offset points",
            xytext=(0, 8),
            ha="center",
            fontsize=9,
            color="#1d4ed8" if rows[idx]["data_type"] == "actual" else "#dc2626",
        )

    cdd_ax.text((len(actual_x) - 1) / 2, max(cdds) + 1.4, "Actual", ha="center", color="#075985", fontsize=11, weight="bold")
    cdd_ax.text(len(actual_x) + (len(forecast_x) - 1) / 2, max(cdds) + 1.4, "Forecast", ha="center", color="#9a3412", fontsize=11, weight="bold")
    cdd_ax.set_ylim(top=cdd_top)
    cdd_ax.set_ylabel("CDD (base 65F)")
    cdd_ax.set_xticks(x, labels)
    cdd_ax.grid(axis="y", color="#d4d4d8", linewidth=0.8, alpha=0.8)
    cdd_ax.legend(ncols=3, loc="upper center", bbox_to_anchor=(0.5, 1.16), frameon=False)

    width = 0.36
    precip_colors = ["#0369a1" if row["data_type"] == "actual" else "#0f766e" for row in rows]
    precip_ax.bar([value - width / 2 for value in x], precip, width, color=precip_colors, label="Actual/Forecast Precip")
    precip_ax.bar([value + width / 2 for value in x], normal_precip, width, color="#99f6e4", edgecolor="#0f766e", label="Normal Precip")
    precip_ax.set_ylabel("Precipitation (in)")
    precip_ax.set_xticks(x, labels)
    precip_ax.grid(axis="y", color="#d4d4d8", linewidth=0.8, alpha=0.8)
    precip_ax.legend(ncols=2, loc="upper right", frameon=False)

    for axis in (cdd_ax, precip_ax):
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)

    total_cdd = round(sum(cdds), 1)
    total_normal_cdd = round(sum(normal_cdds), 1)
    fig.text(
        0.01,
        0.025,
        f"CDD base 65F. Period total: {total_cdd:.1f} vs normal {total_normal_cdd:.1f} ({total_cdd - total_normal_cdd:+.1f}). Cities: Houston, Dallas, Austin, San Antonio.",
        fontsize=9,
        color="#52525b",
    )

    OUTPUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_PNG, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    rows = load_rows()
    write_csv(rows)
    plot(rows)
    print(f"Wrote {OUTPUT_CSV}")
    print(f"Wrote {OUTPUT_PNG}")


if __name__ == "__main__":
    main()
