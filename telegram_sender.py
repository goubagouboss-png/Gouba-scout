"""
GOUBA SCOUT v12.0 — Telegram Sender
Formate et envoie les analyses directement sur ton bot Telegram.
"""
import requests
import logging
from datetime import datetime
import config

log = logging.getLogger("telegram")

TG_URL = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"


# ═══════════════════════════════════════════════════════════════
# ENVOI BRUT
# ═══════════════════════════════════════════════════════════════
def send_message(text: str, parse_mode: str = "HTML",
                  chat_id: str = None, disable_preview: bool = True) -> bool:
    if not chat_id:
        chat_id = config.TELEGRAM_CHAT_ID
    try:
        r = requests.post(f"{TG_URL}/sendMessage", json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_preview,
        }, timeout=15)
        if not r.ok:
            log.error(f"Telegram erreur: {r.status_code} — {r.text[:200]}")
        return r.ok
    except Exception as e:
        log.error(f"Telegram exception: {e}")
        return False


def send_photo(image_url: str, caption: str = "") -> bool:
    try:
        r = requests.post(f"{TG_URL}/sendPhoto", json={
            "chat_id": config.TELEGRAM_CHAT_ID,
            "photo": image_url,
            "caption": caption,
            "parse_mode": "HTML",
        }, timeout=15)
        return r.ok
    except Exception as e:
        log.error(f"Telegram photo exception: {e}")
        return False


def send_divider() -> None:
    send_message("─" * 30)


# ═══════════════════════════════════════════════════════════════
# FORMATAGE — ANALYSE PRÉ-MATCH
# ═══════════════════════════════════════════════════════════════
def fmt_pre_match(result: dict, match_time: str = "") -> str:
    t1 = result["team1"]
    t2 = result["team2"]
    l1, l2 = result["lam1"], result["lam2"]
    p = result["probs"]
    div = result["divergence"]
    validated = result["validated"]
    top_sc = result["top_scores"]

    now = datetime.now().strftime("%d/%m %H:%M")

    # Emoji divergence
    div_emoji = {"FAIBLE": "🟢", "MODÉRÉE": "🟡", "FORTE": "🔴"}.get(div, "⚪")

    header = (
        f"╔══════════════════════════════╗\n"
        f"║  🏆 <b>GOUBA SCOUT v12.0</b>       ║\n"
        f"╚══════════════════════════════╝\n"
        f"📅 {now}"
        + (f" · ⏰ {match_time}" if match_time else "") + "\n"
        f"⚔️  <b>{t1}</b>  vs  <b>{t2}</b>\n"
    )

    model_block = (
        f"\n📊 <b>MODÈLE DIXON-COLES</b>\n"
        f"λ1 = <code>{l1:.3f}</code>  ·  λ2 = <code>{l2:.3f}</code>\n"
        f"V1: <b>{p['V1']*100:.1f}%</b>  |  X: <b>{p['X']*100:.1f}%</b>  |  V2: <b>{p['V2']*100:.1f}%</b>\n"
        f"O2.5: <b>{p['O25']*100:.1f}%</b>  |  BTTS: <b>{p['BTTS']*100:.1f}%</b>\n"
        f"{div_emoji} Divergence modèles: <b>{div}</b>\n"
    )

    scores_block = "\n🎯 <b>TOP SCORES PROBABLES</b>\n"
    for sc, prob in top_sc[:5]:
        bar = "█" * int(prob * 40)
        scores_block += f"  <code>{sc}</code>  {prob*100:.1f}%  {bar}\n"

    if not validated:
        reco_block = (
            "\n⛔ <b>ABSTENTION</b>\n"
            "Aucun marché ne passe le filtre EV≥5% + ICP≥70%.\n"
            "➡️  Passer ce match — pas d'edge suffisant.\n"
        )
    else:
        reco_block = f"\n✅ <b>{len(validated)} PARI(S) VALIDÉ(S)</b>\n"
        for i, c in enumerate(validated[:3], 1):
            medal = ["🥇", "🥈", "🥉"][i - 1]
            stake_eur = round(config.BANKROLL_EUR * c["kelly_pct"] / 100, 2)
            reco_block += (
                f"\n{medal} <b>{c['label']}</b>\n"
                f"   Marché: <code>{c['market']}</code>\n"
                f"   Cote 1xbet: <b>{c['odds']:.2f}</b>\n"
                f"   EV: <b>+{c['ev']*100:.1f}%</b>  |  ICP: <b>{c['icp']:.0f}%</b>\n"
                f"   Prob. modèle: {c['prob_model']*100:.1f}%  vs  BK: {100/(c['odds']):.1f}%\n"
                f"   💰 Mise Kelly/4: <b>{c['kelly_pct']:.1f}%</b> "
                f"= <b>{stake_eur}€</b> sur {config.BANKROLL_EUR}€\n"
            )

    verite = (
        "\n⚠️ <b>VÉRITÉ STATISTIQUE</b>\n"
        "• Ce pari a des chances de perdre — c'est normal.\n"
        "• L'objectif : EV positif sur 100+ paris, pas gagner chaque fois.\n"
        "• Ne jamais dépasser la mise Kelly recommandée.\n"
        "• Les syndicats pros visent 54-58% de réussite. Pas 100%.\n"
    )

    footer = "\n🤖 <i>GOUBA SCOUT — Analyse automatique 24h/24</i>"

    return header + model_block + scores_block + reco_block + verite + footer


