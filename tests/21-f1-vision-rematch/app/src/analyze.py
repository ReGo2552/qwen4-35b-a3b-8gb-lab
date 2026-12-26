"""Анализ: 6 исследовательских блоков. Возвращает таблицы метрик."""
import json

import numpy as np
import pandas as pd
from scipy import stats

from common import (CAREER_MIN_STARTS, CIRCUIT_MIN_RACES, DRIVER_MIN_STARTS,
                    ERAS, H2H_MIN_SHARED_RACES, H2H_MIN_DRIVER_STARTS)


# ---------- Блок 1: эволюция Формулы-1 ----------

def block1_evolution(df):
    yearly = df.groupby("year").agg(
        races=("race_id", "nunique"),
        drivers=("driver_id", "nunique"),
        constructors=("constructor_id", "nunique"),
        starts=("driver_id", "count"),
        dnf_rate=("finished", lambda s: 1 - s.mean()),
    ).reset_index()

    # структура причин сходов
    dnf = df[~df["finished"]]
    struct = (dnf.groupby(["year", "dnf_category"]).size()
              .unstack(fill_value=0))
    struct = struct.div(struct.sum(axis=1), axis=0) * 100
    struct.columns = [f"{c}_pct" for c in struct.columns]
    struct = struct.reset_index()

    # возрастной профиль по эпохам
    age_rows = []
    for lo, hi, label in ERAS:
        sub = df[(df["year"] >= lo) & (df["year"] <= hi)]
        wins = sub[sub["finish_pos"] == 1]
        debut = sub.groupby("driver_id")["age"].min()
        age_rows.append({
            "era": label,
            "avg_age_at_race": sub["age"].mean(),
            "avg_debut_age": debut.mean(),
            "avg_winner_age": wins["age"].mean(),
            "median_winner_age": wins["age"].median(),
            "races": sub["race_id"].nunique(),
        })
    ages = pd.DataFrame(age_rows)
    return yearly, struct, ages


# ---------- Блок 2: head-to-head с напарниками ----------

def _pair_stats(df):
    """Совместные гонки напарников по одному конструктору в рамках гонки."""
    started = df[df["grid_pos"].notna()].copy()
    rows = []
    for (year, constr), grp in started.groupby(["year", "constructor_id"]):
        drivers = sorted(grp["driver_id"].unique())
        names = grp.groupby("driver_id")["name"].first().to_dict()
        for i in range(len(drivers)):
            for j in range(i + 1, len(drivers)):
                a, b = drivers[i], drivers[j]
                ga = grp[grp["driver_id"] == a].set_index("race_id")
                gb = grp[grp["driver_id"] == b].set_index("race_id")
                common = ga.index.intersection(gb.index)
                if len(common) == 0:
                    continue
                ga, gb = ga.loc[common], gb.loc[common]
                both_fin = ga["finish_pos"].notna() & gb["finish_pos"].notna()
                both_qual = ga["qual_pos"].notna() & gb["qual_pos"].notna()
                rows.append({
                    "year": year, "constructor_id": constr,
                    "driver_a": a, "driver_b": b,
                    "name_a": names[a], "name_b": names[b],
                    "shared_races": len(common),
                    "avg_grid_a": ga["grid_pos"].mean(),
                    "avg_grid_b": gb["grid_pos"].mean(),
                    "avg_finish_a": ga.loc[both_fin, "finish_pos"].mean(),
                    "avg_finish_b": gb.loc[both_fin, "finish_pos"].mean(),
                    "both_finished": int(both_fin.sum()),
                    "avg_qual_a": ga.loc[both_qual, "qual_pos"].mean(),
                    "avg_qual_b": gb.loc[both_qual, "qual_pos"].mean(),
                    "both_qualified": int(both_qual.sum()),
                })
    return pd.DataFrame(rows)


