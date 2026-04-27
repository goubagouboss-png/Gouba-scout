"""
GOUBA SCOUT v12.0 — Moteur d'Analyse Probabiliste
Modèle Dixon-Coles + Monte Carlo + EV + Kelly
"""
import math
import random
import logging
from typing import Optional
import config

log = logging.getLogger("analyzer")

# ═══════════════════════════════════════════════════════════════
# LEAGUE AVERAGES (moyennes saisonnières 2025-2026)
# Mises à jour manuellement ou via scraping stats-apis
# ═══════════════════════════════════════════════════════════════
LEAGUE_AVG_GOALS = {
    "soccer_france_ligue1":        2.65,
    "soccer_england_league1":      2.55,
    "soccer_spain_la_liga":        2.70,
    "soccer_germany_bundesliga":   2.90,
    "soccer_italy_serie_a":        2.60,
    "soccer_epl":                  2.75,
    "soccer_champions_league":     2.80,
    "soccer_europa_league":        2.70,
    "default":                     2.65,
}

HOME_ADV = 1.12   # facteur d'avantage domicile (standard)


# ═══════════════════════════════════════════════════════════════
# DISTRIBUTION DE POISSON
# ═══════════════════════════════════════════════════════════════
def poisson_pmf(lam: float, k: int) -> float:
    if lam <= 0 or k < 0:
        return 0.0
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


# ═══════════════════════════════════════════════════════════════
# CORRECTION DIXON-COLES (biais scores faibles)
# ═══════════════════════════════════════════════════════════════
def dc_correction(i: int, j: int, lam1: float, lam2: float,
                   rho: float = config.DC_RHO) -> float:
    if i == 0 and j == 0:
        return 1 - lam1 * lam2 * rho
    elif i == 1 and j == 0:
        return 1 + lam2 * rho
    elif i == 0 and j == 1:
        return 1 + lam1 * rho
    elif i == 1 and j == 1:
        return 1 - rho
    return 1.0


# ═══════════════════════════════════════════════════════════════
# MATRICE DE PROBABILITÉS (Poisson × DC)
# ═══════════════════════════════════════════════════════════════
def build_score_matrix(lam1: float, lam2: float,
                        max_g: int = config.MAX_GOALS) -> list[list[float]]:
    """Retourne matrice[i][j] = P(equipe1 marque i, equipe2 marque j)."""
    matrix = []
    total = 0.0
    for i in range(max_g + 1):
        row = []
        for j in range(max_g + 1):
            p = (poisson_pmf(lam1, i)
                 * poisson_pmf(lam2, j)
                 * dc_correction(i, j, lam1, lam2))
            row.append(p)
            total += p
        matrix.append(row)
    # normalisation
    if total > 0:
        matrix = [[v / total for v in row] for row in matrix]
    return matrix


# ═══════════════════════════════════════════════════════════════
# PROBABILITÉS DÉRIVÉES
# ═══════════════════════════════════════════════════════════════
def derive_probs(matrix: list[list[float]]) -> dict:
    max_g = len(matrix) - 1
    p = {
        "V1": 0.0, "X": 0.0, "V2": 0.0,
        "O15": 0.0, "O25": 0.0, "O35": 0.0, "O45": 0.0,
        "U15": 0.0, "U25": 0.0, "U35": 0.0, "U45": 0.0,
        "BTTS": 0.0, "BTTS_NO": 0.0,
        "CS_1_0": 0.0, "CS_2_0": 0.0, "CS_2_1": 0.0,
        "CS_0_1": 0.0, "CS_0_2": 0.0, "CS_1_1": 0.0,
        "Eq1_O05": 0.0, "Eq1_O15": 0.0, "Eq2_O05": 0.0, "Eq2_O15": 0.0,
        "DC_1X": 0.0, "DC_X2": 0.0, "DC_12": 0.0,
        "DNB_1": 0.0, "DNB_2": 0.0,
        "scores": {},
    }

    for i in range(max_g + 1):
        for j in range(max_g + 1):
            v = matrix[i][j]
            total_g = i + j

            # 1X2
            if i > j:   p["V1"] += v
            elif i == j: p["X"] += v
            else:        p["V2"] += v

            # Totaux
            if total_g > 0.5: p["O05"] = p.get("O05", 0) + v
            if total_g > 1.5: p["O15"] += v
            if total_g > 2.5: p["O25"] += v
            if total_g > 3.5: p["O35"] += v
            if total_g > 4.5: p["O45"] += v
            if total_g < 1.5: p["U15"] += v
            if total_g < 2.5: p["U25"] += v
            if total_g < 3.5: p["U35"] += v
            if total_g < 4.5: p["U45"] += v

            # BTTS
            if i > 0 and j > 0: p["BTTS"] += v
            if i == 0 or j == 0: p["BTTS_NO"] += v

            # Clean sheets classiques
            key = f"CS_{i}_{j}"
            if key in p: p[key] += v

            # Totaux par équipe
            if i > 0:   p["Eq1_O05"] += v
            if i > 1:   p["Eq1_O15"] += v
            if j > 0:   p["Eq2_O05"] += v
            if j > 1:   p["Eq2_O15"] += v

            # Double chance
            if i >= j:  p["DC_1X"] += v
            if j >= i:  p["DC_X2"] += v
            if i != j:  p["DC_12"] += v

            # DNB (Draw No Bet)
            if i > j:   p["DNB_1"] += v
            if j > i:   p["DNB_2"] += v

            # Top scores pour affichage
            if total_g <= 5:
                p["scores"][f"{i}-{j}"] = p["scores"].get(f"{i}-{j}", 0) + v

    return p


