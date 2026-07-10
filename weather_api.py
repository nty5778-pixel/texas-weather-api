from fastapi import FastAPI
from fastapi.responses import JSONResponse, FileResponse
from pathlib import Path
from datetime import date
import subprocess
import sys

app = FastAPI()

BASE_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = BASE_DIR / "open_meteo_actual_forecast_vs_normal_july_2026_update.py"
OUTPUT_DIR = BASE_DIR / "outputs"


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "message": "Texas weather API is running",
    }


@app.post("/run-weather-report")
def run_weather_report():
    OUTPUT_DIR.mkdir(exist_ok=True)

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH)],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=600,
    )

    if result.returncode != 0:
        return JSONResponse(
            status_code=500,
            content={
                "status": "failed",
                "stdout": result.stdout,
                "stderr": result.stderr,
            },
        )

    today = date.today().isoformat()
    output_dir = OUTPUT_DIR / today

    png_files = sorted(output_dir.glob("*.png"))
    csv_files = sorted(output_dir.glob("*.csv"))

    return {
        "status": "success",
        "output_date": today,
        "png_files": [
            {
                "name": p.name,
                "download_url": f"/download/{today}/{p.name}",
            }
            for p in png_files
        ],
        "csv_files": [
            {
                "name": p.name,
                "download_url": f"/download/{today}/{p.name}",
            }
            for p in csv_files
        ],
    }


@app.get("/download/{output_date}/{filename}")
def download_file(output_date: str, filename: str):
    file_path = OUTPUT_DIR / output_date / filename

    if not file_path.exists():
        return JSONResponse(
            status_code=404,
            content={
                "status": "not_found",
                "file": str(file_path),
            },
        )

    return FileResponse(path=file_path, filename=filename)