def block2_head_to_head(df):
    pairs = _pair_stats(df)

    # агрегируем по паре пилотов (учитываем все общие сезоны).
    # Знак: «преимущество» = среднее напарника минус среднее пилота;
    # положительное значение означает, что данный пилот лучше напарника
    # (меньший номер стартовой позиции / финиша)
    def _agg(g):
        w = g["shared_races"]
        return pd.Series({
            "name_a": g["name_a"].iloc[0], "name_b": g["name_b"].iloc[0],
            "shared_races": w.sum(),
            "delta_grid": np.average(g["avg_grid_b"] - g["avg_grid_a"],
                                     weights=w),
            "delta_finish": np.average(g["avg_finish_b"] - g["avg_finish_a"],
                                       weights=g["both_finished"])
            if g["both_finished"].sum() > 0 else np.nan,
            "delta_qual": np.average(g["avg_qual_b"] - g["avg_qual_a"],
                                     weights=g["both_qualified"])
            if g["both_qualified"].sum() > 0 else np.nan,
        })

    h2h = (pairs.groupby(["driver_a", "driver_b"], as_index=False)
           .apply(_agg))
    # приводим к виду «одна строка на пилота против напарников»
    long_rows = []
    for _, r in h2h.iterrows():
        long_rows.append({"driver_id": r["driver_a"], "teammate": r["driver_b"],
                          "shared_races": r["shared_races"],
                          "delta_grid": r["delta_grid"],
                          "delta_finish": r["delta_finish"],
                          "delta_qual": r["delta_qual"]})
        long_rows.append({"driver_id": r["driver_b"], "teammate": r["driver_a"],
                          "shared_races": r["shared_races"],
                          "delta_grid": -r["delta_grid"],
                          "delta_finish": -r["delta_finish"],
                          "delta_qual": -r["delta_qual"]})
    h2h_long = pd.DataFrame(long_rows)

    # итог по пилоту: средневзвешенная дельта по всем напарникам
    names = df.groupby("driver_id")["name"].first()
    rows = []
    for driver_id, g in h2h_long.groupby("driver_id"):
        fin = g["delta_finish"].notna()
        rows.append({
            "driver_id": driver_id,
            "name": names.get(driver_id, driver_id),
            "teammates": len(g),
            "shared_races": g["shared_races"].sum(),
            "delta_grid": np.average(g["delta_grid"],
                                     weights=g["shared_races"]),
            "delta_finish": (np.average(g.loc[fin, "delta_finish"],
                                        weights=g.loc[fin, "shared_races"])
                             if fin.any() else np.nan),
        })
    per_driver = pd.DataFrame(rows)

    # Фактические старты пилота (гонки с позицией) — честная мера выборки.
    # Сумма shared_races по парам завышает её (пилот с 13 разными напарниками
    # по 1 гонке набирает 13), поэтому порог надёжности считаем по стартам.
    starts_map = (df[df["grid_pos"].notna()]
                  .groupby("driver_id").size())
    per_driver["total_starts"] = (per_driver["driver_id"].map(starts_map)
                                  .fillna(0).astype(int))

    # Итеративный (least-squares) рейтинг силы из парных дельт стартовой
    # позиции. В систему входят пары с >= H2H_MIN_SHARED_RACES совместных гонок
    # (парный порог корректен: 10 совместных гонок — реальное сравнение).
    reliable_pairs = h2h_long[
        (h2h_long["shared_races"] >= H2H_MIN_SHARED_RACES)
        & h2h_long["delta_grid"].notna()]
    ids = sorted(set(reliable_pairs["driver_id"])
                 | set(reliable_pairs["teammate"]))
    idx = {d: i for i, d in enumerate(ids)}
    n = len(ids)
    A = np.zeros((len(reliable_pairs) + 1, n))
    b = np.zeros(len(reliable_pairs) + 1)
    for k, (_, r) in enumerate(reliable_pairs.iterrows()):
        w = np.sqrt(r["shared_races"])
        A[k, idx[r["driver_id"]]] += w
        A[k, idx[r["teammate"]]] -= w
        b[k] = w * r["delta_grid"]
    # регуляризация: сумма рейтингов = 0 (одно ограничение; парные уравнения
    # содержат только разности, поэтому одно ограничение снимает выродимость).
    # ВАЖНО: eye(n) с b=0 навязало бы r_i=0 каждому пилоту — так делать нельзя.
    A[-1, :] = 1.0
    b[-1] = 0.0
    rating = np.linalg.lstsq(A, b, rcond=None)[0]
    per_driver["iterative_rating"] = per_driver["driver_id"].map(
        dict(zip(ids, rating)))

    # Топ-списки: только пилоты с >= H2H_MIN_DRIVER_STARTS фактических стартов
    reliable = per_driver[per_driver["total_starts"] >= H2H_MIN_DRIVER_STARTS]
    top_raw = reliable.nlargest(12, "delta_grid")
    top_iter = (reliable.dropna(subset=["iterative_rating"])
                .nlargest(12, "iterative_rating"))
    rated = reliable.dropna(subset=["iterative_rating"])
    spearman = stats.spearmanr(rated["delta_grid"], rated["iterative_rating"])
    return {
        "h2h_per_driver": per_driver.sort_values("delta_grid",
                                                 ascending=False),
        "h2h_top_raw": top_raw,
        "h2h_top_iterative": top_iter,
        "h2h_spearman_rho": spearman.statistic,
        "h2h_spearman_p": spearman.pvalue,
        "h2h_pairs": h2h,
    }


