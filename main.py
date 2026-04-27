"""
GOUBA SCOUT v12.0 — Orchestrateur 24h/24
Planifie les scans, analyse les matchs, surveille le live, envoie sur Telegram.
"""
import schedule
import time
import logging
import logging.handlers
from datetime import datetime, timezone
from typing import Optional

import config
import odds_api
import analyzer
import telegram_sender as tg

# ═══════════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════════
def setup_logging():
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handlers = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(
            config.LOG_FILE, maxBytes=5_000_000, backupCount=3
        ),
    ]
    for h in handlers:
        h.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))
    for h in handlers:
        root.addHandler(h)

log = logging.getLogger("scheduler")

# ═══════════════════════════════════════════════════════════════
# ÉTAT GLOBAL (suivi des cotes précédentes pour steam detection)
# ═══════════════════════════════════════════════════════════════
_prev_odds_cache: dict[str, dict] = {}     # event_id → odds snapshot
_analyzed_events: set[str] = set()         # évite les doublons
_daily_picks: list[dict] = []              # picks validés du jour


# ═══════════════════════════════════════════════════════════════
# ANALYSE D'UN SEUL ÉVÉNEMENT
# ═══════════════════════════════════════════════════════════════
def _analyze_event(event: dict, sport: str, is_live: bool = False) -> Optional[dict]:
    event_id = event.get("id", "")
    t1 = event.get("home_team", "Équipe 1")
    t2 = event.get("away_team", "Équipe 2")

    # Extraction des cotes
    bk_odds = odds_api.extract_bookmaker_odds(event)

    if not bk_odds.get("h2h"):
        log.debug(f"Pas de cotes H2H pour {t1} vs {t2} — ignoré")
        return None

    # Heure du match
    commence = event.get("commence_time", "")
    match_time = ""
    if commence:
        try:
            dt = datetime.fromisoformat(commence.replace("Z", "+00:00"))
            match_time = dt.strftime("%d/%m %H:%M")
        except Exception:
            pass

    # Steam detection (comparaison avec snapshot précédent)
    steam_alerts = None
    if event_id in _prev_odds_cache:
        steam_alerts = odds_api.detect_steam_move(
            _prev_odds_cache[event_id], bk_odds
        )
        if steam_alerts:
            msg = tg.fmt_steam_alert(t1, t2, steam_alerts)
            tg.send_message(msg)
            log.warning(f"🚨 STEAM {t1} vs {t2}: {steam_alerts}")

    # Sauvegarde snapshot
    _prev_odds_cache[event_id] = bk_odds

    if is_live:
        return None  # le live est traité séparément via scores

    # Analyse pré-match
    try:
        result = analyzer.analyze_match(
            team1=t1, team2=t2,
            sport=sport,
            bk_odds=bk_odds,
            # stats avancées : à remplir via API stats (fbref, understat, etc.)
            # En production, brancher ici une base de données ou un scraper
            stats1={},
            stats2={},
        )
    except Exception as e:
        log.error(f"Erreur analyse {t1} vs {t2}: {e}", exc_info=True)
        return None

    # Formatage et envoi Telegram si au moins 1 pari validé
    if result["validated"]:
        msg = tg.fmt_pre_match(result, match_time)
        tg.send_message(msg)
        log.info(
            f"✅ {t1} vs {t2} — {len(result['validated'])} pari(s) envoyé(s)"
        )

        # Ajout aux picks du jour
        for c in result["validated"]:
            _daily_picks.append({
                "match": f"{t1} vs {t2}",
                **c,
            })
    else:
        log.info(f"⛔ {t1} vs {t2} — Aucun edge (divergence: {result['divergence']})")

    return result


# ═══════════════════════════════════════════════════════════════
# SCAN PRÉ-MATCH (matin + soir)
# ═══════════════════════════════════════════════════════════════
def scan_prematch():
    log.info("═" * 50)
    log.info("🌐 SCAN PRÉ-MATCH DÉMARRÉ")
    log.info("═" * 50)

    total_matches = 0
    total_validated = 0

    tg.send_message(
        f"🔍 <b>SCAN PRÉ-MATCH DÉMARRÉ</b>\n"
        f"📅 {datetime.now().strftime('%d/%m/%Y %H:%M')}\n"
        f"Ligues: <b>{len(config.LEAGUES)}</b>"
    )

    for sport in config.LEAGUES:
        log.info(f"Analyse ligue: {sport}")
        events = odds_api.get_today_events(sport)

        if not events:
            log.info(f"  → Pas d'événements pour {sport}")
            continue

        log.info(f"  → {len(events)} match(s) trouvé(s)")
        total_matches += len(events)

        for event in events:
            eid = event.get("id", "")
            if eid in _analyzed_events:
                continue
            _analyzed_events.add(eid)

            result = _analyze_event(event, sport)
            if result and result["validated"]:
                total_validated += len(result["validated"])

            time.sleep(0.5)  # anti-spam API

    # Résumé quotidien
    summary = tg.fmt_daily_summary(total_matches, total_validated, _daily_picks)
    tg.send_message(summary)

    log.info(
        f"✅ Scan terminé — {total_matches} matchs · {total_validated} paris validés"
    )


