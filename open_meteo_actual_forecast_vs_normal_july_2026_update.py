import csv
import json
import os
import smtplib
import subprocess
import tempfile
import textwrap
import time
from collections import defaultdict
from datetime import datetime, date, timedelta
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import matplotlib.pyplot as plt


CITIES = [
    {"name": "Houston", "latitude": 29.7604, "longitude": -95.3698},
    {"name": "Dallas", "latitude": 32.7767, "longitude": -96.7970},
    {"name": "Austin", "latitude": 30.2672, "longitude": -97.7431},
    {"name": "San Antonio", "latitude": 29.4241, "longitude": -98.4936},
]

DAILY_FIELDS = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "precipitation_sum",
]

TODAY = date.today()
ACTUAL_START = "2026-07-01"
ACTUAL_END = (TODAY - timedelta(days=1)).strftime("%Y-%m-%d")
FORECAST_START = TODAY.strftime("%Y-%m-%d")
FORECAST_END = (TODAY + timedelta(days=15)).strftime("%Y-%m-%d")
NORMAL_START = "1991-01-01"
NORMAL_END = "2020-12-31"

RUN_DATE = date.today().strftime("%Y-%m-%d")
OUTPUT_ROOT = Path(os.getenv("WEATHER_OUTPUT_ROOT", "outputs"))
OUTPUT_DIR = OUTPUT_ROOT / RUN_DATE
OUTPUT_DETAIL = OUTPUT_DIR / f"open_meteo_texas_july_2026_actual_forecast_vs_normal_through_{FORECAST_END}.csv"
OUTPUT_AVG = OUTPUT_DIR / f"open_meteo_texas_july_2026_average_actual_forecast_vs_normal_through_{FORECAST_END}.csv"
OUTPUT_PNG = OUTPUT_DIR / f"open_meteo_texas_july_2026_actual_forecast_vs_normal_through_{FORECAST_END}.png"
OUTPUT_MARKER = OUTPUT_DIR / "weather_email_ready.txt"
OUTPUT_TRIGGER_MARKER = OUTPUT_ROOT / "markers" / f"weather_email_ready_{RUN_DATE}.txt"
EMAIL_RECIPIENT = "leo.noh@skens.com"


def request_json(base_url, params):
    url = f"{base_url}?{urlencode(params)}"
    request = Request(url, headers={"User-Agent": "open-meteo-july-2026-update/1.0"})
    delays = [10, 20, 40, 80, 120]

    for attempt in range(len(delays) + 1):
        try:
            with urlopen(request, timeout=120) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retryable = exc.code == 429 or 500 <= exc.code <= 599
            if not retryable or attempt == len(delays):
                raise

            retry_after = exc.headers.get("Retry-After")
            try:
                wait_seconds = int(retry_after) if retry_after else delays[attempt]
            except ValueError:
                wait_seconds = delays[attempt]

            print(
                f"Open-Meteo returned HTTP {exc.code}; retrying in {wait_seconds} seconds "
                f"({attempt + 1}/{len(delays)})..."
            )
            time.sleep(wait_seconds)
        except URLError:
            if attempt == len(delays):
                raise
            wait_seconds = delays[attempt]
            print(
                f"Open-Meteo request failed; retrying in {wait_seconds} seconds "
                f"({attempt + 1}/{len(delays)})..."
            )
            time.sleep(wait_seconds)

    raise RuntimeError("Open-Meteo request failed after retries.")


def location_params():
    return {
        "latitude": ",".join(str(city["latitude"]) for city in CITIES),
        "longitude": ",".join(str(city["longitude"]) for city in CITIES),
        "daily": ",".join(DAILY_FIELDS),
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "timezone": "America/Chicago",
    }


def fetch_period(base_url, start_date, end_date):
    params = location_params()
    params.update({"start_date": start_date, "end_date": end_date})
    return request_json(base_url, params)


def as_list(payload):
    return payload if isinstance(payload, list) else [payload]


def mean(values):
    valid = [value for value in values if value is not None]
    return round(sum(valid) / len(valid), 3) if valid else None