# ---------- Блок 3: сравнение эпох без искажения очков ----------

def block3_cross_era(df):
    career = df.groupby("driver_id").agg(
        name=("name", "first"),
        first_year=("year", "min"), last_year=("year", "max"),
        starts=("driver_id", "count"),
        wins=("finish_pos", lambda s: (s == 1).sum()),
        podiums=("finish_pos", lambda s: (s <= 3).sum()),
        poles=("race_pole_position", "sum"),
        raw_points=("raw_points", "sum"),
        modern_points=("points_modern", "sum"),
    ).reset_index()
    career["win_rate"] = career["wins"] / career["starts"] * 100
    career["podium_rate"] = career["podiums"] / career["starts"] * 100
    career["points_per_start_modern"] = (
        career["modern_points"] / career["starts"])

    # Подход A: пересчёт по современной шкале (только финишировавшие в очках)
    topA = career.nlargest(10, "modern_points")[
        ["name", "modern_points", "starts", "wins"]]
    # Подход B: win-rate при пороге стартов
    elig = career[career["starts"] >= CAREER_MIN_STARTS]
    topB = elig.nlargest(10, "win_rate")[["name", "win_rate", "starts", "wins"]]

    # по эпохам: ранги в двух подходах.
    # ВАЖНО: win-rate ранжируется только среди пилотов с >= CAREER_MIN_STARTS
    # стартов — иначе разовые специалисты (Indy 500, 1–2 старта, win-rate 50%+)
    # искажают рейтинг. modern_points ранжируется среди всех.
    career["rank_modern"] = career["modern_points"].rank(
        ascending=False, method="min")
    elig_mask = career["starts"] >= CAREER_MIN_STARTS
    career["rank_winrate"] = np.nan
    career.loc[elig_mask, "rank_winrate"] = (
        career.loc[elig_mask, "win_rate"].rank(ascending=False, method="min"))
    sel = career[((career["rank_modern"] <= 15)
                  | (career["rank_winrate"] <= 15))
                 & career["rank_winrate"].notna()]
    compare = (sel[["name", "rank_modern", "rank_winrate", "modern_points",
                    "win_rate", "starts", "wins"]]
               .sort_values("rank_modern"))
    spearman = stats.spearmanr(compare["rank_modern"], compare["rank_winrate"])
    return {
        "career": career,
        "top_modern_points": topA,
        "top_win_rate": topB,
        "era_comparison": compare,
        "era_spearman_rho": spearman.statistic,
        "era_spearman_p": spearman.pvalue,
    }


# ---------- Блок 4: суббота vs воскресенье ----------