# ═══════════════════════════════════════════════════════════════
# MONTE CARLO (30 000 simulations)
# ═══════════════════════════════════════════════════════════════
def monte_carlo(lam1: float, lam2: float, n: int = config.MONTE_CARLO_N) -> dict:
    """Simule N matchs et retourne les fréquences."""
    counts = {"V1": 0, "X": 0, "V2": 0, "O25": 0, "BTTS": 0, "O35": 0}

    def rand_poisson(lam):
        L, k, p = math.exp(-lam), 0, 1.0
        while p > L:
            k += 1
            p *= random.random()
        return k - 1

    for _ in range(n):
        g1 = rand_poisson(lam1)
        g2 = rand_poisson(lam2)
        if g1 > g2:   counts["V1"] += 1
        elif g1 == g2: counts["X"] += 1
        else:          counts["V2"] += 1
        if g1 + g2 > 2.5: counts["O25"] += 1
        if g1 + g2 > 3.5: counts["O35"] += 1
        if g1 > 0 and g2 > 0: counts["BTTS"] += 1

    return {k: round(v / n, 4) for k, v in counts.items()}


# ═══════════════════════════════════════════════════════════════
# ELO (rapide)
# ═══════════════════════════════════════════════════════════════
def elo_prob(elo1: float, elo2: float, home_adv: float = 65.0) -> dict:
    """Probabilité victoire selon Elo (avec avantage domicile)."""
    elo1_h = elo1 + home_adv
    e = 1 / (1 + 10 ** ((elo2 - elo1_h) / 400))
    # approximation nul : ~25% pondéré par l'écart
    draw_rate = 0.25 * (1 - abs(e - 0.5) * 1.5)
    draw_rate = max(0.10, min(0.35, draw_rate))
    return {
        "V1": round(e - draw_rate / 2, 4),
        "X": round(draw_rate, 4),
        "V2": round(1 - e - draw_rate / 2, 4),
    }


# ═══════════════════════════════════════════════════════════════
# POWER RATING SYSTEM (méthode syndicats asiatiques)
# ═══════════════════════════════════════════════════════════════
def power_rating_prob(stats1: dict, stats2: dict) -> dict:
    """stats = {xg, xga, ppg}"""
    xg1  = stats1.get("xg", 1.3)
    xga1 = stats1.get("xga", 1.1)
    ppg1 = stats1.get("ppg", 1.5)
    xg2  = stats2.get("xg", 1.1)
    xga2 = stats2.get("xga", 1.3)
    ppg2 = stats2.get("ppg", 1.2)

    prs1 = (xg1 * 0.4 + xga1 * 0.3 + ppg1 * 0.3) * HOME_ADV
    prs2 = (xg2 * 0.4 + xga2 * 0.3 + ppg2 * 0.3)
    total = prs1 + prs2
    return {
        "V1": round(prs1 / total, 4) if total > 0 else 0.5,
        "V2": round(prs2 / total, 4) if total > 0 else 0.5,
    }


# ═══════════════════════════════════════════════════════════════
# CALCUL EV
# ═══════════════════════════════════════════════════════════════
def compute_ev(prob_model: float, odds_bk: float) -> float:
    """Expected Value = prob_modele × cote - 1."""
    if odds_bk <= 1.0 or prob_model <= 0:
        return -999.0
    return round(prob_model * odds_bk - 1, 4)


