"""Atendimento de texto no Instagram para os perfis da rede."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from storage import connect, URL as DATABASE_URL
from avisos import lookup as official_alerts
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo

import requests
from flask import Flask, abort, request


@dataclass(frozen=True)
class Account:
    instagram_id: str
    access_token: str
    app_secret: str
    verify_token: str


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
CATALOG = json.loads(Path(__file__).with_name("catalogos.json").read_text())
ACCOUNTS = {handle: Account(**data) for handle, data in
            json.loads(os.getenv("INSTAGRAM_CONTAS", "{}")).items()}
if ACCOUNTS.keys() - CATALOG.keys():
    raise ValueError("Perfil sem catálogo")
if len({a.instagram_id for a in ACCOUNTS.values()}) != len(ACCOUNTS):
    raise ValueError("IDs de Instagram duplicados")

HANDLES_BY_ID = {a.instagram_id: handle for handle, a in ACCOUNTS.items()}

TIME_ZONE = ZoneInfo("America/Sao_Paulo")
GRAPH = "https://graph.instagram.com/" + os.getenv("META_GRAPH_VERSION", "v27.0")


SUBSCRIPTIONS = {}


def subscribe_accounts():
    """Inscreve cada conta nos eventos da Meta, sem expor credenciais."""
    for handle, account in ACCOUNTS.items():
        if not enabled(handle):
            SUBSCRIPTIONS[handle] = "pausado"
            continue
        if not all((account.instagram_id, account.access_token, account.app_secret,
                    account.verify_token)):
            SUBSCRIPTIONS[handle] = "credenciais_incompletas"
            app.logger.warning("Perfil %s com credenciais incompletas", handle)
            continue
        try:
            response = requests.post(
                GRAPH + "/me/subscribed_apps",
                params={"subscribed_fields": "comments,messages",
                        "access_token": account.access_token},
                timeout=10,
            )
            if response.ok and response.json().get("success", True):
                SUBSCRIPTIONS[handle] = "confirmado"
                app.logger.warning("Assinatura Meta confirmada para %s", handle)
            else:
                # Registrar apenas os codigos de erro, nunca tokens ou corpos completos.
                try:
                    meta_error = (response.json().get("error") or {})
                except ValueError:
                    meta_error = {}
                SUBSCRIPTIONS[handle] = "oauth_190" if meta_error.get("code") == 190 else "recusado"
                app.logger.warning(
                    "Assinatura Meta recusada para %s: HTTP %s, codigo=%s, subcodigo=%s, tipo=%s",
                    handle, response.status_code, meta_error.get("code"),
                    meta_error.get("error_subcode"), meta_error.get("type"))
        except (requests.RequestException, ValueError) as error:
            SUBSCRIPTIONS[handle] = "falha_consulta"
            app.logger.warning("Falha na assinatura Meta para %s: %s",
                               handle, type(error).__name__)


app.logger.warning("Atendimento iniciado: %s perfis configurados", len(ACCOUNTS))
if not ACCOUNTS:
    app.logger.error("INSTAGRAM_CONTAS vazio: nenhum perfil podera responder")
elif not os.getenv("MET_USER_AGENT"):
    app.logger.warning("MET_USER_AGENT ausente: previsoes nao poderao ser consultadas")
EXECUTOR = ThreadPoolExecutor(max_workers=4)
QUEUE_SLOTS = BoundedSemaphore(64)
DATABASE = os.getenv("ATENDIMENTO_DB", "/tmp/atendimento-rede.sqlite3")
NEW_HANDLES = {"tempobsb", "previsaoba"}
ENABLED_NEW = set(os.getenv("SENDER_ENABLE_NEW", "").split(","))
PAUSED = set(os.getenv("SENDER_PAUSED", "").split(","))
FOLLOWER_DAILY = 10
OTHER_DAILY = 3
PROFILE_HOURLY = 100
PROFILE_DAILY = 1000

def enabled(handle):
    return (handle not in PAUSED and handle != "previsaobsb"
            and (handle not in NEW_HANDLES or handle in ENABLED_NEW))

with connect(DATABASE) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS eventos (
        perfil TEXT, tipo TEXT, id TEXT, status INTEGER,
        criado TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (perfil, tipo, id))""")
    db.execute("DELETE FROM eventos WHERE criado < datetime('now', '-8 days')")