def block4_qual_vs_race(df):
    started = df[df["grid_pos"].notna()].copy()
    winners = started[started["finish_pos"] == 1]

    pole = winners.groupby("year").agg(
        races=("race_id", "count"),
        pole_wins=("grid_pos", lambda s: (s == 1).sum()),
        front_row_wins=("grid_pos", lambda s: (s <= 2).sum()),
    ).reset_index()
    pole["pole_win_pct"] = pole["pole_wins"] / pole["races"] * 100
    pole["front_row_win_pct"] = pole["front_row_wins"] / pole["races"] * 100

    # по эпохам
    era_rows = []
    for lo, hi, label in ERAS:
        sub = winners[(winners["year"] >= lo) & (winners["year"] <= hi)]
        era_rows.append({
            "era": label,
            "races": len(sub),
            "pole_win_pct": (sub["grid_pos"] == 1).mean() * 100,
            "front_row_win_pct": (sub["grid_pos"] <= 2).mean() * 100,
            "avg_winner_grid": sub["grid_pos"].mean(),
        })
    pole_era = pd.DataFrame(era_rows)

    # по типу трассы
    type_rows = []
    for ctype, grp in winners.groupby("circuit_type"):
        type_rows.append({
            "circuit_type": ctype, "races": len(grp),
            "pole_win_pct": (grp["grid_pos"] == 1).mean() * 100,
            "front_row_win_pct": (grp["grid_pos"] <= 2).mean() * 100,
            "avg_winner_grid": grp["grid_pos"].mean(),
        })
    by_type = pd.DataFrame(type_rows).sort_values("avg_winner_grid")

    # по трассам: где поуl решает, а где выигрывают из глубины
    per_circuit = (winners.groupby(["circuit_name", "circuit_type"])
                   .agg(races=("race_id", "count"),
                        avg_winner_grid=("grid_pos", "mean"),
                        pole_win_pct=("grid_pos", lambda s: (s == 1).mean() * 100))
                   .reset_index())
    per_circuit = per_circuit[per_circuit["races"] >= CIRCUIT_MIN_RACES]
    per_circuit = per_circuit.sort_values("avg_winner_grid")

    # пилоты: реализация стартов (сравниваем на одинаковом наборе — финишах)
    fr = df[df["finished"] & df["grid_pos"].notna()]
    drv = fr.groupby("driver_id").agg(
        name=("name", "first"), starts=("grid_pos", "count"),
        avg_grid=("grid_pos", "mean"),
        avg_finish=("finish_pos", "mean"),
    ).reset_index()
    drv = drv[drv["starts"] >= DRIVER_MIN_STARTS]
    era_map = df.groupby("driver_id")["era_label"].agg(
        lambda s: s.mode().iloc[0])
    drv["era"] = drv["driver_id"].map(era_map)
    drv["race_vs_grid"] = drv["avg_grid"] - drv["avg_finish"]  # + = отыгрывает
    overtakers = drv.nlargest(10, "race_vs_grid")
    qualifiers = drv.nsmallest(10, "race_vs_grid")  # теряет позиции =qualifier

    return {
        "pole_by_year": pole, "pole_by_era": pole_era,
        "pole_by_circuit_type": by_type,
        "pole_by_circuit": per_circuit,
        "overtakers": overtakers, "qualifiers": qualifiers,
        "driver_grid_finish": drv,
    }


# ---------- Блок 5: возрастная кривая ----------