# ═══════════════════════════════════════════════════════════════
# FORMATAGE — ALERTE LIVE
# ═══════════════════════════════════════════════════════════════
def fmt_live_alert(result: dict) -> str:
    t1, t2 = result["team1"], result["team2"]
    s1, s2 = result["score1"], result["score2"]
    min_ = result["minute"]
    rem  = result["rem"]
    l1r, l2r = result["lam1_residual"], result["lam2_residual"]
    validated = result["validated_live"]
    top_sc = result["top_scores"]

    now = datetime.now().strftime("%H:%M")

    header = (
        f"🔴 <b>ALERTE LIVE — {now}</b>\n"
        f"⚔️  <b>{t1}  {s1}–{s2}  {t2}</b>  · <code>{min_}'</code>\n"
        f"⏱️  Temps restant: <b>{rem}'</b>\n"
        f"λ résiduel: {t1}={l1r:.3f}  ·  {t2}={l2r:.3f}\n"
    )

    scores_block = "\n🎯 <b>SCORES FINAUX PROBABLES</b>\n"
    for sc, prob in top_sc[:4]:
        scores_block += f"  <code>{sc}</code>  {prob*100:.1f}%\n"

    if not validated:
        reco = "\n❌ Aucun value suffisant en live (EV < 8%)."
    else:
        reco = f"\n⚡ <b>{len(validated)} OPPORTUNITÉ(S) LIVE</b>\n"
        for c in validated[:3]:
            exp = c.get("expiry_min", min_ + 3)
            reco += (
                f"\n🎰 <b>{c['label']}</b>\n"
                f"   Marché: <code>{c['market']}</code>\n"
                f"   Cote: <b>{c['odds']:.2f}</b>  ·  EV: <b>+{c['ev']*100:.1f}%</b>\n"
                f"   Mise: <b>{c['kelly_pct']:.1f}%</b> bankroll\n"
                f"   ⏰ Expiration: <b>{exp}'</b> — MISE MAINTENANT\n"
            )

    footer = "\n🤖 <i>Signal live — Vérifie la cote avant de miser</i>"
    return header + scores_block + reco + footer


# ═══════════════════════════════════════════════════════════════
# FORMATAGE — ALERTE STEAM
# ═══════════════════════════════════════════════════════════════
def fmt_steam_alert(team1: str, team2: str, alerts: list) -> str:
    now = datetime.now().strftime("%H:%M")
    msg = (
        f"🚨 <b>STEAM MOVE DÉTECTÉ — {now}</b>\n"
        f"⚔️  <b>{team1}</b> vs <b>{team2}</b>\n\n"
    )
    for a in alerts:
        msg += (
            f"📊 Marché: <code>{a['market']}</code>\n"
            f"   {a['direction']} {a['prev']:.2f} → {a['curr']:.2f} "
            f"({a['move_pct']:+.1f}%)\n"
            f"   Signal: <b>{a['signal']}</b> — SHARP MONEY\n\n"
        )
    msg += "⚠️ <i>Vérifie Pinnacle + Betfair avant de suivre.</i>"
    return msg


# ═══════════════════════════════════════════════════════════════
# RÉSUMÉ QUOTIDIEN
# ═══════════════════════════════════════════════════════════════
def fmt_daily_summary(total_matches: int, total_validated: int,
                       top_picks: list) -> str:
    now = datetime.now().strftime("%d/%m/%Y")
    msg = (
        f"📋 <b>RÉSUMÉ GOUBA SCOUT — {now}</b>\n"
        f"Matchs analysés: <b>{total_matches}</b>\n"
        f"Paris validés (EV≥5% + ICP≥70%): <b>{total_validated}</b>\n\n"
    )
    if top_picks:
        msg += "🏆 <b>MEILLEURS PARIS DU JOUR</b>\n"
        for i, p in enumerate(top_picks[:5], 1):
            msg += (
                f"{i}. <b>{p['match']}</b>\n"
                f"   {p['label']} @ {p['odds']:.2f} · EV +{p['ev']*100:.1f}% · "
                f"ICP {p['icp']:.0f}%\n"
                f"   Mise: {p['kelly_pct']:.1f}% bankroll\n\n"
            )
    else:
        msg += "⛔ Aucun pari recommandé aujourd'hui — journée à passer.\n"

    msg += (
        "\n⚠️ <b>RAPPEL</b>: Même 3-4 paris validés par semaine = système rentable.\n"
        "🤖 <i>Prochain scan: ce soir 17h UTC</i>"
    )
    return msg


# ═══════════════════════════════════════════════════════════════
# TEST DE CONNEXION
# ═══════════════════════════════════════════════════════════════
def test_connection() -> bool:
    """Vérifie que le bot Telegram répond correctement."""
    try:
        r = requests.get(f"{TG_URL}/getMe", timeout=10)
        if r.ok:
            data = r.json()
            name = data.get("result", {}).get("username", "?")
            log.info(f"✅ Telegram connecté — Bot: @{name}")
            send_message(
                f"🤖 <b>GOUBA SCOUT v12.0 DÉMARRÉ</b>\n"
                f"Bot @{name} actif.\n"
                f"Surveillance {len(config.LEAGUES)} ligues · "
                f"Scan toutes les {config.LIVE_INTERVAL_MIN} min (live)\n"
                f"Bankroll configurée: <b>{config.BANKROLL_EUR}€</b>\n"
                f"Filtre: EV≥{config.EV_MIN*100:.0f}% · ICP≥{config.ICP_MIN:.0f}%"
            )
            return True
        return False
    except Exception as e:
        log.error(f"Connexion Telegram échouée: {e}")
        return False