with connect(DATABASE) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS quotas (
        perfil TEXT NOT NULL, pessoa TEXT NOT NULL, dia TEXT NOT NULL,
        criado INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS quotas_dia ON quotas(perfil,dia,pessoa)")
    db.execute("CREATE INDEX IF NOT EXISTS quotas_hora ON quotas(perfil,criado)")

FORECAST_LOCKS = [Lock() for _ in range(32)]


def normalize(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    ascii_text = "".join(char for char in plain if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def places(handle, text):
    query = " " + normalize(re.sub(r"@[\w.]+", "", text)) + " "
    matches = []
    for name, lat, lon, aliases in CATALOG[handle]:
        for alias in {normalize(label) for label in [name, *aliases]} - {""}:
            for match in re.finditer(r"(?<= )" + re.escape(alias) + r"(?= )", query):
                matches.append((match.start(), match.end(), (name, lat, lon)))
    # Sobradinho II deve ganhar de Sobradinho na mesma posição.
    return sorted({location for start, end, location in matches if not any(
        other_start <= start and end <= other_end
        and (other_start, other_end) != (start, end)
        for other_start, other_end, _ in matches)})


@lru_cache(maxsize=512)
def forecast_points(lat, lon, cache_period):
    response = requests.get(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        params={"lat": lat, "lon": lon},
        headers={"User-Agent": os.environ["MET_USER_AGENT"]},
        timeout=8,
    )
    response.raise_for_status()
    return response.json()["properties"]["timeseries"]


@lru_cache(maxsize=512)
def open_meteo(lat, lon, cache_period):
    response = requests.get("https://api.open-meteo.com/v1/forecast",
        params={"latitude": lat, "longitude": lon, "timezone": "America/Sao_Paulo",
                "forecast_days": 7,
                "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,precipitation_sum"},
        timeout=8)
    response.raise_for_status()
    return response.json()["daily"]


def forecast(location, week=False):
    name, lat, lon = location
    if os.getenv("OPEN_METEO_NONCOMMERCIAL") != "1":
        return forecast_met(location, week)
    try:
        with FORECAST_LOCKS[hash((lat, lon)) % len(FORECAST_LOCKS)]:
            daily = open_meteo(lat, lon, int(monotonic() // 1800))
        lines = [f"📍 {name} — previsão para o ponto de referência"]
        for i, day in enumerate(daily["time"][:7 if week else 2]):
            label = ("Hoje" if i == 0 else "Amanhã" if i == 1 else day[8:10] + "/" + day[5:7])
            low, high = daily["temperature_2m_min"][i], daily["temperature_2m_max"][i]
            rain = daily["precipitation_probability_max"][i]
            mm = daily["precipitation_sum"][i]
            lines.append(f"{label}: {low:.0f} a {high:.0f} °C" +
                         (f", chuva {rain:.0f}%" if rain is not None else "") +
                         (f", {mm:.1f} mm" if mm is not None else "") + ".")
        return "\n".join([*lines, "Fonte: Open-Meteo."])
    except (requests.RequestException, KeyError, ValueError, TypeError, IndexError):
        return forecast_met(location, week)


def forecast_met(location, week=False):
    name, lat, lon = location
    lat, lon = (int(value * 10000) / 10000 for value in (lat, lon))
    with FORECAST_LOCKS[hash((lat, lon)) % len(FORECAST_LOCKS)]:
        points = forecast_points(lat, lon, int(monotonic() // 10800))
    days = {}
    for point in points:
        local = datetime.fromisoformat(point["time"]).astimezone(TIME_ZONE)
        days.setdefault(local.date(), []).append(point["data"])
    today = datetime.now(TIME_ZONE).date()
    lines = [f"📍 {name}"]
    for i in range(7 if week else 2):
        day = today + timedelta(days=i)
        label = "Hoje" if i == 0 else "Amanhã" if i == 1 else day.strftime("%d/%m")
        samples = days.get(day)
        if not samples:
            lines.append(f"{label} ({day:%d/%m}): previsão indisponível.")
            continue
        temperatures = [item["instant"]["details"]["air_temperature"] for item in samples]
        rain = [item.get("next_1_hours", {}).get("details", {}).get("precipitation_amount")
                for item in samples]
        if any(value and value > 0 for value in rain):
            rain_text = ", com chuva prevista"
        elif all(value is not None for value in rain):
            rain_text = ", sem chuva nas horas disponíveis"
        else:
            rain_text = ""
        lines.append(f"{label} ({day:%d/%m}): {min(temperatures):.0f} a "
                     f"{max(temperatures):.0f} °C nas horas previstas{rain_text}.")
    return "\n".join([*lines, "Fonte: MET Norway (CC BY 4.0)."])


def graph_post(account, path, payload):
    response = requests.post(
        GRAPH + "/" + path,
        headers={"Authorization": "Bearer " + account.access_token},
        json=payload,
        timeout=10,
    )
    response.raise_for_status()


def follower(account, user_id):
    try:
        response = requests.get(GRAPH + "/" + user_id,
            params={"fields": "is_user_follow_business"},
            headers={"Authorization": "Bearer " + account.access_token}, timeout=5)
        return response.ok and response.json().get("is_user_follow_business") is True
    except (requests.RequestException, ValueError):
        return False


def reserve(db, key, person, follows, now):
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM eventos WHERE perfil=? AND tipo=? AND id=?", key).fetchone():
        return False
    handle = key[0]
    day = now.date().isoformat()
    stamp = int(now.timestamp())
    db.execute("DELETE FROM quotas WHERE criado < ?", (stamp - 3 * 86400,))
    daily = db.execute("SELECT count(*) FROM quotas WHERE perfil=? AND dia=?", (handle, day)).fetchone()[0]
    hourly = db.execute("SELECT count(*) FROM quotas WHERE perfil=? AND criado>?", (handle, stamp - 3600)).fetchone()[0]
    personal = db.execute("SELECT count(*) FROM quotas WHERE perfil=? AND pessoa=? AND dia=?", (handle, person, day)).fetchone()[0]
    if daily >= PROFILE_DAILY or hourly >= PROFILE_HOURLY or personal >= (FOLLOWER_DAILY if follows else OTHER_DAILY):
        return False
    db.execute("INSERT INTO eventos (perfil,tipo,id,status) VALUES (?,?,?,0)", key)
    db.execute("INSERT INTO quotas VALUES (?,?,?,?)", (handle, person, day, stamp))
    return True


def process(handle, kind, event_id, recipient, message, user_id):
    if os.getenv("SENDER_REQUIRE_PERSISTENCE") == "1" and not DATABASE_URL:
        return
    if not enabled(handle) or not user_id or not re.fullmatch(r"[0-9]{1,40}", user_id):
        return
    account = ACCOUNTS[handle]
    options = places(handle, message)
    if kind == "comments":
        query = normalize(re.sub(r"@[\w.]+", "", message))
        exact = any(query == normalize(place[0]) for place in options)
        explicit = bool(re.search(r"\b(previsao|tempo|chuva|temperatura|clima|alerta|alertas|aviso|avisos|inmet|defesa civil|amanha|hoje|vai chover|sete dias|7 dias)\b", query))
        if not options or not (exact or explicit):
            return
    key = (handle, kind, event_id)
    person = hmac.new(account.app_secret.encode(), user_id.encode(), hashlib.sha256).hexdigest()
    with connect(DATABASE) as db:
        if db.execute("SELECT 1 FROM eventos WHERE perfil=? AND tipo=? AND id=?", key).fetchone():
            return
    follows = follower(account, user_id)
    with connect(DATABASE, timeout=15) as db:
        db.execute("DELETE FROM eventos WHERE criado < datetime('now', '-8 days')")
    with connect(DATABASE, timeout=15) as db:
        if not reserve(db, key, person, follows, datetime.now(TIME_ZONE)):
            return
    try:
        if len(options) == 1:
            try:
                answer = forecast(options[0], bool(re.search(r"\b(7 dias|sete dias|semana)\b", normalize(message))))
                if re.search(r"\b(alerta|alertas|aviso|avisos|defesa civil|inmet)\b", normalize(message)):
                    answer = answer + "\n\n" + official_alerts(handle, options[0][0])
            except (requests.RequestException, KeyError, ValueError, TypeError):
                app.logger.warning("Previsão indisponível para %s", handle)
                answer = "A previsão está temporariamente indisponível. Tente mais tarde."
        elif options:
            answer = "Qual destes locais você quer consultar? " + ", ".join(p[0] for p in options)
        else:
            answer = "Me diga o nome de uma cidade ou bairro da cobertura deste perfil."
        graph_post(account, f"{account.instagram_id}/messages",
                   {"recipient": recipient, "message": {"text": answer[:1000]}})
        if kind == "comments":
            graph_post(account, f"{event_id}/replies",
                       {"message": ("Enviei os detalhes no Direct. ☔", "Confira a previsão no seu Direct! 🌦️", "A previsão foi enviada por mensagem. ☀️")[int(hashlib.sha256(event_id.encode()).hexdigest(), 16) % 3]})
        with connect(DATABASE) as db:
            db.execute("UPDATE eventos SET status=1 WHERE perfil=? AND tipo=? AND id=?", key)
    except requests.RequestException as error:
        status = error.response.status_code if error.response is not None else None
        app.logger.warning("Falha no atendimento de %s (%s), HTTP %s", handle, kind, status)


def enqueue(handle, kind, event_id, recipient, message, user_id):
    if not message or not event_id.isascii() or not re.fullmatch(r"[\w.:-]{1,200}", event_id):
        return True
    if not QUEUE_SLOTS.acquire(blocking=False):
        return False
    future = EXECUTOR.submit(process, handle, kind, event_id, recipient, message, user_id)
    future.add_done_callback(finished)
    return True


def finished(future):
    QUEUE_SLOTS.release()
    if future.exception():
        app.logger.error("Erro interno ao processar evento", exc_info=future.exception())


@app.get("/ping")
def ping():
    return {"ok": True, "perfis_configurados": len(ACCOUNTS),
            "perfis": sorted(ACCOUNTS),
            "perfis_habilitados": sorted(h for h in ACCOUNTS if enabled(h)),
            "assinaturas_meta": dict(SUBSCRIPTIONS),
            "armazenamento_temporario": not DATABASE_URL,
            "persistencia_configurada": bool(DATABASE_URL),
            "credenciais_completas": {
                handle: all((account.instagram_id, account.access_token,
                             account.app_secret, account.verify_token))
                for handle, account in ACCOUNTS.items()},
            "fonte_meteorologica_configurada": bool(os.getenv("MET_USER_AGENT"))}


def comment_values(entry):
    """Aceita comments no entry.field/value e dentro de entry.changes[]."""
    if entry.get("field") in {"comments", "live_comments"}:
        value = entry.get("value")
        if isinstance(value, dict):
            yield value
    for change in entry.get("changes", []) or []:
        if change.get("field") in {"comments", "live_comments"}:
            value = change.get("value")
            if isinstance(value, dict):
                yield value


@app.route("/webhook/<handle>", methods=["GET", "POST"])
def webhook(handle):
    account = ACCOUNTS.get(handle)
    if account is None:
        abort(404)
    if request.method == "GET":
        if (request.args.get("hub.mode") != "subscribe" or not hmac.compare_digest(
                request.args.get("hub.verify_token", ""), account.verify_token)):
            abort(403)
        return request.args.get("hub.challenge", "")

    expected = "sha256=" + hmac.new(account.app_secret.encode(), request.get_data(),
                                    hashlib.sha256).hexdigest()
    if not account.app_secret or not hmac.compare_digest(expected, request.headers.get("X-Hub-Signature-256", "")):
        abort(403)
    payload = request.get_json()
    if payload.get("object") != "instagram":
        return "", 204
    for entry in payload.get("entry", []):
        target = HANDLES_BY_ID.get(str(entry.get("id", "")))
        if target is None or not enabled(target) or ACCOUNTS[target].app_secret != account.app_secret:
            continue
        instagram_id = ACCOUNTS[target].instagram_id
        for value in comment_values(entry):
            author = value.get("from") or {}
            if (str(author.get("id", "")) != instagram_id
                    and (author.get("username") or "").casefold() != target):
                event_id = str(value.get("id", ""))
                if not enqueue(target, "comments", event_id, {"comment_id": event_id},
                               value.get("text", ""), str(author.get("id", ""))):
                    abort(503)
        for item in entry.get("messaging", []):
            message = item.get("message") or {}
            sender = str(item.get("sender", {}).get("id", ""))
            timestamp = item.get("timestamp")
            if timestamp is not None:
                try:
                    age = datetime.now(TIME_ZONE).timestamp() - float(timestamp) / 1000
                    if age > 86400 or age < -300:
                        continue
                except (ValueError, TypeError):
                    continue
            if (sender and sender != instagram_id and not message.get("is_echo")
                    and not message.get("is_self")):
                if not enqueue(target, "messages", str(message.get("mid", "")),
                               {"id": sender}, message.get("text", ""), sender):
                    abort(503)
    return "", 204


Thread(target=subscribe_accounts, daemon=True, name="meta-subscriptions").start()
