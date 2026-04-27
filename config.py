# ╔══════════════════════════════════════════════════════════════╗
# ║  GOUBA SCOUT v12.0 — CONFIGURATION PERSONNELLE              ║
# ╚══════════════════════════════════════════════════════════════╝

# ── TELEGRAM ──────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = "8660756358:AAHxAkPP3I_W2hpYRTqwENdY_zSG8ksnydg"
TELEGRAM_CHAT_ID   = "8051350031"

# ── THE ODDS API ──────────────────────────────────────────────
ODDS_API_KEY = "2f3a13b53d157fe6bb0e870b74d2c4d7b9b991d7844a680137124a83d278bd98"

# ── BOOKMAKER PRÉFÉRÉ ─────────────────────────────────────────
BOOKMAKER_PREF  = "1xbet"
BOOKMAKER_SHARP = "pinnacle"

# ── LIGUES SURVEILLÉES ────────────────────────────────────────
LEAGUES = [
    "soccer_france_ligue1",
    "soccer_england_league1",
    "soccer_spain_la_liga",
    "soccer_germany_bundesliga",
    "soccer_italy_serie_a",
    "soccer_epl",
    "soccer_champions_league",
    "soccer_europa_league",
    "soccer_africa_cup_of_nations",
]

# ── FILTRES D'ANALYSE ─────────────────────────────────────────
EV_MIN        = 0.05
ICP_MIN       = 70.0
KELLY_DIV     = 4
BANKROLL_EUR  = 1000    # ← Change selon ta bankroll réelle
MAX_STAKE_PCT = 0.025

# ── HORAIRES (UTC) ────────────────────────────────────────────
MORNING_SCAN_UTC  = "07:00"
EVENING_SCAN_UTC  = "17:00"
LIVE_INTERVAL_MIN = 5

# ── SEUILS LIVE ───────────────────────────────────────────────
LIVE_EV_MIN       = 0.08
STEAM_THRESHOLD   = 0.08
LIVE_EXPIRY_MIN   = 3

# ── MODÈLE ────────────────────────────────────────────────────
DC_RHO         = -0.13
MONTE_CARLO_N  = 30_000
MAX_GOALS      = 7

# ── LOGS ──────────────────────────────────────────────────────
LOG_FILE  = "gouba_scout.log"
LOG_LEVEL = "INFO"
