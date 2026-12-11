"""Извлечение и очистка данных из data/f1db.db.

Правила очистки (фиксируются в audit DataFrame и попадают в metrics):
- Анализируются только строки type='RACE_RESULT' (итог Гран-при), спринты
  (SPRINT_*) исключаются из основного анализа гонок.
- «Старт» = заполнена стартовая позиция (race_grid_position_number not null);
  строки DNQ/DNP (не квалифицировались / не явились) старт не считаются.
- «Финиш» = позиция в итоговом протоколе (position_number not null) и нет
  причины схода (race_reason_retired is null).
- Делящиеся машины (race_shared_car=1, историческая редкость) помечаются и
  исключаются из head-to-head сравнений напарников.
- Двойных строк нет: проверочные счётчики сверяются с базой (см. audit).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "f1db.db"

# Причины схода -> категория (для анализа надежности).
MECHANICAL_REASONS = {
    "Engine", "Engine valve", "Gearbox", "Transmission", "Suspension",
    "Electrical", "Electronics", "Brakes", "Brake bias", "Clutch",
    "Hydraulics", "Fuel system", "Fuel pump", "Fuel pressure", "Fuel leak",
    "Fuel pipe", "Fuel injection", "Fuel", "Fuel cell", "Fuel rig",
    "Turbo", "Turbocharger", "Supercharger", "Compressor", "Overheating",
    "Ignition", "Magneto", "Oil leak", "Oil line", "Oil pipe", "Oil pump",
    "Oil pressure", "Throttle", "Stalled", "Vibration", "Vibrations",
    "Alternator", "Starter", "Distributor", "Spark plugs", "Battery",
    "Injection", "Wheel bearing", "Wheel", "Wheel hub", "Wheel nut",
    "Wheel rim", "Loose wheel", "Axle", "Halfshaft", "Driveshaft",
    "Driveshaft hub", "Differential", "Chassis", "Undertray", "Exhaust",
    "Radiator", "Water leak", "Water pipe", "Water pump", "Water pressure",
    "Coolant leak", "Cooling system", "Camshaft", "Crankshaft", "Pneumatics",
    "Power loss", "Power steering", "Power unit", "Launch control",
    "Traction control", "KERS failure", "Hybrid system", "Mechanical",
    "Mechenical", "Technical defect", "Steering", "Track rod", "Handling",
    "Fire", "Pit fire", "Pit stop issue", "Broken wing", "Broken floor",
    "Front wing", "Rear wing", "Broken seat", "Safety belt", "Safety switch",
    "Safety concerns", "Failed scrutineering", "Car underweight",
    "Missed weight check", "Car unraceworthy", "Car not ready",
    "Illegal pit stop", "Illegal start", "Illegal tyre change",
    "Illegal car change", "Illegal race entry", "Illegal rear wing",
    "Incorrect grid formation", "Incorrect starting procedure",
    "Illegal bodywork", "Illegal brake ducts", "Additional brake fluid",
    "Rejoined track illegally", "Illegal undertray mounting", "Wrong tyres",
    "Illegal front wing endplates", "Illegal skid block wear",
    "Illegal floor", "Failed to serve stop-go penalty", "Tyre dispute",
    "Tyre shortage", "Tyre temperature", "Fuel sample", "Car damaged",
    "Puncture damage",
}
ACCIDENT_REASONS = {
    "Accident", "Collision", "Collision damage", "Accident damage",
    "Spun off", "Spun Off", "Spin", "Puncture", "Accident in practice",
    "Accident in qualifying", "Accident in warm-up",
    "Accident on formation lap", "Fatal accident", "Fatal accident in practice",
    "Fatal accident in qualifying", "Fatal accident in support race",
    "Fatal collision", "Car damaged in qualifying",
    "Car damaged in practice", "Car damaged", "Caused collision with Trulli",
    "Overtaking on formation lap",
}
OTHER_REASONS = {
    "Out of fuel", "Withdrew", "Retirement", "Physical", "Illness", "Unwell",
    "Injury", "Injury in practice", "Ignored yellow flags",
    "Ignored yellow flags in practice", "Ignored black flag",
    "Ignored red light", "Ignored blue flags", "Driving too slowly",
    "Money dispute", "Camera car", "Received outside assistance",
    "Misled stewards", "Technical infringements",
}


def _reason_category(reason: str | None) -> str:
    if reason is None or (isinstance(reason, float) and np.isnan(reason)):
        return "finish"
    r = str(reason).strip()
    if r.startswith("Car raced by"):
        return "other"
    if r in MECHANICAL_REASONS:
        return "mechanical"
    if r in ACCIDENT_REASONS:
        return "accident"
    if r in OTHER_REASONS:
        return "other"
    # Неизвестная причина — по ключевым словам.
    low = r.lower()
    if any(k in low for k in ("accident", "collision", "crash", "spin", "puncture")):
        return "accident"
    if any(k in low for k in ("engine", "gearbox", "electrical", "hydraulic",
                              "suspension", "clutch", "brake", "fuel", "oil",
                              "electrics", "ignition", "wheel")):
        return "mechanical"
    return "other"


def load_all() -> dict:
    con = sqlite3.connect(DB_PATH)

    race = pd.read_sql_query("SELECT * FROM race", con)
    driver = pd.read_sql_query("SELECT * FROM driver", con)
    grand_prix = pd.read_sql_query("SELECT * FROM grand_prix", con)
    constructor = pd.read_sql_query(
        "SELECT id AS constructor_id, name AS constructor_name FROM constructor", con)
    rd = pd.read_sql_query("SELECT * FROM race_data WHERE type='RACE_RESULT'", con)

    rr = rd.merge(
        race[["id", "year", "round", "date", "official_name", "grand_prix_id",
              "circuit_id", "circuit_type", "laps", "distance",
              "qualifying_format"]].rename(columns={"id": "race_id"}),
        on="race_id", how="left", validate="many_to_one",
    ).merge(
        grand_prix[["id", "name", "country_id"]].rename(
            columns={"id": "grand_prix_id", "name": "gp_name",
                     "country_id": "gp_country_id"}),
        on="grand_prix_id", how="left", validate="many_to_one",
    ).merge(
        constructor, on="constructor_id", how="left", validate="many_to_one",
    ).merge(
        driver[["id", "full_name", "date_of_birth", "nationality_country_id",
                "country_of_birth_country_id"]].rename(columns={"id": "driver_id_db"}),
        left_on="driver_id", right_on="driver_id_db", how="left", validate="many_to_one",
    ).drop(columns=["driver_id_db"])

    rr["date"] = pd.to_datetime(rr["date"])
    rr["dob"] = pd.to_datetime(rr["date_of_birth"])
    rr["age"] = (rr["date"] - rr["dob"]).dt.days / 365.25
    rr["started"] = rr["race_grid_position_number"].notna()
    non_finish_status = {"DNP", "DNPQ", "DNQ", "DNS", "DSQ", "EX"}
    rr["classified_finisher"] = (
        rr["position_number"].notna()
        & ~rr["position_text"].fillna("").isin(non_finish_status)
        & rr["race_reason_retired"].isna()
    )
    rr["dnf"] = rr["started"] & ~rr["classified_finisher"]
    rr["reason_category"] = rr["race_reason_retired"].map(_reason_category)
    rr.loc[~rr["dnf"], "reason_category"] = "finish"
    # Эффективная финишная позиция: DNF = 22 место (штраф для рейтингов).
    rr["effective_finish"] = np.where(
        rr["classified_finisher"], rr["position_number"], 22.0)
    rr["home_race"] = (
        rr["gp_country_id"].notna()
        & (rr["gp_country_id"] == rr["nationality_country_id"])
    )
    # Indianapolis 500 (1950-1960) формально был частью чемпионата мира,
    # но имело особый пелотон (до 33 машин) — помечаем и исключаем из
    # основного анализа (правило фильтрации, описано в отчете).
    rr["is_indy500"] = rr["official_name"].fillna("").str.contains("Indianapolis")
    rr["fastest_lap_flag"] = rr["race_fastest_lap"].fillna(False).astype(bool)
    rr["pole_flag"] = rr["race_pole_position"].fillna(False).astype(bool)

    # Очистка дублей: в ранние годы (главным образом Indy 500 и гонки с делящимися
    # машинами) на одного гонщика приходится 2+ строки. Оставляем строку с
    # лучшим итогом (меньший position_number), чтобы не потерять победу.
    dup = rr.duplicated(subset=["race_id", "driver_id"]).sum()
    if dup:
        rr = (rr.sort_values(["race_id", "driver_id", "position_number"],
                             na_position="last")
              .drop_duplicates(subset=["race_id", "driver_id"], keep="first"))

    standings = pd.read_sql_query(
        """SELECT s.year, s.driver_id, s.position_number AS champ_pos,
                  s.total_points, s.total_race_wins, s.total_podiums,
                  s.total_race_starts, s.total_pole_positions,
                  st.championship_won
           FROM season_driver s
           LEFT JOIN season_driver_standing st
             ON st.year = s.year AND st.driver_id = s.driver_id
              AND st.position_number = 1""", con)

    audit = pd.DataFrame([
        {"metric": "sezonov_v_baze", "value": con.execute(
            "SELECT count(*) FROM season").fetchone()[0]},
        {"metric": "gran_pri_v_baze", "value": con.execute(
            "SELECT count(*) FROM race").fetchone()[0]},
        {"metric": "range_years", "value": f"{con.execute('SELECT min(year) FROM race').fetchone()[0]}-"
                                           f"{con.execute('SELECT max(year) FROM race').fetchone()[0]}"},
        {"metric": "stroka_race_result", "value": len(rr)},
        {"metric": "duplicate_rows_race_driver", "value": int(dup)},
        {"metric": "started_rows", "value": int(rr["started"].sum())},
        {"metric": "classified_finishers", "value": int(rr["classified_finisher"].sum())},
        {"metric": "dnf_rows", "value": int(rr["dnf"].sum())},
        {"metric": "shared_car_rows_flagged_excluded_from_h2h",
         "value": int((rr["race_shared_car"].fillna(False)).sum())},
        {"metric": "indy500_rows_excluded_from_main_analysis",
         "value": int(rr["is_indy500"].sum())},
        {"metric": "champions_in_standings", "value": con.execute(
            "SELECT count(DISTINCT driver_id) FROM season_driver_standing "
            "WHERE position_number=1 AND championship_won=1").fetchone()[0]},
    ])

    con.close()
    return {"race_results": rr, "race": race, "driver": driver,
            "grand_prix": grand_prix, "standings": standings, "audit": audit}