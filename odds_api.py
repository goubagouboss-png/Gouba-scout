"""
GOUBA SCOUT v12.0 — Module The Odds API
Récupère cotes pré-match et live pour tous les marchés.
"""
import requests
import logging
from datetime import datetime, timezone
from typing import Optional
import config

log = logging.getLogger("odds_api")

BASE = "https://api.the-odds-api.com/v4"

MARKETS_PREMATCH = [
    "h2h",          # 1X2
    "spreads",      # Asian Handicap
    "totals",       # Over/Under
    "btts",         # BTTS (si dispo)
    "double_chance",# DC 1X / X2 / 12
]

MARKETS_LIVE = ["h2h", "totals", "spreads"]


def _get(endpoint: str, params: dict) -> Optional[dict]:
    params["apiKey"] = config.ODDS_API_KEY
    try:
        r = requests.get(f"{BASE}{endpoint}", params=params, timeout=15)
        r.raise_for_status()
        remaining = r.headers.get("x-requests-remaining", "?")
        log.debug(f"Odds API — {endpoint} | Requêtes restantes: {remaining}")
        return r.json()
    except requests.RequestException as e:
        log.error(f"Odds API erreur: {e}")
        return None


def get_today_events(sport: str) -> list[dict]:
    """Retourne tous les événements du jour pour un sport donné."""
    now = datetime.now(timezone.utc)
    data = _get(f"/sports/{sport}/odds", {
        "regions": "eu",
        "markets": ",".join(MARKETS_PREMATCH),
        "oddsFormat": "decimal",
        "dateFormat": "iso",
        "commenceTimeFrom": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    return data if isinstance(data, list) else []


def get_live_events(sport: str) -> list[dict]:
    """Retourne les événements en cours (live)."""
    data = _get(f"/sports/{sport}/odds-live", {
        "regions": "eu",
        "markets": ",".join(MARKETS_LIVE),
        "oddsFormat": "decimal",
        "dateFormat": "iso",
    })
    return data if isinstance(data, list) else []


def get_event_scores(sport: str) -> list[dict]:
    """Retourne les scores live."""
    data = _get(f"/sports/{sport}/scores", {
        "daysFrom": 1,
        "dateFormat": "iso",
    })
    return data if isinstance(data, list) else []


def extract_bookmaker_odds(event: dict, book_key: str = None) -> dict:
    """
    Extrait les cotes d'un bookmaker spécifique (ou le meilleur disponible).
    Retourne un dict avec : h2h, totals, spreads, btts, double_chance.
    """
    if book_key is None:
        book_key = config.BOOKMAKER_PREF

    result = {
        "h2h": None,        # [cote_home, cote_draw, cote_away]
        "totals": None,     # {"over": cote, "under": cote, "point": 2.5}
        "spreads": None,    # {"home": cote, "away": cote, "point": 0.0}
        "btts": None,       # {"yes": cote, "no": cote}
        "double_chance": None,  # {"1X": cote, "X2": cote, "12": cote}
        "bookmaker": book_key,
    }

    bookmakers = event.get("bookmakers", [])

    # Priorité : bookmaker préféré → sharp → premier dispo
    priority = [book_key, config.BOOKMAKER_SHARP]
    found_book = None
    for bk in bookmakers:
        if bk.get("key") in priority:
            found_book = bk
            if bk.get("key") == book_key:
                break
    if not found_book and bookmakers:
        found_book = bookmakers[0]
    if not found_book:
        return result

    result["bookmaker"] = found_book.get("key", book_key)

    for market in found_book.get("markets", []):
        key = market.get("key")
        outcomes = market.get("outcomes", [])

        if key == "h2h" and len(outcomes) >= 2:
            mapping = {o["name"]: o["price"] for o in outcomes}
            teams = event.get("home_team", ""), event.get("away_team", "")
            result["h2h"] = [
                mapping.get(teams[0], 0),
                mapping.get("Draw", 0),
                mapping.get(teams[1], 0),
            ]

        elif key == "totals" and len(outcomes) >= 2:
            over_o = next((o for o in outcomes if o["name"] == "Over"), None)
            under_o = next((o for o in outcomes if o["name"] == "Under"), None)
            if over_o and under_o:
                result["totals"] = {
                    "over": over_o["price"],
                    "under": under_o["price"],
                    "point": over_o.get("point", 2.5),
                }

        elif key == "spreads" and len(outcomes) >= 2:
            home_o = next((o for o in outcomes if o["name"] == event.get("home_team")), None)
            away_o = next((o for o in outcomes if o["name"] == event.get("away_team")), None)
            if home_o and away_o:
                result["spreads"] = {
                    "home": home_o["price"],
                    "away": away_o["price"],
                    "point": home_o.get("point", 0.0),
                }

        elif key == "btts":
            mapping = {o["name"].lower(): o["price"] for o in outcomes}
            if "yes" in mapping and "no" in mapping:
                result["btts"] = {"yes": mapping["yes"], "no": mapping["no"]}

        elif key == "double_chance":
            mapping = {o["name"]: o["price"] for o in outcomes}
            result["double_chance"] = {
                "1X": mapping.get("Home or Draw", 0),
                "X2": mapping.get("Away or Draw", 0),
                "12": mapping.get("Home or Away", 0),
            }

    return result


def get_pinnacle_line(event: dict) -> Optional[dict]:
    """Récupère spécifiquement la ligne Pinnacle pour le CLV."""
    return extract_bookmaker_odds(event, "pinnacle")


def detect_steam_move(prev_odds: dict, curr_odds: dict) -> Optional[dict]:
    """
    Compare deux snapshots de cotes pour détecter un steam move.
    Retourne l'alerte si le mouvement dépasse le seuil.
    """
    if not prev_odds.get("h2h") or not curr_odds.get("h2h"):
        return None

    alerts = []
    labels = ["V1", "Nul", "V2"]
    for i, label in enumerate(labels):
        prev = prev_odds["h2h"][i]
        curr = curr_odds["h2h"][i]
        if prev and curr and prev > 0:
            move = (curr - prev) / prev
            if abs(move) >= config.STEAM_THRESHOLD:
                direction = "▼" if move < 0 else "▲"
                alerts.append({
                    "market": f"1X2 {label}",
                    "prev": prev,
                    "curr": curr,
                    "move_pct": round(move * 100, 1),
                    "direction": direction,
                    "signal": "SHARP ↓" if move < -0.08 else "STEAM",
                })

    return alerts if alerts else None