def block5_age_curve(df):
    # Нормируем финиш на размер поля: finish_pct = finish_pos / field_size.
    # Это убирает искажение от разного числа стартаков в эпохах (ранние гонки
    # с малым полем и высоким DNF иначе завышают средний финиш).
    field = (df[df["grid_pos"].notna()]
             .groupby("race_id")["driver_id"].count().rename("field_size"))
    df = df.merge(field, on="race_id", how="left")
    fin = df[df["finished"] & df["grid_pos"].notna() & (df["age"] < 60)].copy()
    fin["finish_pct"] = fin["finish_pos"] / fin["field_size"]
    buckets = list(range(18, 50, 2)) + [50]
    fin["age_bucket"] = pd.cut(fin["age"], bins=buckets, right=False,
                               labels=[f"{b}-{b+1}" for b in buckets[:-1]])
    curve = (fin.groupby(["era_label", "age_bucket"], observed=True)
             .agg(starts=("driver_id", "count"),
                  avg_finish=("finish_pos", "mean"),
                  finish_pct=("finish_pct", "mean"),
                  points_per_start=("points_modern", "mean"))
             .reset_index())

    # Пик по эпохам: скользящее среднее finish_pct по целому возрасту (n>=30).
    # ВАЖНО: если минимум приходится на край наблюдаемого диапазона возрастов
    # (мало ветеранов с >=30 старта), пик помечается как «не определён» —
    # кривая просто обрезана, а не имеет истинного максимума внутри данных.
    peak_rows = []
    for lo, hi, label in ERAS:
        sub = fin[(fin["year"] >= lo) & (fin["year"] <= hi)]
        by_age = (sub.groupby(sub["age"].round().astype(int))
                  .agg(pct=("finish_pct", "mean"),
                       finish=("finish_pos", "mean"),
                       pts=("points_modern", "mean"),
                       n=("driver_id", "count")))
        by_age = by_age[by_age["n"] >= 30]
        smooth = by_age["pct"].rolling(5, center=True, min_periods=3).mean()
        ages = by_age.index
        # внутренний минимум: исключаем 2 крайних возраста с каждой стороны
        lo_cut, hi_cut = ages.min() + 2, ages.max() - 2
        interior = smooth[(smooth.index >= lo_cut) & (smooth.index <= hi_cut)]
        if len(interior) > 0:
            peak_age = int(interior.idxmin())
            peak_val = float(interior.min())
            truncated = False
        else:
            peak_age = int(smooth.idxmin())
            peak_val = float(smooth.min())
            truncated = True
        # ветеранский хвост: качество финиша в 44+ vs 36-40
        vet = by_age[by_age.index >= 44]["finish"].mean()
        mid = by_age[(by_age.index >= 36) & (by_age.index <= 40)]["finish"].mean()
        peak_rows.append({
            "era": label,
            "peak_age_finish_pct": peak_age,
            "peak_finish_pct": peak_val,
            "peak_interior": not truncated,
            "age_range_n30": f"{ages.min()}-{ages.max()}",
            "veteran_finish_44plus": float(vet) if pd.notna(vet) else None,
            "mid_finish_36_40": float(mid) if pd.notna(mid) else None,
        })
    peaks = pd.DataFrame(peak_rows)

    # Сглаженные кривые по целому возрасту (для чистого графика): те же данные,
    # что и в пиковом анализе (n>=30, скользящее среднее 5 лет). Возвращаем их,
    # чтобы график не был изрезан шумом малых выборок 2-летних корзин.
    smooth_rows = []
    for lo, hi, label in ERAS:
        sub = fin[(fin["year"] >= lo) & (fin["year"] <= hi)]
        by_age = (sub.groupby(sub["age"].round().astype(int))
                  .agg(pct=("finish_pct", "mean"),
                       pts=("points_modern", "mean"),
                       n=("driver_id", "count")))
        by_age = by_age[by_age["n"] >= 30]
        smooth_pct = by_age["pct"].rolling(5, center=True,
                                           min_periods=3).mean()
        smooth_pts = by_age["pts"].rolling(5, center=True, min_periods=3).mean()
        for age in by_age.index:
            smooth_rows.append({
                "era": label, "age": int(age),
                "finish_pct": smooth_pct.loc[age],
                "points_per_start": smooth_pts.loc[age],
                "n": int(by_age.loc[age, "n"]),
            })
    smooth_curves = pd.DataFrame(smooth_rows)

    # долголетие: спэн между первым и последним подиумом
    pod = df[df["finish_pos"] <= 3].copy()
    life = pod.groupby("driver_id").agg(
        name=("name", "first"),
        first_podium_year=("year", "min"), last_podium_year=("year", "max"),
        first_podium_age=("age", "min"), last_podium_age=("age", "max"),
        podiums=("finish_pos", "count"),
    ).reset_index()
    life["podium_span_years"] = (life["last_podium_year"]
                                 - life["first_podium_year"])
    life["age_span"] = life["last_podium_age"] - life["first_podium_age"]
    longevity = life.nlargest(12, "podium_span_years")
    return {"age_curve": curve, "age_peaks": peaks, "longevity": longevity,
            "smooth_curves": smooth_curves}


# ---------- Блок 6: гипотезы ----------

