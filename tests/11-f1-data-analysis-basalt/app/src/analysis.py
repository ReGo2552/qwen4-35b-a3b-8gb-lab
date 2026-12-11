"""Расчет метрик по шести исследовательским блокам.

Все функции возвращают DataFrame/dict с числовыми результатами; захардкоженных
итоговых цифр нет — все значения вычисляются из data/f1db.db.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

MODERN_POINTS_SCALE = {1: 25, 2: 18, 3: 15, 4: 12, 5: 10, 6: 8, 7: 6, 8: 4,
                       9: 2, 10: 1}


def add_modern_scale(df: pd.DataFrame) -> pd.DataFrame:
    """Добавляет колонку points_modern: очки гонки, пересчитанные по единой
    современной шкале (победитель = 25 очков в каждой гонке)."""
    win_pts = df[df["classified_finisher"] & (df["position_number"] == 1)] \
        .groupby("race_id")["race_points"].max()
    scale = (MODERN_POINTS_SCALE[1] / win_pts).rename("scale_factor")
    df = df.merge(scale, on="race_id", how="left")
    df["scale_factor"] = df["scale_factor"].fillna(1.0)
    df["points_modern"] = df["race_points"].fillna(0.0) * df["scale_factor"]
    return df


def era_of(year: int) -> str:
    if year <= 1969:
        return "1950-1969"
    if year <= 1979:
        return "1970-1979"
    if year <= 1989:
        return "1980-1989"
    if year <= 1999:
        return "1990-1999"
    if year <= 2009:
        return "2000-2009"
    return "2010+"


def era_group(year: int) -> str:
    """Крупные эпохи для возрастных кривых: 1950-70-е / 1980-2000-е / 2010-2026."""
    if year <= 1979:
        return "1950-1979"
    if year <= 2009:
        return "1980-2009"
    return "2010-2026"


# ---------------------------------------------------------------- блок 1
def block1_era_evolution(rr: pd.DataFrame) -> dict:
    started = rr[rr["started"]]

    yearly = started.groupby("year").agg(
        races=("race_id", "nunique"),
        entries=("driver_id", "nunique"),
        starts=("driver_id", "count"),
        dnf_rate=("dnf", "mean"),
        mechanical_share=("reason_category",
                          lambda s: (s == "mechanical").sum() / max((s != "finish").sum(), 1)),
        accident_share=("reason_category",
                        lambda s: (s == "accident").sum() / max((s != "finish").sum(), 1)),
        avg_peloton_age=("age", "mean"),
    ).reset_index()

    winners = started[started["position_number"] == 1]
    yearly["winner_avg_age"] = yearly["year"].map(
        winners.groupby("year")["age"].mean().round(2)).values
    # возраст дебюта: средняя по годам, в которых гонщики дебютировали
    debuts = rr.sort_values(["date", "race_id"]).groupby("driver_id").first().reset_index()
    yearly["debut_avg_age"] = yearly["year"].map(
        debuts.groupby("year")["age"].mean().round(2)).values
    yearly["era"] = yearly["year"].map(era_of)

    era_agg = yearly.groupby("era").agg(
        races_per_season=("races", "mean"),
        entries_per_season=("entries", "mean"),
        starts_per_season=("starts", "mean"),
        dnf_rate=("dnf_rate", "mean"),
        mechanical_share=("mechanical_share", "mean"),
        accident_share=("accident_share", "mean"),
        avg_peloton_age=("avg_peloton_age", "mean"),
        debut_avg_age=("debut_avg_age", "mean"),
        winner_avg_age=("winner_avg_age", "mean"),
    ).round(2).reset_index()

    # Топ причин сходов за всю историю (доля среди всех сходов).
    reasons = started[started["dnf"]]["race_reason_retired"].value_counts().head(15)
    reasons = reasons.reset_index()
    reasons.columns = ["reason", "count"]
    reasons["share_of_dnf"] = (reasons["count"] / started["dnf"].sum()).round(4)
    reasons["category"] = reasons["reason"].map(
        lambda r: "mechanical" if r in ("Engine", "Gearbox", "Transmission", "Suspension",
                                        "Electrical", "Brakes", "Clutch", "Hydraulics")
        else ("accident" if r in ("Collision", "Accident", "Spun off", "Collision damage",
                                  "Puncture") else "other"))
    return {"yearly": yearly, "era_summary": era_agg, "top_dnf_reasons": reasons}


# ---------------------------------------------------------------- блок 2
def _season_pairs(rr: pd.DataFrame, min_shared: int = 8) -> pd.DataFrame:
    """Сезонные парные сравнения напарников (один constructor_id, одна season)."""
    base = rr[rr["started"] & ~rr["race_shared_car"].fillna(False)].copy()
    base["race_points"] = base["race_points"].fillna(0.0)
    out = []
    for (year, cid), grp in base.groupby(["year", "constructor_id"]):
        drv = grp.groupby("driver_id").agg(
            races=("race_id", "nunique"),
            avg_grid=("race_grid_position_number", "mean"),
            avg_finish=("effective_finish", "mean"),
            avg_points=("race_points", "mean"),
        )
        if len(drv) < 2:
            continue
        # каждая пара в сезоне
        ids = list(drv.index)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                d1, d2 = ids[i], ids[j]
                common = grp[(grp["driver_id"] == d1) & (grp["driver_id"] == d2)]
                common = grp[grp["driver_id"].isin([d1, d2])]
                shared = common.groupby("race_id")["driver_id"].nunique()
                n_shared = int((shared == 2).sum())
                if n_shared < min_shared:
                    continue
                cm = common[common["race_id"].isin(shared[shared == 2].index)]
                piv_f = cm.pivot_table(index="race_id", columns="driver_id",
                                       values="effective_finish")
                piv_g = cm.pivot_table(index="race_id", columns="driver_id",
                                       values="race_grid_position_number")
                for a, b in ((d1, d2), (d2, d1)):
                    wins = int((piv_f[a] < piv_f[b]).sum())
                    losses = int((piv_f[a] > piv_f[b]).sum())
                    out.append({
                        "year": year, "driver": a, "teammate": b,
                        "constructor": cid, "shared_races": n_shared,
                        "grid_edge": piv_g[b].mean() - piv_g[a].mean(),
                        "finish_edge": piv_f[b].mean() - piv_f[a].mean(),
                        "wins_vs": wins, "losses_vs": losses,
                        "points_edge": drv.loc[a, "avg_points"] - drv.loc[b, "avg_points"],
                    })
    return pd.DataFrame(out)


def block2_head_to_head(rr: pd.DataFrame) -> dict:
    pairs = _season_pairs(rr, min_shared=8)

    # Карьерная агрегация по гонщику: взвешенное среднее по числу совместных гонок.
    def agg(g):
        w = g["shared_races"]
        return pd.Series({
            "shared_races": w.sum(),
            "seasons": g["year"].nunique(),
            "grid_edge": np.average(g["grid_edge"], weights=w),
            "finish_edge": np.average(g["finish_edge"], weights=w),
            "wins_vs": g["wins_vs"].sum(),
            "losses_vs": g["losses_vs"].sum(),
            "points_per_race_edge": np.average(g["points_edge"], weights=w),
        })

    career = pairs.groupby("driver").apply(agg, include_groups=False).reset_index()
    career["win_rate_vs_teammate"] = (
        career["wins_vs"] / (career["wins_vs"] + career["losses_vs"])).round(3)
    # Рейтинг доступности: минимум 3 сезона и 60 совместных стартов.
    ranked = career[(career["seasons"] >= 3) & (career["shared_races"] >= 60)].copy()
    ranked["dominance_score"] = ranked["finish_edge"] + ranked["grid_edge"]
    ranked = ranked.sort_values("dominance_score", ascending=False)

    # Итеративный аддитивный рейтинг (контроль силы команды):
    # effective_finish ~ driver_rating + team_season_effect решается методом
    # наименьших квадратов (нормальные уравнения + лёгкая ридж-регуляризация),
    # т.е. это эквивалент бесконечного числа итераций сходимости.
    from scipy import sparse

    fin = rr[rr["classified_finisher"] & ~rr["race_shared_car"].fillna(False)]
    fin = fin[fin["constructor_id"].notna()].copy()
    drivers = sorted(fin["driver_id"].unique())
    cells = sorted(set(zip(fin["constructor_id"], fin["year"])))
    didx = {d: i for i, d in enumerate(drivers)}
    cidx = {c: len(drivers) + i for i, c in enumerate(cells)}
    n = len(drivers) + len(cells) + 1  # + интерцепт
    rows, cols = [], []
    y = fin["effective_finish"].to_numpy(float)
    for r_i, row in enumerate(fin[["driver_id", "constructor_id", "year"]].itertuples(index=False)):
        rows += [r_i, r_i, r_i]
        cols += [didx[row[0]], cidx[(row[1], row[2])], n - 1]
    X = sparse.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(y), n))
    lam = 1.0
    A = (X.T @ X).toarray() + lam * np.eye(n)
    beta = np.linalg.solve(A, X.T @ y)
    driver_rating = pd.Series(beta[:len(drivers)], index=drivers)
    # знаковая конвенция: рейтинг = минус оценка позиции (выше = лучше)
    driver_rating = (-driver_rating).rename("adjusted_rating").reset_index()
    driver_rating.columns = ["driver", "adjusted_rating"]

    merged = ranked.merge(driver_rating, on="driver", how="left")
    valid = merged.dropna(subset=["adjusted_rating"])
    spearman, _ = stats.spearmanr(valid["dominance_score"], valid["adjusted_rating"])
    order_raw = valid.sort_values("dominance_score", ascending=False)["driver"] \
        .reset_index(drop=True)
    rank_raw = valid["driver"].map({d: i + 1 for i, d in enumerate(order_raw)})
    rank_adj_map = {d: i + 1 for i, d in enumerate(
        valid.sort_values("adjusted_rating", ascending=False)["driver"])}
    merged["rank_raw"] = rank_raw
    merged["rank_adjusted"] = valid["driver"].map(rank_adj_map)

    return {"season_pairs": pairs, "career": career, "ranked": ranked,
            "raw_vs_adjusted": merged, "spearman_raw_vs_adjusted": round(float(spearman), 3)}


# ---------------------------------------------------------------- блок 3
def block3_cross_era(rr: pd.DataFrame) -> dict:
    df = add_modern_scale(rr)
    started = df[df["started"]]

    career = started.groupby("driver_id").agg(
        full_name=("full_name", "first"),
        seasons=("year", "nunique"),
        starts=("race_id", "count"),
        wins=("position_number", lambda s: int((s == 1).sum())),
        poles=("race_grid_position_number", lambda s: int((s == 1).sum())),
        raw_points=("race_points", "sum"),
        modern_points=("points_modern", "sum"),
        races=("race_id", "nunique"),
    ).reset_index()
    career["win_rate"] = career["wins"] / career["starts"]
    career["modern_points_per_race"] = career["modern_points"] / career["starts"]
    career["raw_points_per_race"] = career["raw_points"] / career["starts"]

    # Подход C: доля очков гонщика в очках его команды за сезон (средняя по сезонам).
    team_pts = started.groupby(["year", "constructor_id"])["race_points"].sum() \
        .rename("team_points").reset_index()
    drv_pts = started.groupby(["year", "constructor_id", "driver_id"])["race_points"].sum() \
        .rename("driver_points").reset_index()
    share = drv_pts.merge(team_pts, on=["year", "constructor_id"])
    share = share[share["team_points"] > 0]
    share["share"] = share["driver_points"] / share["team_points"]
    share_agg = share.groupby("driver_id")["share"].agg(
        ["mean", "count"]).reset_index().rename(
        columns={"mean": "avg_team_share", "count": "seasons_with_share"})

    career = career.merge(share_agg, on="driver_id", how="left")

    top_raw = career.sort_values("raw_points", ascending=False).head(15)["driver_id"].tolist()
    top_modern = career.sort_values("modern_points", ascending=False).head(15)["driver_id"].tolist()
    eligible = career[career["starts"] >= 200]
    top_winrate = eligible.sort_values("win_rate", ascending=False).head(15)["driver_id"].tolist()
    top_share = career[career["starts"] >= 200].sort_values(
        "avg_team_share", ascending=False).head(15)["driver_id"].tolist()

    def top_list(ids, metric):
        sub = career[career["driver_id"].isin(ids)].copy()
        sub = sub.sort_values(metric, ascending=False).reset_index(drop=True)
        sub["rank"] = sub.index + 1
        return sub[["rank", "driver_id", "full_name"] +
                   ["starts", "wins", "win_rate", "raw_points", "modern_points",
                    "modern_points_per_race", "avg_team_share"]]

    rankings = pd.DataFrame({
        "raw_points_top": top_list(top_raw, "raw_points")["full_name"].values,
        "modern_scale_top": top_list(top_modern, "modern_points")["full_name"].values,
        "win_rate_top(200+starts)": top_list(top_winrate, "win_rate")["full_name"].values,
        "team_share_top(200+starts)": top_list(top_share, "avg_team_share")["full_name"].values,
    })
    common = set(top_raw) & set(top_modern) & set(top_winrate)
    return {"career_table": career, "rankings_top15": rankings,
            "drivers_in_all_tops": sorted(common)}


# ---------------------------------------------------------------- блок 4
def block4_qualifying_vs_race(rr: pd.DataFrame) -> dict:
    started = rr[rr["started"]].copy()
    started["decade"] = (started["year"] // 10 * 10).astype(int)
    # отыгрыш позиций корректно интерпретировать только у финишеров
    started["pg_finisher"] = started["race_positions_gained"] \
        .where(started["classified_finisher"])

    # Вероятность победы с поула / первого ряда по десятилетиям.
    by_decade = started.groupby("decade").apply(lambda g: pd.Series({
        "poles": int(g["race_grid_position_number"].eq(1).sum()),
        "pole_to_win_rate": g.loc[g["race_grid_position_number"] == 1,
                                  "position_number"].eq(1).mean(),
        "front_row_to_win_rate": g.loc[g["race_grid_position_number"] <= 2,
                                       "position_number"].eq(1).mean(),
        "front_row_to_podium_rate": g.loc[g["race_grid_position_number"] <= 2,
                                          "position_number"].le(3).mean(),
        "win_from_grid10plus_rate": g.loc[g["race_grid_position_number"] >= 10,
                                          "position_number"].eq(1).mean(),
    }), include_groups=False).reset_index()
    by_decade["pole_to_win_rate"] *= 100
    by_decade["front_row_to_win_rate"] *= 100
    by_decade["front_row_to_podium_rate"] *= 100
    by_decade["win_from_grid10plus_rate"] *= 100

    # По типу трассы.
    by_type = started.groupby("circuit_type").apply(lambda g: pd.Series({
        "races": g["race_id"].nunique(),
        "pole_to_win_rate": g.loc[g["race_grid_position_number"] == 1,
                                  "position_number"].eq(1).mean() * 100,
        "win_from_grid10plus_rate": g.loc[g["race_grid_position_number"] >= 10,
                                          "position_number"].eq(1).mean() * 100,
        "avg_positions_gained_winner": g.loc[g["position_number"] == 1,
                                             "race_positions_gained"].mean(),
    }), include_groups=False).reset_index().round(2)

    # Heatmap: pole-to-win по типу трассы и эпохе.
    hm = started[started["race_grid_position_number"] == 1].copy()
    hm["era"] = hm["year"].map(era_group)
    heatmap = hm.pivot_table(index="circuit_type", columns="era",
                             values="position_number",
                             aggfunc=lambda s: (s == 1).mean() * 100).round(1)

    # Гонщики: квалификация vs гонка (минимум 100 стартов).
    # avg_finish считается только по классифицированным финишерам, чтобы
    # сходы не искажали оценку «отыгрыша позиций».
    drv = started.groupby("driver_id").agg(
        full_name=("full_name", "first"),
        starts=("race_id", "count"),
        avg_grid=("race_grid_position_number", "mean"),
        avg_finish=("position_number", lambda s_: s_[s_.notna()].mean()),
        avg_effective_finish=("effective_finish", "mean"),
        # отыгрыш позиций считаем только по классифицированным финишерам
        avg_positions_gained=("pg_finisher", "mean"),
        dnf_rate=("dnf", "mean"),
    ).reset_index()
    drv = drv[drv["starts"] >= 100]
    drv["race_over_quali_edge"] = drv["avg_grid"] - drv["avg_finish"]
    quali_kings = drv.sort_values("race_over_quali_edge").head(10)   # старт сильнее финиша
    race_kings = drv.sort_values("race_over_quali_edge", ascending=False).head(10)
    return {"by_decade": by_decade, "by_circuit_type": by_type,
            "heatmap_type_era": heatmap.reset_index(), "drivers": drv,
            "quali_kings": quali_kings, "race_kings": race_kings}


# ---------------------------------------------------------------- блок 5
def block5_age_curve(rr: pd.DataFrame) -> dict:
    df = add_modern_scale(rr)
    started = df[df["started"] & df["age"].between(16, 55)].copy()
    started["era"] = started["year"].map(era_group)
    started["age_bin"] = np.floor(started["age"]).astype(int)

    # Кривая: пересчитанные очки за старт по возрасту (скользящее окно 3 года по возрасту).
    curve = started.groupby(["era", "age_bin"]).agg(
        points_per_start=("points_modern", "mean"),
        n=("driver_id", "count"),
        avg_finish=("effective_finish", "mean"),
    ).reset_index()

    peaks = {}
    for era, g in curve.groupby("era"):
        g = g[g["n"] >= 300].sort_values("age_bin")
        roll = g["points_per_start"].rolling(3, center=True, min_periods=2).mean()
        peak_age = int(g.loc[roll.idxmax(), "age_bin"])
        peaks[era] = peak_age
    peak_df = pd.DataFrame([{"era": k, "peak_age": v} for k, v in peaks.items()])

    # Побеdители и дебютанты по эпохам.
    winners = started[started["position_number"] == 1]
    winner_age = winners.groupby("era")["age"].agg(["mean", "median", "count"]).round(2)
    debuts = started.sort_values(["date", "race_id"]).groupby("driver_id").first() \
        .reset_index()
    debuts["era"] = debuts["year"].map(era_group)
    debut_age = debuts.groupby("era")["age"].agg(["mean", "median"]).round(2)

    # Долголетие: самый длинный подряд сезон, в котором modern points per race >= 50%
    # от лучшего сезона в карьере (сезоны с >= 8 старта).
    season_ppr = started.groupby(["driver_id", "year"]).agg(
        ppr=("points_modern", "mean"), starts=("race_id", "count"),
        full_name=("full_name", "first")).reset_index()
    season_ppr = season_ppr[season_ppr["starts"] >= 8]
    longevity = []
    for d, g in season_ppr.groupby("driver_id"):
        g = g.sort_values("year")
        best = g["ppr"].max()
        if best <= 0:
            continue
        above = g["ppr"] >= 0.5 * best
        # самый длинный непрерывный отрезок
        best_run, run = 0, 0
        prev_year = None
        for year, flag in zip(g["year"], above):
            run = run + 1 if (prev_year is not None and year == prev_year + 1 and flag) \
                else (1 if flag else 0)
            best_run = max(best_run, run)
            prev_year = year
        longevity.append({"driver": d, "full_name": g["full_name"].iloc[0],
                          "best_ppr": round(best, 1),
                          "peak_consecutive_seasons": best_run,
                          "career_seasons_8plus_starts": len(g)})
    longevity = pd.DataFrame(longevity).sort_values(
        "peak_consecutive_seasons", ascending=False)
    return {"curve": curve, "peaks": peak_df, "winner_age_by_era": winner_age,
            "debut_age_by_era": debut_age, "longevity": longevity}


# ---------------------------------------------------------------- блок 6
def _two_proportion_test(x1, n1, x2, n2):
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = np.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se if se > 0 else np.nan
    pval = 2 * (1 - stats.norm.cdf(abs(z)))
    se_d = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    ci = ((p1 - p2) - 1.96 * se_d, (p1 - p2) + 1.96 * se_d)
    return {"p1": p1, "p2": p2, "diff": p1 - p2, "z": z, "p_value": pval,
            "ci95_low": ci[0], "ci95_high": ci[1]}


def block6_hypotheses(rr: pd.DataFrame) -> dict:
    # Гипотеза 1: эффект домашнего Гран-при.
    started = rr[rr["started"]]
    home = started[started["home_race"]]
    away = started[~started["home_race"]]
    n_home, n_away = len(home), len(away)

    pod_home = int(home["position_number"].le(3).sum())
    pod_away = int(away["position_number"].le(3).sum())
    pod_test = _two_proportion_test(pod_home, n_home, pod_away, n_away)

    win_home = int(home["position_number"].eq(1).sum())
    win_away = int(away["position_number"].eq(1).sum())
    win_test = _two_proportion_test(win_home, n_home, win_away, n_away)

    # Парный t-тест по позициям (home vs away старты разных гонщиков).
    t, p_t = stats.ttest_ind(home["effective_finish"], away["effective_finish"],
                             equal_var=False)
    home_effect = pd.DataFrame([
        {"metric": "podium_rate", "home": pod_test["p1"], "away": pod_test["p2"],
         "diff_pp": pod_test["diff"] * 100, "ci95_pp":
             (pod_test["ci95_low"] * 100, pod_test["ci95_high"] * 100),
         "z": pod_test["z"], "p_value": pod_test["p_value"]},
        {"metric": "win_rate", "home": win_test["p1"], "away": win_test["p2"],
         "diff_pp": win_test["diff"] * 100, "ci95_pp":
             (win_test["ci95_low"] * 100, win_test["ci95_high"] * 100),
         "z": win_test["z"], "p_value": win_test["p_value"]},
    ])
    home_extra = {"n_home_starts": n_home, "n_away_starts": n_away,
                  "t_test_effective_finish": {"t": round(float(t), 3),
                                              "p_value": float(p_t)},
                  "home_wins": win_home, "away_wins": win_away}

    # Гипотеза 2: правило «очко за быстрый круг» (2019-2022) стимулировало
    # погони за FL — доля гонок с fastest lap скакнула бы в эти годы.
    races = rr[rr["started"]].groupby("race_id").agg(
        year=("year", "first"),
        has_fl=("fastest_lap_flag", "any"),
        n_drivers=("driver_id", "count"),
    ).reset_index()
    def fl_bucket(y):
        if y < 2014:
            return "<2014 (контекст)"
        if y <= 2018:
            return "2014-2018 (без бонуса)"
        if y <= 2022:
            return "2019-2022 (бонус за FL)"
        return "2023+ (бонус отменен)"
    races["bucket"] = races["year"].map(fl_bucket)
    fl_by_bucket = races.groupby("bucket").agg(
        races=("race_id", "count"),
        fl_rate=("has_fl", "mean"),
        fl_per_race=("has_fl", "sum"),
    ).reset_index()
    fl_by_bucket["fl_rate"] = (fl_by_bucket["fl_rate"] * 100).round(1)
    # Сравнение 2014-2018 vs 2019-2022.
    a = races[races["bucket"] == "2014-2018 (без бонуса)"]
    b = races[races["bucket"] == "2019-2022 (бонус за FL)"]
    fl_test = _two_proportion_test(int(a["has_fl"].sum()), len(a),
                                   int(b["has_fl"].sum()), len(b))
    chi2, chi_p, _, _ = stats.chi2_contingency(
        [[int(a["has_fl"].sum()), len(a) - int(a["has_fl"].sum())],
         [int(b["has_fl"].sum()), len(b) - int(b["has_fl"].sum())]])
    return {"home_effect_table": home_effect,
            "home_effect_extra": home_extra,
            "fl_by_bucket": fl_by_bucket,
            "fl_test": {"z": fl_test["z"], "p_value": fl_test["p_value"],
                        "diff_pp": fl_test["diff"] * 100,
                        "chi2": chi2, "chi2_p_value": chi_p}}