# ═══════════════════════════════════════════════════════════════
# SURVEILLANCE LIVE
# ═══════════════════════════════════════════════════════════════
def scan_live():
    log.debug("🔴 Scan LIVE en cours...")

    for sport in config.LEAGUES:
        live_events = odds_api.get_live_events(sport)
        scores_data = odds_api.get_event_scores(sport)

        # Index scores par id
        scores_index = {s["id"]: s for s in scores_data}

        for event in live_events:
            eid = event.get("id", "")
            t1 = event.get("home_team", "Eq1")
            t2 = event.get("away_team", "Eq2")

            # Récupération score live
            score_info = scores_index.get(eid, {})
            scores_list = score_info.get("scores", [])

            s1, s2, minute = 0, 0, 45
            for sc in scores_list:
                if sc.get("name") == t1:
                    s1 = int(sc.get("score", 0))
                elif sc.get("name") == t2:
                    s2 = int(sc.get("score", 0))

            # Estimation minute (The Odds API ne donne pas toujours la minute)
            # En production : brancher un data provider live (sportradar, etc.)
            completed = score_info.get("completed", False)
            if completed:
                continue

            bk_odds = odds_api.extract_bookmaker_odds(event)

            # Récupère les λ pré-match si on a analysé ce match
            lam1_pre = 1.3
            lam2_pre = 1.1

            try:
                live_result = analyzer.analyze_live(
                    team1=t1, team2=t2,
                    score1=s1, score2=s2,
                    minute=minute,
                    lam1_pre=lam1_pre, lam2_pre=lam2_pre,
                    bk_odds=bk_odds,
                )
            except Exception as e:
                log.error(f"Erreur live {t1} vs {t2}: {e}")
                continue

            if live_result["validated_live"]:
                msg = tg.fmt_live_alert(live_result)
                tg.send_message(msg)
                log.info(
                    f"🔴 LIVE {t1} {s1}-{s2} {t2} — "
                    f"{len(live_result['validated_live'])} opportunité(s)"
                )

            # Steam check live
            if eid in _prev_odds_cache and bk_odds.get("h2h"):
                steam = odds_api.detect_steam_move(_prev_odds_cache[eid], bk_odds)
                if steam:
                    msg = tg.fmt_steam_alert(t1, t2, steam)
                    tg.send_message(msg)

            _prev_odds_cache[eid] = bk_odds
            time.sleep(0.3)


# ═══════════════════════════════════════════════════════════════
# RESET QUOTIDIEN
# ═══════════════════════════════════════════════════════════════
def daily_reset():
    global _daily_picks
    _daily_picks = []
    _analyzed_events.clear()
    log.info("🔄 Reset quotidien effectué — Nouveau jour d'analyse")
    tg.send_message(
        "🔄 <b>Nouveau jour — GOUBA SCOUT réinitialisé</b>\n"
        f"📅 {datetime.now().strftime('%d/%m/%Y')}\n"
        "Prêt pour les analyses du jour."
    )


# ═══════════════════════════════════════════════════════════════
# MAIN — DÉMARRAGE 24H/24
# ═══════════════════════════════════════════════════════════════
def main():
    setup_logging()
    log.info("╔══════════════════════════════════════════╗")
    log.info("║  GOUBA SCOUT v12.0 — DÉMARRAGE          ║")
    log.info("╚══════════════════════════════════════════╝")

    # Test connexion Telegram
    if not tg.test_connection():
        log.critical("❌ Impossible de joindre Telegram — Vérifier TELEGRAM_BOT_TOKEN")
        return

    # Scan immédiat au démarrage
    scan_prematch()

    # ── PLANIFICATION ─────────────────────────────────────────
    # Scan pré-match matin (ex: 07:00 UTC)
    schedule.every().day.at(config.MORNING_SCAN_UTC).do(scan_prematch)

    # Scan pré-match soir (ex: 17:00 UTC)
    schedule.every().day.at(config.EVENING_SCAN_UTC).do(scan_prematch)

    # Surveillance live toutes les N minutes
    schedule.every(config.LIVE_INTERVAL_MIN).minutes.do(scan_live)

    # Reset à minuit UTC
    schedule.every().day.at("00:01").do(daily_reset)

    log.info(
        f"📅 Planification active:\n"
        f"   Scan matin: {config.MORNING_SCAN_UTC} UTC\n"
        f"   Scan soir:  {config.EVENING_SCAN_UTC} UTC\n"
        f"   Live:       toutes les {config.LIVE_INTERVAL_MIN} min\n"
        f"   Ligues:     {len(config.LEAGUES)}"
    )

    # ── BOUCLE INFINIE ────────────────────────────────────────
    while True:
        try:
            schedule.run_pending()
            time.sleep(30)
        except KeyboardInterrupt:
            log.info("🛑 Arrêt manuel du bot.")
            tg.send_message("🛑 <b>GOUBA SCOUT arrêté manuellement.</b>")
            break
        except Exception as e:
            log.error(f"Erreur boucle principale: {e}", exc_info=True)
            tg.send_message(f"⚠️ <b>Erreur bot:</b> <code>{str(e)[:200]}</code>")
            time.sleep(60)  # pause avant de réessayer


if __name__ == "__main__":
    main()
