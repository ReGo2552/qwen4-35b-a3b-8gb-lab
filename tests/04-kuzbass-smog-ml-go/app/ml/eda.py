"""EDA-агрегаты: сводки городов, сезонность, суточный ход, роза ветров, эпизоды."""
import numpy as np
import pandas as pd

ROSE_LABELS = ["С", "ССВ", "СВ", "ВСВ", "В", "ВЮВ", "ЮВ", "ЮЮВ",
               "Ю", "ЮЮЗ", "ЮЗ", "ЗЮЗ", "З", "ЗСЗ", "СЗ", "ССЗ"]
EPISODE_THRESHOLD = 35.0
CALM_SPEED = 1.5


def city_summary(df: pd.DataFrame) -> dict:
    pm = df["pm2_5"]
    return {
        "rows": int(len(df)),
        "pm2_5_median": round(float(pm.median()), 2),
        "pm2_5_p75": round(float(pm.quantile(0.75)), 2),
        "pm2_5_p90": round(float(pm.quantile(0.90)), 2),
        "pm2_5_p95": round(float(pm.quantile(0.95)), 2),
        "pm2_5_max": round(float(pm.max()), 2),
        "share_hours_pm25_ge_25": round(float((pm >= 25.0).mean()), 4),
        "hours_pm25_ge_35": int((pm >= 35.0).sum()),
        "mean_temp": round(float(df["temperature_2m"].mean()), 2),
        "temp_min": round(float(df["temperature_2m"].min()), 1),
        "mean_wind": round(float(df["wind_speed_10m"].mean()), 2),
    }


def seasonality(df: pd.DataFrame) -> dict:
    m = df.assign(month=df["time"].dt.month).groupby("month")
    return {
        "months": list(range(1, 13)),
        "pm2_5_mean": [round(float(x), 2) for x in m["pm2_5"].mean()],
        "pm2_5_p90": [round(float(x), 2) for x in m["pm2_5"].quantile(0.90)],
        "temp_mean": [round(float(x), 1) for x in m["temperature_2m"].mean()],
    }


def diurnal(df: pd.DataFrame) -> dict:
    h = df.assign(hour=df["time"].dt.hour).groupby("hour")
    return {
        "hours": list(range(24)),
        "pm2_5_mean": [round(float(x), 2) for x in h["pm2_5"].mean()],
        "pm2_5_p90": [round(float(x), 2) for x in h["pm2_5"].quantile(0.90)],
    }


def wind_rose(df: pd.DataFrame) -> dict:
    speed = df["wind_speed_10m"]
    sector = np.floor(((df["wind_direction_10m"] + 11.25) % 360.0) / 22.5).astype(int)
    calm = speed < CALM_SPEED
    sectors, calm_stats = [], {"mean_pm2_5": None, "p90_pm2_5": None,
                               "mean_wind": None, "hours": int(calm.sum())}
    for i, label in enumerate(ROSE_LABELS):
        mask = (sector == i) & ~calm
        sub = df[mask]
        sectors.append({
            "label": label,
            "hours": int(mask.sum()),
            "mean_pm2_5": round(float(sub["pm2_5"].mean()), 2) if len(sub) else 0.0,
            "p90_pm2_5": round(float(sub["pm2_5"].quantile(0.90)), 2) if len(sub) else 0.0,
            "mean_wind": round(float(speed[mask].mean()), 2) if len(sub) else 0.0,
        })
    cdf = df[calm]
    if len(cdf):
        calm_stats["mean_pm2_5"] = round(float(cdf["pm2_5"].mean()), 2)
        calm_stats["p90_pm2_5"] = round(float(cdf["pm2_5"].quantile(0.90)), 2)
        calm_stats["mean_wind"] = round(float(cdf["wind_speed_10m"].mean()), 2)
    return {"sectors": sectors, "calm": calm_stats, "calm_speed_threshold": CALM_SPEED}


def top_episodes(df: pd.DataFrame, limit: int = 10) -> list:
    """Топ эпизодов pm2_5 >= 35; соседние часы с разрывом <= 24ч объединяются."""
    smog = df["pm2_5"] >= EPISODE_THRESHOLD
    idx = np.flatnonzero(smog.values)
    episodes = []
    for i in idx:
        if episodes and i - episodes[-1][-1] <= 24:
            episodes[-1].append(i)
        else:
            episodes.append([i])
    scored = []
    for ep in episodes:
        sub = df.iloc[ep]
        peak_i = sub["pm2_5"].idxmax()
        row = df.loc[peak_i]
        scored.append({
            "start": df.iloc[ep[0]]["time"].strftime("%Y-%m-%d %H:%M"),
            "end": df.iloc[ep[-1]]["time"].strftime("%Y-%m-%d %H:%M"),
            "hours": len(ep),
            "peak_time": row["time"].strftime("%Y-%m-%d %H:%M"),
            "pm2_5_peak": round(float(row["pm2_5"]), 1),
            "temperature_c": round(float(row["temperature_2m"]), 1),
            "wind_speed_ms": round(float(row["wind_speed_10m"]), 1),
            "wind_dir": round(float(row["wind_direction_10m"])),
            "pressure_hpa": round(float(row["surface_pressure"]), 1),
        })
    scored.sort(key=lambda e: e["pm2_5_peak"], reverse=True)
    return scored[:limit]


def build_eda(frames: dict, city_ids: list, names: dict) -> dict:
    eda = {"cities": {}, "episode_threshold_pm2_5": EPISODE_THRESHOLD}
    for cid in city_ids:
        df = frames[cid]
        eda["cities"][cid] = {
            "name_ru": names[cid],
            "summary": city_summary(df),
            "seasonality": seasonality(df),
            "diurnal": diurnal(df),
            "wind_rose": wind_rose(df),
            "top_episodes": top_episodes(df),
        }
    return eda