def true_prob_from_odds(odds: float, vig: float = 0.0) -> float:
    """Probabilité implicite nettoyée de la vig."""
    if odds <= 1.0:
        return 0.0
    raw = 1 / odds
    return round(raw / (1 + vig), 4) if vig > 0 else raw


def compute_vig(odds_list: list[float]) -> float:
    """Overround = Σ(1/cote) - 1."""
    probs = [1 / o for o in odds_list if o > 1.0]
    return round(sum(probs) - 1.0, 4)


# ═══════════════════════════════════════════════════════════════
# KELLY / 4
# ═══════════════════════════════════════════════════════════════
def kelly_stake(prob: float, odds: float,
                div: int = config.KELLY_DIV) -> float:
    """Kelly/N en % de bankroll."""
    b = odds - 1
    q = 1 - prob
    k = (b * prob - q) / b
    k = max(0.0, k)
    return round(k / div * 100, 2)  # en %


# ═══════════════════════════════════════════════════════════════
# ANALYSE PRINCIPALE D'UN MATCH
# ═══════════════════════════════════════════════════════════════
def analyze_match(
    team1: str, team2: str,
    sport: str,
    bk_odds: dict,         # résultat de odds_api.extract_bookmaker_odds()
    stats1: Optional[dict] = None,
    stats2: Optional[dict] = None,
    elo1: float = 1500.0,
    elo2: float = 1500.0,
) -> dict:
    """
    Analyse complète : Dixon-Coles + Monte Carlo + ELO + PRS + EV + Kelly.
    Retourne un dict structuré avec toutes les recommandations.
    """
    if stats1 is None:
        stats1 = {}
    if stats2 is None:
        stats2 = {}

    moy = LEAGUE_AVG_GOALS.get(sport, LEAGUE_AVG_GOALS["default"])

    # ── λ de base Dixon-Coles ─────────────────────────────────
    att_dom = stats1.get("att_dom", moy * HOME_ADV)
    def_dom = stats1.get("def_dom", moy)
    att_ext = stats2.get("att_ext", moy / HOME_ADV)
    def_ext = stats2.get("def_ext", moy)

    alpha1 = att_dom / moy
    beta2  = def_ext / moy
    lam1   = alpha1 * beta2 * moy

    alpha2 = att_ext / moy
    beta1  = def_dom / moy
    lam2   = alpha2 * beta1 * moy

    # ── Lucky Factor (LGR) ────────────────────────────────────
    lgr1 = stats1.get("lgr", 1.0)   # buts/xG
    lgr2 = stats2.get("lgr", 1.0)
    if lgr1 > 1.4:
        lam1 *= 0.88
        log.info(f"Lucky Factor Eq1 ({lgr1:.2f}) → λ1 × 0.88")
    if lgr2 > 1.4:
        lam2 *= 0.88
        log.info(f"Lucky Factor Eq2 ({lgr2:.2f}) → λ2 × 0.88")

    # ── Facteur fatigue ───────────────────────────────────────
    rest1 = stats1.get("rest_days", 7)
    rest2 = stats2.get("rest_days", 7)
    def fatigue_factor(d):
        if d <= 3:  return 0.87
        if d == 4:  return 0.94
        if d >= 10: return 0.97
        return 1.0

    lam1 *= fatigue_factor(rest1)
    lam2 *= fatigue_factor(rest2)

    # ── Absences ──────────────────────────────────────────────
    for pos, factor in stats1.get("absences", {}).items():
        lam1 *= factor
    for pos, factor in stats2.get("absences", {}).items():
        lam2 *= factor

    # ── xGOT ─────────────────────────────────────────────────
    xgot1 = stats1.get("xgot_ratio", 1.0)
    xgot2 = stats2.get("xgot_ratio", 1.0)
    if xgot1 > 1.2:   lam1 *= 1.10
    elif xgot1 < 0.8: lam1 *= 0.90
    if xgot2 > 1.2:   lam2 *= 1.10
    elif xgot2 < 0.8: lam2 *= 0.90

    lam1 = max(0.1, round(lam1, 3))
    lam2 = max(0.1, round(lam2, 3))

    # ── Matrices et probabilités ──────────────────────────────
    matrix = build_score_matrix(lam1, lam2)
    probs  = derive_probs(matrix)
    mc     = monte_carlo(lam1, lam2)
    elo_p  = elo_prob(elo1, elo2)
    prs_p  = power_rating_prob(stats1, stats2)

    # ── Consensus ─────────────────────────────────────────────
    con_v1 = round(
        probs["V1"] * 0.35 + mc["V1"] * 0.30 +
        elo_p["V1"] * 0.20 + prs_p["V1"] * 0.15, 4)
    con_v2 = round(
        probs["V2"] * 0.35 + mc["V2"] * 0.30 +
        elo_p["V2"] * 0.20 + prs_p["V2"] * 0.15, 4)
    con_x  = round(1 - con_v1 - con_v2, 4)
    con_o25 = round(probs["O25"] * 0.60 + mc["O25"] * 0.40, 4)
    con_btts = round(probs["BTTS"] * 0.60 + mc["BTTS"] * 0.40, 4)

    # ── Divergence inter-modèles ──────────────────────────────
    v1_vals = [probs["V1"], mc["V1"], elo_p["V1"]]
    divergence = max(v1_vals) - min(v1_vals)
    div_label = (
        "FAIBLE" if divergence < 0.15
        else "MODÉRÉE" if divergence < 0.30
        else "FORTE"
    )

    # ── EV et filtrage ────────────────────────────────────────
    h2h = bk_odds.get("h2h")
    tot = bk_odds.get("totals")
    btts_o = bk_odds.get("btts")
    dc_o = bk_odds.get("double_chance")

    candidates = []

    def _add(market, prob, odds, label):
        if not odds or odds <= 1.0:
            return
        ev = compute_ev(prob, odds)
        vig_h2h = compute_vig(h2h) if h2h else 0.0
        icp = _compute_icp(
            prob_poisson=probs.get("V1" if "V1" in market else "V2", prob),
            prob_mc=mc.get("V1" if "V1" in market else "V2", prob),
            ev=ev,
            divergence=div_label,
        )
        candidates.append({
            "market": market,
            "label": label,
            "prob_model": prob,
            "odds": odds,
            "ev": ev,
            "icp": icp,
            "kelly_pct": kelly_stake(prob, odds),
            "vig": vig_h2h,
            "passes": ev >= config.EV_MIN and icp >= config.ICP_MIN,
        })

    if h2h and len(h2h) == 3:
        _add("1X2 V1", con_v1, h2h[0], f"Victoire {team1}")
        _add("1X2 X",  con_x,  h2h[1], "Match Nul")
        _add("1X2 V2", con_v2, h2h[2], f"Victoire {team2}")

    if dc_o:
        _add("DC 1X", probs["DC_1X"], dc_o.get("1X", 0), f"{team1} ou Nul")
        _add("DC X2", probs["DC_X2"], dc_o.get("X2", 0), f"Nul ou {team2}")
        _add("DC 12", probs["DC_12"], dc_o.get("12", 0), f"{team1} ou {team2}")

    if tot:
        pt = tot.get("point", 2.5)
        pover_key = f"O{int(pt*10)}".replace(".", "")
        pover = probs.get(f"O{str(pt).replace('.','')[0]}5", con_o25)
        _add(f"Over {pt}",  pover,        tot["over"],  f"Plus de {pt} buts")
        _add(f"Under {pt}", 1 - pover,    tot["under"], f"Moins de {pt} buts")

    if btts_o:
        _add("BTTS Oui", con_btts,     btts_o["yes"], "Les deux équipes marquent")
        _add("BTTS Non", 1 - con_btts, btts_o["no"],  "Au moins 1 équipe ne marque pas")

    # ── DNB via DC ────────────────────────────────────────────
    if h2h and len(h2h) == 3 and h2h[0] and h2h[2]:
        dnb1_odds = 1 / (con_v1 / (con_v1 + con_x)) if (con_v1 + con_x) > 0 else 0
        _add("DNB Eq1", con_v1 / (con_v1 + con_x), dnb1_odds,
             f"DNB {team1} (rembours. si nul)")

    # Tri par EV décroissant
    candidates.sort(key=lambda c: c["ev"], reverse=True)

    # Top scores
    top_scores = sorted(
        probs["scores"].items(), key=lambda x: x[1], reverse=True
    )[:6]

    return {
        "team1": team1,
        "team2": team2,
        "lam1": lam1,
        "lam2": lam2,
        "probs": {
            "V1": con_v1, "X": con_x, "V2": con_v2,
            "O25": con_o25, "BTTS": con_btts,
            "O35": probs["O35"],
        },
        "models": {
            "poisson": {"V1": probs["V1"], "X": probs["X"], "V2": probs["V2"],
                        "O25": probs["O25"]},
            "monte_carlo": mc,
            "elo": elo_p,
            "prs": prs_p,
            "consensus": {"V1": con_v1, "X": con_x, "V2": con_v2, "O25": con_o25},
        },
        "divergence": div_label,
        "candidates": candidates,
        "validated": [c for c in candidates if c["passes"]],
        "top_scores": top_scores,
        "lgr1": lgr1,
        "lgr2": lgr2,
    }