def dated_city_rows(payload, data_type):
    rows = []
    for city, result in zip(CITIES, as_list(payload)):
        daily = result["daily"]
        for index, date in enumerate(daily["time"]):
            rows.append(
                {
                    "city": city["name"],
                    "date": date,
                    "date_mm_dd": date[5:],
                    "data_type": data_type,
                    "temp_max_f": daily["temperature_2m_max"][index],
                    "temp_min_f": daily["temperature_2m_min"][index],
                    "temp_mean_f": daily["temperature_2m_mean"][index],
                    "precipitation_in": daily["precipitation_sum"][index],
                }
            )
    return rows


def normal_lookup(payload):
    target_mm_dd = set()
    current = date.fromisoformat(ACTUAL_START)
    end = date.fromisoformat(FORECAST_END)
    while current <= end:
        target_mm_dd.add(current.strftime("%m-%d"))
        current += timedelta(days=1)
    lookup = {}

    for city, result in zip(CITIES, as_list(payload)):
        buckets = defaultdict(lambda: defaultdict(list))
        daily = result["daily"]
        for index, row_date in enumerate(daily["time"]):
            mm_dd = row_date[5:]
            if mm_dd not in target_mm_dd:
                continue
            buckets[mm_dd]["temp_max"].append(daily["temperature_2m_max"][index])
            buckets[mm_dd]["temp_min"].append(daily["temperature_2m_min"][index])
            buckets[mm_dd]["temp_mean"].append(daily["temperature_2m_mean"][index])
            buckets[mm_dd]["precipitation"].append(daily["precipitation_sum"][index])

        for mm_dd, values in buckets.items():
            lookup[(city["name"], mm_dd)] = {
                "normal_temp_max_f": mean(values["temp_max"]),
                "normal_temp_min_f": mean(values["temp_min"]),
                "normal_temp_mean_f": mean(values["temp_mean"]),
                "normal_precipitation_in": mean(values["precipitation"]),
                "normal_years_count": len(values["temp_mean"]),
            }
    return lookup


def joined_city_rows(actual_rows, forecast_rows, normals):
    rows = []
    for row in actual_rows + forecast_rows:
        normal = normals[(row["city"], row["date_mm_dd"])]
        joined = {**row, **normal}
        joined["temp_max_departure_f"] = round(joined["temp_max_f"] - joined["normal_temp_max_f"], 3)
        joined["temp_min_departure_f"] = round(joined["temp_min_f"] - joined["normal_temp_min_f"], 3)
        joined["temp_mean_departure_f"] = round(joined["temp_mean_f"] - joined["normal_temp_mean_f"], 3)
        joined["precipitation_departure_in"] = round(joined["precipitation_in"] - joined["normal_precipitation_in"], 3)
        rows.append(joined)
    return sorted(rows, key=lambda item: (item["date"], item["city"]))


def average_rows(city_rows):
    rows_by_date = defaultdict(list)
    for row in city_rows:
        rows_by_date[row["date"]].append(row)

    averages = []
    for date in sorted(rows_by_date):
        rows = rows_by_date[date]
        averages.append(
            {
                "region": "Texas 4-city average",
                "date": date,
                "data_type": rows[0]["data_type"],
                "temp_max_f": mean([row["temp_max_f"] for row in rows]),
                "normal_temp_max_f": mean([row["normal_temp_max_f"] for row in rows]),
                "temp_max_departure_f": mean([row["temp_max_departure_f"] for row in rows]),
                "temp_mean_f": mean([row["temp_mean_f"] for row in rows]),
                "normal_temp_mean_f": mean([row["normal_temp_mean_f"] for row in rows]),
                "temp_mean_departure_f": mean([row["temp_mean_departure_f"] for row in rows]),
                "precipitation_in": mean([row["precipitation_in"] for row in rows]),
                "normal_precipitation_in": mean([row["normal_precipitation_in"] for row in rows]),
                "precipitation_departure_in": mean([row["precipitation_departure_in"] for row in rows]),
            }
        )
    return averages


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_marker():
    marker_text = (
        "\n".join(
            [
                f"run_date={RUN_DATE}",
                f"folder={RUN_DATE}",
                f"png={OUTPUT_PNG.name}",
                f"average_csv={OUTPUT_AVG.name}",
                f"detail_csv={OUTPUT_DETAIL.name}",
                f"recipient={EMAIL_RECIPIENT}",
                f"subject=Texas weather forecast {RUN_DATE}",
            ]
        )
        + "\n"
    )
    OUTPUT_MARKER.write_text(
        marker_text,
        encoding="utf-8",
    )
    OUTPUT_TRIGGER_MARKER.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_TRIGGER_MARKER.write_text(
        marker_text,
        encoding="utf-8",
    )


