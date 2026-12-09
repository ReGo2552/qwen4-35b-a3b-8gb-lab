"""Скачивает сырые почасовые данные Open-Meteo по 4 городам Кузбасса (2023-2026) в app/data/raw/."""
import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "app" / "data" / "raw"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CITIES = [
    {"id": "kemerovo", "name_ru": "Кемерово", "lat": 55.3547, "lon": 86.0873, "elevation_m": 145},
    {"id": "novokuznetsk", "name_ru": "Новокузнецк", "lat": 53.7575, "lon": 87.1360, "elevation_m": 200},
    {"id": "prokopyevsk", "name_ru": "Прокопьевск", "lat": 53.8842, "lon": 86.7192, "elevation_m": 285},
    {"id": "belovo", "name_ru": "Белово", "lat": 54.4167, "lon": 86.2983, "elevation_m": 215},
]

RANGES = [
    ("2023-01-01", "2023-12-31"),
    ("2024-01-01", "2024-12-31"),
    ("2025-01-01", "2025-12-31"),
    ("2026-01-01", "2026-11-30"),
]

AQ_VARS = [
    "pm10",
    "pm2_5",
    "carbon_monoxide",
    "nitrogen_dioxide",
    "sulphur_dioxide",
    "ozone",
    "dust",
    "european_aqi",
]

WX_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "precipitation",
    "snowfall",
    "snow_depth",
    "surface_pressure",
    "cloud_cover",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "shortwave_radiation",
]


def fetch_json(url: str, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kuzbass-smog-lab/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            if attempt == retries - 1:
                raise
            wait = 2 * (attempt + 1)
            print(f"  retry {attempt + 1} after error: {exc} (wait {wait}s)")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def download_series(base_url: str, city: dict, vars_list: list[str], out_csv: Path) -> dict:
    cols = ["time"] + vars_list
    rows = []
    for start, end in RANGES:
        params = urllib.parse.urlencode(
            {
                "latitude": city["lat"],
                "longitude": city["lon"],
                "start_date": start,
                "end_date": end,
                "hourly": ",".join(vars_list),
                "timezone": "Asia/Novokuznetsk",
            }
        )
        url = f"{base_url}?{params}"
        data = fetch_json(url)
        hourly = data["hourly"]
        times = hourly["time"]
        for i in range(len(times)):
            rows.append([times[i]] + ["" if hourly[v][i] is None else hourly[v][i] for v in vars_list])
        time.sleep(0.35)

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)

    return {
        "file": out_csv.name,
        "rows": len(rows),
        "first_time": rows[0][0] if rows else None,
        "last_time": rows[-1][0] if rows else None,
        "non_null_primary": sum(1 for r in rows if r[1] != ""),
        "size_kb": round(out_csv.stat().st_size / 1024, 1),
    }


def main() -> None:
    meta = {
        "region": "Кемеровская область (Кузбасс)",
        "timezone": "Asia/Novokuznetsk (UTC+7)",
        "period": {"start": "2023-01-01", "end": "2026-11-30"},
        "sources": {
            "air_quality": "Open-Meteo Air Quality API (CAMS global atmospheric composition)",
            "weather": "Open-Meteo Historical Weather API (ERA5 reanalysis)",
        },
        "cities": [],
    }
    for city in CITIES:
        print(f"Downloading {city['id']}...")
        aq_info = download_series(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            city,
            AQ_VARS,
            OUT_DIR / f"{city['id']}_air_quality.csv",
        )
        wx_info = download_series(
            "https://archive-api.open-meteo.com/v1/archive",
            city,
            WX_VARS,
            OUT_DIR / f"{city['id']}_weather.csv",
        )
        meta["cities"].append({**city, "air_quality": aq_info, "weather": wx_info})

    (OUT_DIR / "cities.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Done:", OUT_DIR / "cities.json")


if __name__ == "__main__":
    main()