def _compute_icp(prob_poisson: float, prob_mc: float,
                  ev: float, divergence: str) -> float:
    """
    Indice de Confiance Probabiliste simplifié.
    Dans la version complète, intègre CLV, Steam, RLM, etc.
    """
    base = (prob_poisson * 0.40 + prob_mc * 0.35 + min(ev * 2, 0.25)) * 100

    # Pénalité divergence
    if divergence == "FORTE":    base *= 0.85
    elif divergence == "MODÉRÉE": base *= 0.93

    # Bonus EV
    if ev >= 0.10:  base = min(base * 1.08, 95)
    elif ev < 0.05: base *= 0.90

    return round(min(max(base, 0), 100), 1)


# ═══════════════════════════════════════════════════════════════
# ANALYSE LIVE (λ résiduel)
# ═══════════════════════════════════════════════════════════════
def analyze_live(
    team1: str, team2: str,
    score1: int, score2: int,
    minute: int,
    red1: int = 0, red2: int = 0,
    lam1_pre: float = 1.3, lam2_pre: float = 1.1,
    bk_odds: Optional[dict] = None,
) -> dict:
    """Recalcule les λ résiduels pour le temps restant."""
    rem = max(0, 90 - minute)
    time_fac = rem / 90

    # Facteur score
    diff1 = score1 - score2
    score_fac1 = 0.52 if diff1 >= 2 else (1.38 if diff1 <= -1 else 1.0)
    score_fac2 = 0.52 if diff1 <= -2 else (1.38 if diff1 >= 1 else 1.0)

    # Facteur rouge
    rouge_fac1 = 0.60 ** red1 if minute < 60 else 0.72 ** red1
    rouge_fac2 = 0.60 ** red2 if minute < 60 else 0.72 ** red2

    lam1_r = round(lam1_pre * time_fac * score_fac1 * rouge_fac1, 3)
    lam2_r = round(lam2_pre * time_fac * score_fac2 * rouge_fac2, 3)

    matrix = build_score_matrix(lam1_r, lam2_r)
    probs  = derive_probs(matrix)

    # Probabilités du score final (en ajoutant le score actuel)
    final_probs = {}
    max_g = config.MAX_GOALS
    for i in range(max_g + 1):
        for j in range(max_g + 1):
            key = f"{score1+i}-{score2+j}"
            final_probs[key] = final_probs.get(key, 0) + matrix[i][j]

    top_scores = sorted(final_probs.items(), key=lambda x: x[1], reverse=True)[:5]

    candidates = []
    if bk_odds and bk_odds.get("h2h") and len(bk_odds["h2h"]) == 3:
        h2h = bk_odds["h2h"]
        for market, prob, odds, label in [
            ("1X2 V1", probs["V1"], h2h[0], f"{team1}"),
            ("1X2 X",  probs["X"],  h2h[1], "Nul"),
            ("1X2 V2", probs["V2"], h2h[2], f"{team2}"),
            ("Over 0.5 rest.", probs.get("O05", 0.8), 1.30, "+1 but restant"),
            ("Over 1.5 rest.", probs["O15"], 1.80, "+2 buts restants"),
            ("BTTS rest.", probs["BTTS"], 1.90, "Les 2 équipes marquent encore"),
        ]:
            if odds > 1.0:
                ev = compute_ev(prob, odds)
                if ev >= config.LIVE_EV_MIN:
                    candidates.append({
                        "market": market,
                        "label": label,
                        "prob_model": prob,
                        "odds": odds,
                        "ev": ev,
                        "kelly_pct": kelly_stake(prob, odds),
                        "expiry_min": minute + config.LIVE_EXPIRY_MIN,
                        "passes": True,
                    })

    return {
        "team1": team1,
        "team2": team2,
        "score1": score1,
        "score2": score2,
        "minute": minute,
        "rem": rem,
        "lam1_residual": lam1_r,
        "lam2_residual": lam2_r,
        "probs": probs,
        "top_scores": top_scores,
        "validated_live": candidates,
    }