def plot_graph(avg_rows):
    dates = [datetime.strptime(row["date"], "%Y-%m-%d") for row in avg_rows]
    labels = [f"{date.strftime('%b')} {date.day}" for date in dates]
    x = list(range(len(avg_rows)))
    actual_x = [idx for idx, row in enumerate(avg_rows) if row["data_type"] == "actual"]
    forecast_x = [idx for idx, row in enumerate(avg_rows) if row["data_type"] == "forecast"]

    temp_mean = [row["temp_mean_f"] for row in avg_rows]
    normal_temp_mean = [row["normal_temp_mean_f"] for row in avg_rows]
    temp_max = [row["temp_max_f"] for row in avg_rows]
    normal_temp_max = [row["normal_temp_max_f"] for row in avg_rows]
    precip = [row["precipitation_in"] for row in avg_rows]
    normal_precip = [row["normal_precipitation_in"] for row in avg_rows]

    plt.rcParams.update({"font.size": 11, "axes.titlesize": 15, "axes.labelsize": 11, "legend.fontsize": 10})
    fig, (temp_ax, precip_ax) = plt.subplots(
        2,
        1,
        figsize=(max(12.5, len(avg_rows) * 0.78), 8.3),
        gridspec_kw={"height_ratios": [2.1, 1]},
    )
    fig.subplots_adjust(top=0.78, bottom=0.12, hspace=0.16)
    fig.suptitle(
        "Open-Meteo Texas 4-City Average: July 2026 Updated Actual + Forecast vs 1991-2020 Normal",
        y=0.91,
        fontsize=15,
    )

    temp_ax.axvspan(-0.5, len(actual_x) - 0.5, color="#e0f2fe", alpha=0.55)
    temp_ax.axvspan(len(actual_x) - 0.5, len(avg_rows) - 0.5, color="#fff7ed", alpha=0.62)
    precip_ax.axvspan(-0.5, len(actual_x) - 0.5, color="#e0f2fe", alpha=0.55)
    precip_ax.axvspan(len(actual_x) - 0.5, len(avg_rows) - 0.5, color="#fff7ed", alpha=0.62)

    temp_ax.plot(x, normal_temp_max, marker="o", linewidth=2.0, color="#fb923c", linestyle="--", label="Normal Max")
    temp_ax.plot(x, normal_temp_mean, marker="s", linewidth=2.0, color="#60a5fa", linestyle="--", label="Normal Mean")
    temp_ax.plot(actual_x, [temp_max[i] for i in actual_x], marker="o", linewidth=2.5, color="#b45309", label="Actual Max")
    temp_ax.plot(forecast_x, [temp_max[i] for i in forecast_x], marker="o", linewidth=2.5, color="#dc2626", label="Forecast Max")
    temp_ax.plot(actual_x, [temp_mean[i] for i in actual_x], marker="s", linewidth=2.5, color="#0369a1", label="Actual Mean")
    temp_ax.plot(forecast_x, [temp_mean[i] for i in forecast_x], marker="s", linewidth=2.5, color="#2563eb", label="Forecast Mean")

    for idx, row in enumerate(avg_rows):
        temp_ax.annotate(
            f"{row['temp_mean_departure_f']:+.1f}F",
            (idx, row["temp_mean_f"]),
            textcoords="offset points",
            xytext=(0, 8),
            ha="center",
            fontsize=9,
            color="#1d4ed8",
        )
        temp_ax.annotate(
            f"{row['temp_max_departure_f']:+.1f}F",
            (idx, row["temp_max_f"]),
            textcoords="offset points",
            xytext=(0, 8),
            ha="center",
            fontsize=9,
            color="#b45309" if row["data_type"] == "actual" else "#dc2626",
        )

    temp_ax.set_ylim(top=max(temp_max) + 4.1)
    label_y = max(temp_max) + 2.0
    temp_ax.text((len(actual_x) - 1) / 2, label_y, "Actual", ha="center", color="#075985", fontsize=11, weight="bold")
    temp_ax.text(len(actual_x) + (len(forecast_x) - 1) / 2, label_y, "Forecast", ha="center", color="#9a3412", fontsize=11, weight="bold")
    temp_ax.set_ylabel("Temperature (F)")
    temp_ax.set_xticks(x, labels)
    temp_ax.grid(axis="y", color="#d4d4d8", linewidth=0.8, alpha=0.8)
    handles, legend_labels = temp_ax.get_legend_handles_labels()
    fig.legend(handles, legend_labels, ncols=3, loc="upper center", bbox_to_anchor=(0.5, 0.985), frameon=False)

    width = 0.36
    precip_colors = ["#0369a1" if row["data_type"] == "actual" else "#0f766e" for row in avg_rows]
    precip_ax.bar([value - width / 2 for value in x], precip, width, color=precip_colors, label="Actual/Forecast Precip")
    precip_ax.bar([value + width / 2 for value in x], normal_precip, width, color="#99f6e4", edgecolor="#0f766e", label="Normal Precip")
    precip_ax.set_ylabel("Precipitation (in)")
    precip_ax.set_xticks(x, labels)
    precip_ax.grid(axis="y", color="#d4d4d8", linewidth=0.8, alpha=0.8)
    precip_ax.legend(ncols=2, loc="upper right", frameon=False)

    for axis in (temp_ax, precip_ax):
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)

    fig.text(
        0.01,
        0.025,
        "Cities: Houston, Dallas, Austin, San Antonio. Normal calculated from Open-Meteo historical daily data, 1991-2020.",
        fontsize=9,
        color="#52525b",
    )
    OUTPUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_PNG, dpi=180, facecolor="white")
    plt.close(fig)


