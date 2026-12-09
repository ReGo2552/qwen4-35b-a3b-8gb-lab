"""Загрузка, склейка и аудит сырых почасовых данных Кузбасса."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
TIME_FMT = "%Y-%m-%dT%H:%M"

AIR_COLS = ["time", "pm10", "pm2_5", "carbon_monoxide", "nitrogen_dioxide",
            "sulphur_dioxide", "ozone", "dust", "european_aqi"]
WEATHER_COLS = ["time", "temperature_2m", "relative_humidity_2m", "dew_point_2m",
                "precipitation", "snowfall", "snow_depth", "surface_pressure",
                "cloud_cover", "wind_speed_10m", "wind_direction_10m",
                "wind_gusts_10m", "shortwave_radiation"]


def load_cities(raw_dir: Path = RAW_DIR):
    with open(raw_dir / "cities.json", encoding="utf-8") as f:
        meta = json.load(f)
    return meta, [c["id"] for c in meta["cities"]]


def load_city_merged(city_id: str, raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    air = pd.read_csv(raw_dir / f"{city_id}_air_quality.csv", parse_dates=["time"])
    weather = pd.read_csv(raw_dir / f"{city_id}_weather.csv", parse_dates=["time"])
    df = air.merge(weather, on="time", how="inner", validate="1:1")
    df = df.sort_values("time").reset_index(drop=True)
    return df


def audit_city(city_id: str, df: pd.DataFrame) -> dict:
    expected = pd.date_range(df["time"].iloc[0], df["time"].iloc[-1], freq="h")
    grid_ok = len(expected) == len(df) and df["time"].is_unique and \
        np.array_equal(df["time"].to_numpy(), expected.to_numpy())
    numeric = df.select_dtypes(include=[np.number])
    audit = {
        "city": city_id,
        "rows": int(len(df)),
        "first_time": df["time"].iloc[0].strftime(TIME_FMT),
        "last_time": df["time"].iloc[-1].strftime(TIME_FMT),
        "grid_continuous_hourly": bool(grid_ok),
        "duplicate_times": int(df["time"].duplicated().sum()),
        "nan_counts": {c: int(n) for c, n in numeric.isna().sum().items() if n > 0},
        "out_of_range": {
            "pm2_5_negative": int((df["pm2_5"] < 0).sum()),
            "pm10_below_pm2_5": int((df["pm10"] < df["pm2_5"]).sum()),
            "wind_negative": int((df["wind_speed_10m"] < 0).sum()),
            "humidity_out_of_0_100": int(((df["relative_humidity_2m"] < 0) |
                                          (df["relative_humidity_2m"] > 100)).sum()),
        },
        "pm2_5_max": float(df["pm2_5"].max()),
        "pm2_5_mean": round(float(df["pm2_5"].mean()), 3),
    }
    return audit


def quant_row(s: pd.Series) -> dict:
    return {
        "median": round(float(s.median()), 2),
        "p75": round(float(s.quantile(0.75)), 2),
        "p90": round(float(s.quantile(0.90)), 2),
        "p95": round(float(s.quantile(0.95)), 2),
        "max": round(float(s.max()), 2),
    }


def load_all(raw_dir: Path = RAW_DIR):
    """Возвращает ({city_id: df}, {city_id: audit}, порядок городов)."""
    meta, city_ids = load_cities(raw_dir)
    frames, audits = {}, {}
    for cid in city_ids:
        df = load_city_merged(cid, raw_dir)
        frames[cid] = df
        audits[cid] = audit_city(cid, df)
    return frames, audits, city_ids, meta