def block6_home_gp(df):
    started = df[df["grid_pos"].notna()].copy()
    home = started[started["is_home_gp"]].groupby("driver_id")["finish_pos"]
    away = started[~started["is_home_gp"]].groupby("driver_id")["finish_pos"]
    per_driver = pd.DataFrame({
        "home_races": home.count(),
        "home_finish": home.mean(),
        "away_finish": away.mean(),
    })
    per_driver["name"] = df.groupby("driver_id")["name"].first()
    per_driver = per_driver[per_driver["home_races"] >= 3].reset_index()
    sub = per_driver.dropna(subset=["home_finish"])
    diff = sub["away_finish"] - sub["home_finish"]  # + = дома лучше
    t = stats.ttest_1samp(diff.dropna(), 0)
    w = stats.wilcoxon(diff.dropna())
    d = diff.mean() / diff.std()
    ci = stats.t.interval(0.95, len(diff.dropna()) - 1,
                          loc=diff.mean(),
                          scale=stats.sem(diff.dropna()))
    home_stats = {
        "drivers_tested": int(len(diff.dropna())),
        "mean_advantage_positions": float(diff.mean()),
        "ci95_low": float(ci[0]), "ci95_high": float(ci[1]),
        "t_stat": float(t.statistic), "t_pvalue": float(t.pvalue),
        "wilcoxon_p": float(w.pvalue), "cohens_d": float(d),
        "per_driver": sub,
    }

    # вторичная метрика: доля подиумов дома vs на чужих Гран-при (парный тест)
    pod = started.assign(is_podium=(started["finish_pos"] <= 3).astype(float))
    ph = pod[pod["is_home_gp"]].groupby("driver_id")["is_podium"].agg(["mean", "count"])
    pa = pod[~pod["is_home_gp"]].groupby("driver_id")["is_podium"].agg(["mean", "count"])
    pj = ph.join(pa, lsuffix="_home", rsuffix="_away", how="inner")
    pj = pj[(pj["count_home"] >= 3)]
    dp = pj["mean_home"] - pj["mean_away"]
    tp = stats.ttest_1samp(dp, 0)
    home_stats["podium_home_mean"] = float(pj["mean_home"].mean())
    home_stats["podium_away_mean"] = float(pj["mean_away"].mean())
    home_stats["podium_t_pvalue"] = float(tp.pvalue)

    # DNF: доля сходов дома vs в среднем (z-тест для двух пропорций)
    h_dnf = started[started["is_home_gp"]]["finished"].agg(["mean", "count"])
    a_dnf = started[~started["is_home_gp"]]["finished"].agg(["mean", "count"])
    p1, n1 = 1 - h_dnf["mean"], h_dnf["count"]
    p2, n2 = 1 - a_dnf["mean"], a_dnf["count"]
    p_pool = (p1 * n1 + p2 * n2) / (n1 + n2)
    se = np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se
    home_stats["dnf_home_pct"] = float(p1 * 100)
    home_stats["dnf_away_pct"] = float(p2 * 100)
    home_stats["dnf_z"] = float(z)
    home_stats["dnf_pvalue"] = float(2 * (1 - stats.norm.cdf(abs(z))))

    # разбивка по типу трассы
    by_type = started.groupby(["is_home_gp", "circuit_type"])["finish_pos"]\
        .mean().unstack()
    home_stats["by_circuit_type"] = by_type
    home_stats["per_driver"] = sub
    return home_stats


def block6_team_move(df):
    """Смена конструктора: влияет ли сила новой команды на результат пилота."""
    cons_strength = df.groupby(["year", "constructor_id"]).agg(
        team_points=("points_modern", "sum"),
        races=("race_id", "nunique"),
    ).reset_index()
    cons_strength["team_rank"] = cons_strength.groupby("year")[
        "team_points"].rank(ascending=False, method="min")

    drv_year = df.groupby(["driver_id", "year"]).agg(
        name=("name", "first"),
        constructor_id=("constructor_id",
                         lambda s: s.mode().iloc[0]),
        races=("race_id", "nunique"),
        avg_finish=("finish_pos", "mean"),
    ).reset_index()
    drv_year = drv_year[drv_year["races"] >= 6]

    moves = []
    for driver_id, grp in drv_year.groupby("driver_id"):
        grp = grp.sort_values("year")
        for k in range(1, len(grp) - 1):
            prev, cur, nxt = grp.iloc[k - 1], grp.iloc[k], grp.iloc[k + 1]
            if prev["constructor_id"] != cur["constructor_id"]:
                strength_prev = cons_strength.loc[
                    (cons_strength["year"] == prev["year"])
                    & (cons_strength["constructor_id"]
                       == prev["constructor_id"]), "team_rank"]
                strength_new = cons_strength.loc[
                    (cons_strength["year"] == cur["year"])
                    & (cons_strength["constructor_id"]
                       == cur["constructor_id"]), "team_rank"]
                if len(strength_prev) == 0 or len(strength_new) == 0:
                    continue
                moves.append({
                    "driver_id": driver_id, "name": prev["name"],
                    "year": int(cur["year"]),
                    "old_team_rank": float(strength_prev.iloc[0]),
                    "new_team_rank": float(strength_new.iloc[0]),
                    "rank_change": float(strength_prev.iloc[0]
                                         - strength_new.iloc[0]),
                    "finish_before": prev["avg_finish"],
                    "finish_after": cur["avg_finish"],
                    "finish_delta": cur["avg_finish"] - prev["avg_finish"],
                })
    moves = pd.DataFrame(moves)
    moves = moves[moves["finish_before"].notna() & moves["finish_delta"]
                  .notna() & (moves["rank_change"] != 0)]
    reg = stats.linregress(moves["rank_change"], moves["finish_delta"])
    team_move = {
        "moves_tested": int(len(moves)),
        "slope_positions_per_rank": float(reg.slope),
        "intercept": float(reg.intercept),
        "r_value": float(reg.rvalue), "r2": float(reg.rvalue ** 2),
        "p_value": float(reg.pvalue),
        "stderr": float(reg.stderr),
        "moves": moves,
    }
    return team_move