def send_email(avg_rows):
    gmail_user = os.getenv("GMAIL_USER")
    gmail_app_password = os.getenv("GMAIL_APP_PASSWORD")
    if not gmail_user or not gmail_app_password:
        print("Email not sent: set GMAIL_USER and GMAIL_APP_PASSWORD environment variables.")
        return

    subject = f"Texas weather forecast {RUN_DATE}"
    png_cid = make_msgid(domain="texas-weather.local")
    cid_value = png_cid[1:-1]

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = gmail_user
    msg["To"] = EMAIL_RECIPIENT

    latest = avg_rows[-1]
    html_body = f"""
    <html>
      <body>
        <p>Texas weather forecast update as of {RUN_DATE}</p>
        <p>
          Actual: {ACTUAL_START} to {ACTUAL_END}<br>
          Forecast: {FORECAST_START} to {FORECAST_END}<br>
          Normal: Open-Meteo historical average, 1991-2020
        </p>
        <p>
          Latest date shown: {latest["date"]}<br>
          Mean temperature departure: {latest["temp_mean_departure_f"]:+.1f}F<br>
          Precipitation departure: {latest["precipitation_departure_in"]:+.3f} in
        </p>
        <img src="cid:{cid_value}" alt="Texas weather forecast chart" style="max-width:100%; height:auto;">
      </body>
    </html>
    """
    msg.set_content(
        f"Texas weather forecast update as of {RUN_DATE}\n"
        f"Actual: {ACTUAL_START} to {ACTUAL_END}\n"
        f"Forecast: {FORECAST_START} to {FORECAST_END}\n"
        f"Normal: Open-Meteo historical average, 1991-2020\n"
        "PNG chart is embedded in the HTML body. CSV files are attached.\n"
    )
    msg.add_alternative(html_body, subtype="html")

    html_part = msg.get_payload()[1]
    with OUTPUT_PNG.open("rb") as image_file:
        html_part.add_related(image_file.read(), maintype="image", subtype="png", cid=png_cid)

    for csv_path in (OUTPUT_AVG, OUTPUT_DETAIL):
        with csv_path.open("rb") as csv_file:
            msg.add_attachment(
                csv_file.read(),
                maintype="text",
                subtype="csv",
                filename=csv_path.name,
            )

    with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
        smtp.starttls()
        smtp.login(gmail_user, gmail_app_password)
        smtp.send_message(msg)
    print(f"Sent email to {EMAIL_RECIPIENT}")


