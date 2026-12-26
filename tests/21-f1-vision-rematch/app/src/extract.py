"""Извлечение и первичная очистка данных из data/f1db.db."""
import sqlite3

import numpy as np
import pandas as pd

from common import (DB_PATH, MODERN_POINTS, classify_retirement, era_label)


def _query(sql):
    with sqlite3.connect(DB_PATH) as con:
        return pd.read_sql_query(sql, con)


def load_races():
    return _query("""
        SELECT r.id AS race_id, r.year, r.round, r.date, r.official_name,
               r.grand_prix_id, r.circuit_type, r.course_length, r.laps,
               c.name AS circuit_name,
               gp.name AS gp_name, gp.country_id AS gp_country_id
        FROM race r
        JOIN circuit c ON c.id = r.circuit_id
        JOIN grand_prix gp ON gp.id = r.grand_prix_id
    """)


def load_drivers():
    return _query("""
        SELECT d.id AS driver_id, d.name, d.full_name, d.abbreviation,
               d.date_of_birth, d.nationality_country_id,
               co.name AS nationality,
               d.total_race_wins, d.total_race_starts, d.total_podiums,
               d.total_points, d.total_pole_positions
        FROM driver d
        JOIN country co ON co.id = d.nationality_country_id
    """)


def load_constructors():
    return _query("""
        SELECT id AS constructor_id, name AS constructor_name, full_name
        FROM constructor
    """)


def load_season_constructor_standing():
    return _query("""
        SELECT year, constructor_id, position_number
        FROM season_constructor_standing
        WHERE position_number IS NOT NULL
    """)


def load_race_results():
    """RACE_RESULT + контекст гонки/пилота, с дедупликацией shared-car."""
    res = _query("""
        SELECT d.race_id, d.driver_id, d.constructor_id,
               d.position_number AS finish_pos, d.position_text,
               d.race_points AS raw_points, d.race_reason_retired,
               d.race_grid_position_number AS grid_pos_result,
               d.race_grid_position_text AS grid_text,
               d.race_qualification_position_number AS qual_pos,
               d.race_laps, d.race_pit_stops,
               d.race_pole_position, d.race_fastest_lap,
               d.race_shared_car, d.race_positions_gained
        FROM race_data d
        WHERE d.type = 'RACE_RESULT'
    """)
    grid_fb = _query("""
        SELECT race_id, driver_id, position_number AS grid_fallback
        FROM race_data
        WHERE type = 'STARTING_GRID_POSITION' AND position_number IS NOT NULL
    """)
    qual_fb = _query("""
        SELECT race_id, driver_id, position_number AS qual_fallback
        FROM race_data
        WHERE type = 'QUALIFYING_RESULT' AND position_number IS NOT NULL
    """)

    df = res.merge(grid_fb, on=["race_id", "driver_id"], how="left")
    df = df.merge(qual_fb, on=["race_id", "driver_id"], how="left")

    races = load_races()
    drivers = load_drivers()
    constructors = load_constructors()

    df = df.merge(races, on="race_id", how="left")
    df = df.merge(
        drivers[["driver_id", "name", "date_of_birth", "nationality",
                 "nationality_country_id"]],
        on="driver_id", how="left",
    )
    df = df.merge(constructors, on="constructor_id", how="left")

    # Дедупликация: у одной машины могло быть два пилота (shared car).
    # Оставляем строку без признака shared-car; если их нет — лучшую по финишу.
    df["_shared_rank"] = df["race_shared_car"].astype(int)
    df["_finish_rank"] = df["finish_pos"].fillna(999)
    df = (df.sort_values(["race_id", "driver_id", "_shared_rank", "_finish_rank"])
            .drop_duplicates(subset=["race_id", "driver_id"], keep="first")
            .drop(columns=["_shared_rank", "_finish_rank"]))

    df["grid_pos"] = df["grid_pos_result"].fillna(df["grid_fallback"])
    df["qual_pos"] = df["qual_pos"].fillna(df["qual_fallback"])
    df["finished"] = df["finish_pos"].notna()
    df["dnf_category"] = df["race_reason_retired"].map(classify_retirement)
    df["points_modern"] = df["finish_pos"].map(MODERN_POINTS).fillna(0.0)
    df["age"] = (
        pd.to_datetime(df["date"]) - pd.to_datetime(df["date_of_birth"])
    ).dt.days / 365.25
    df["is_home_gp"] = (
        df["gp_country_id"].notna()
        & (df["gp_country_id"] == df["nationality_country_id"])
    )
    df["era_label"] = df["year"].map(era_label)
    return df.sort_values(["year", "round", "finish_pos"]).reset_index(drop=True)


def load_audit_counts():
    """Сырые счётчики для аудита данных (до очистки)."""
    with sqlite3.connect(DB_PATH) as con:
        q = lambda sql: con.execute(sql).fetchone()[0]
        return {
            "races_total": q("SELECT COUNT(*) FROM race"),
            "seasons_total": q("SELECT COUNT(*) FROM season"),
            "race_result_rows_raw": q(
                "SELECT COUNT(*) FROM race_data WHERE type='RACE_RESULT'"),
            "shared_car_rows": q(
                "SELECT COUNT(*) FROM race_data WHERE type='RACE_RESULT' "
                "AND race_shared_car=1"),
            "dup_race_driver_pairs": q("""
                SELECT COUNT(*) FROM (
                  SELECT race_id, driver_id FROM race_data
                  WHERE type='RACE_RESULT'
                  GROUP BY race_id, driver_id HAVING COUNT(*)>1)"""),
            "grid_null_rows": q(
                "SELECT COUNT(*) FROM race_data WHERE type='RACE_RESULT' "
                "AND race_grid_position_number IS NULL"),
            "pit_lane_starts": q(
                "SELECT COUNT(*) FROM race_data WHERE type='RACE_RESULT' "
                "AND race_grid_position_text='PL'"),
            "sprint_races": q(
                "SELECT COUNT(DISTINCT race_id) FROM race_data "
                "WHERE type='SPRINT_RACE_RESULT'"),
            "pit_stop_rows": q(
                "SELECT COUNT(*) FROM race_data WHERE type='PIT_STOP'"),
            "test_driver_rows": q(
                "SELECT COUNT(*) FROM season_entrant_driver "
                "WHERE test_driver=1"),
            # очки: строки с бонусом за быстрый круг (влияют на raw_points)
            "fastest_lap_rows": q(
                "SELECT COUNT(*) FROM race_data WHERE type='RACE_RESULT' "
                "AND race_fastest_lap=1"),
            # гонки с двойными очками (победитель получил >25 сырых очков)
            "double_points_races": q("""
                SELECT COUNT(*) FROM (
                  SELECT race_id FROM race_data
                  WHERE type='RACE_RESULT' AND race_points > 25
                  GROUP BY race_id)"""),
        }