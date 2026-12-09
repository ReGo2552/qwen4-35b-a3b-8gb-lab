"""Признаки LightGBM: строго из момента t и прошлого, внутри каждого города."""
import numpy as np
import pandas as pd

FEATURE_NAMES = [
    "pm2_5", "pm2_5_lag1h", "pm2_5_lag3h", "pm2_5_lag6h", "pm2_5_lag12h",
    "pm2_5_lag24h", "pm2_5_mean6h", "pm2_5_mean24h", "pm2_5_max6h",
    "pm2_5_max24h", "pm2_5_std6h", "pm2_5_std24h", "pm2_5_delta3h",
    "pm2_5_delta24h", "pm25_over_pm10", "pm10", "temperature_2m",
    "temperature_lag6h", "relative_humidity_2m", "dew_point_2m",
    "dew_point_spread", "surface_pressure", "pressure_delta_6h",
    "wind_speed_10m", "wind_u", "wind_v", "wind_gusts_10m", "cloud_cover",
    "precipitation", "snow_depth", "shortwave_radiation", "calm_flag",
    "hour_sin", "hour_cos", "month_sin", "month_cos", "is_heating_season",
    "city_id",
]

PM_LAGS = [1, 3, 6, 12, 24]
CITY_ORDER = ["kemerovo", "novokuznetsk", "prokopyevsk", "belovo"]


def build_features(df: pd.DataFrame, city_id: str) -> pd.DataFrame:
    """df — отсортированная таблица одного города; лаги/окна только по прошлому."""
    pm = df["pm2_5"]
    out = pd.DataFrame(index=df.index)
    out["pm2_5"] = pm
    for h in PM_LAGS:
        out[f"pm2_5_lag{h}h"] = pm.shift(h)
    past = pm.shift(1)  # окна исключают текущий час
    for w in (6, 24):
        r = past.rolling(w, min_periods=w)
        out[f"pm2_5_mean{w}h"] = r.mean()
        out[f"pm2_5_max{w}h"] = r.max()
        out[f"pm2_5_std{w}h"] = r.std()
    out["pm2_5_delta3h"] = pm - pm.shift(3)
    out["pm2_5_delta24h"] = pm - pm.shift(24)
    out["pm25_over_pm10"] = pm / (df["pm10"] + 1e-3)
    out["pm10"] = df["pm10"]
    out["temperature_2m"] = df["temperature_2m"]
    out["temperature_lag6h"] = df["temperature_2m"].shift(6)
    out["relative_humidity_2m"] = df["relative_humidity_2m"]
    out["dew_point_2m"] = df["dew_point_2m"]
    out["dew_point_spread"] = df["temperature_2m"] - df["dew_point_2m"]
    out["surface_pressure"] = df["surface_pressure"]
    out["pressure_delta_6h"] = df["surface_pressure"] - df["surface_pressure"].shift(6)
    speed = df["wind_speed_10m"]
    dir_rad = np.deg2rad(df["wind_direction_10m"])
    out["wind_speed_10m"] = speed
    out["wind_u"] = -speed * np.sin(dir_rad)
    out["wind_v"] = -speed * np.cos(dir_rad)
    out["wind_gusts_10m"] = df["wind_gusts_10m"]
    out["cloud_cover"] = df["cloud_cover"]
    out["precipitation"] = df["precipitation"]
    out["snow_depth"] = df["snow_depth"]
    out["shortwave_radiation"] = df["shortwave_radiation"]
    out["calm_flag"] = (speed < 2.0).astype(float)
    hour = df["time"].dt.hour
    month = df["time"].dt.month
    out["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    out["month_sin"] = np.sin(2 * np.pi * month / 12.0)
    out["month_cos"] = np.cos(2 * np.pi * month / 12.0)
    out["is_heating_season"] = month.isin([10, 11, 12, 1, 2, 3, 4]).astype(float)
    out["city_id"] = float(CITY_ORDER.index(city_id))
    out = out[FEATURE_NAMES]
    out.insert(0, "time", df["time"].values)
    out.insert(1, "city", city_id)
    return out


def add_target(df: pd.DataFrame, horizon_h: int, name: str) -> pd.DataFrame:
    df = df.copy()
    df[name] = df["pm2_5"].shift(-horizon_h)
    return df


SPLIT_BOUNDS = {
    "train": ("2023-01-01", "2024-12-31 23:00"),
    "val": ("2025-01-01", "2025-12-31 23:00"),
    "test": ("2026-01-01", "2026-11-30 23:00"),
}


def segment_of(t: pd.Timestamp) -> str:
    for name, (lo, hi) in SPLIT_BOUNDS.items():
        if pd.Timestamp(lo) <= t <= pd.Timestamp(hi):
            return name
    return "none"


def build_dataset(frames: dict) -> pd.DataFrame:
    """Склейка признаков по городам + таргеты + строгие сегменты без пересечений."""
    parts = []
    for cid, df in frames.items():
        f = build_features(df, cid)
        for h in (6, 24):
            f = add_target(f, h, f"pm2_5_plus{h}h")
        parts.append(f)
    ds = pd.concat(parts, ignore_index=True)
    ds = ds.dropna(subset=FEATURE_NAMES + ["pm2_5_plus6h", "pm2_5_plus24h"])
    ds["segment"] = ds["time"].map(segment_of)
    # строка остаётся в сегменте, только если момент таргета +24ч не вышел за его границы
    keep = np.ones(len(ds), dtype=bool)
    for h in (6, 24):
        tgt_seg = ds["time"].add(pd.Timedelta(hours=h)).map(segment_of)
        keep &= (tgt_seg == ds["segment"]) | (ds["segment"] == "none")
    ds = ds[keep & (ds["segment"] != "none")].reset_index(drop=True)
    return ds