def send_outlook_email(avg_rows):
    subject = f"Texas weather forecast {RUN_DATE}"
    latest = avg_rows[-1]
    image_cid = "texas-weather-chart"
    body_html = f"""
<html>
  <body>
    <p>Texas weather forecast update as of {RUN_DATE}</p>
    <p>
      Actual: {ACTUAL_START} to {ACTUAL_END}<br>
      Forecast: {FORECAST_START} to {FORECAST_END}<br>
      Normal: Open-Meteo historical average, 1991-2020
    </p>
    <p>
      Latest date shown: {latest["date"]}<br>
      Mean temperature departure: {latest["temp_mean_departure_f"]:+.1f}F<br>
      Precipitation departure: {latest["precipitation_departure_in"]:+.3f} in
    </p>
    <p><img src="cid:{image_cid}" style="max-width:100%; height:auto;"></p>
  </body>
</html>
"""
    ps_script = f"""
$ErrorActionPreference = "Stop"
$outlook = New-Object -ComObject Outlook.Application
$mail = $outlook.CreateItem(0)
$mail.To = "{EMAIL_RECIPIENT}"
$mail.Subject = "{subject}"
$mail.HTMLBody = @'
{body_html}
'@
$imageAttachment = $mail.Attachments.Add("{OUTPUT_PNG.resolve()}")
$propertyAccessor = $imageAttachment.PropertyAccessor
$propertyAccessor.SetProperty("http://schemas.microsoft.com/mapi/proptag/0x3712001F", "{image_cid}")
$mail.Attachments.Add("{OUTPUT_AVG.resolve()}")
$mail.Attachments.Add("{OUTPUT_DETAIL.resolve()}")
$mail.Send()
"""
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as script_file:
        script_file.write(ps_script)
        script_path = script_file.name

    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                script_path,
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            message = textwrap.dedent(
                f"""
                Outlook email failed.

                PowerShell stdout:
                {result.stdout}

                PowerShell stderr:
                {result.stderr}
                """
            ).strip()
            raise RuntimeError(message)
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass

    print(f"Sent Outlook email to {EMAIL_RECIPIENT}")


def main():
    actual = fetch_period("https://archive-api.open-meteo.com/v1/archive", ACTUAL_START, ACTUAL_END)
    forecast = fetch_period("https://api.open-meteo.com/v1/forecast", FORECAST_START, FORECAST_END)
    history = fetch_period("https://archive-api.open-meteo.com/v1/archive", NORMAL_START, NORMAL_END)
    city_rows = joined_city_rows(
        dated_city_rows(actual, "actual"),
        dated_city_rows(forecast, "forecast"),
        normal_lookup(history),
    )
    avg_rows = average_rows(city_rows)
    write_csv(OUTPUT_DETAIL, city_rows)
    write_csv(OUTPUT_AVG, avg_rows)
    plot_graph(avg_rows)
    write_marker()
    print(f"Wrote {len(city_rows)} city rows to {OUTPUT_DETAIL}")
    print(f"Wrote {len(avg_rows)} average rows to {OUTPUT_AVG}")
    print(f"Wrote graph to {OUTPUT_PNG}")
    print(f"Wrote marker to {OUTPUT_MARKER}")
    if os.getenv("SEND_GMAIL", "").lower() in {"1", "true", "yes"}:
        send_email(avg_rows)
    if os.getenv("SEND_OUTLOOK", "").lower() in {"1", "true", "yes"}:
        send_outlook_email(avg_rows)
    for row in avg_rows:
        print(row)


if __name__ == "__main__":
    main()
