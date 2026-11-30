"""Consultas oficiais sob demanda: nunca inferir ausência de alerta de uma falha."""
import json
import re
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo
from xml.etree import ElementTree as ET

import requests

IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
TZ = ZoneInfo("America/Sao_Paulo")
NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
CODES = json.loads(Path(__file__).with_name("codigos_ibge.json").read_text())


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKD", str(s).casefold())
                   if not unicodedata.combining(c))


def cap(raw, code, now, inmet=False):
    root = ET.fromstring(raw)
    nodes = [root] if root.tag == "{" + NS["c"] + "}alert" else root.findall(".//c:alert", NS)
    if not nodes and root.tag.split("}")[-1] not in {"rss", "feed"}:
        raise ValueError("CAP inválido")
    cancelled = set()
    for node in nodes:
        if node.findtext("c:status", "", NS) == "Actual" and node.findtext("c:msgType", "", NS) in {"Cancel", "Update"}:
            cancelled.update(x.split(",")[1] for x in node.findtext("c:references", "", NS).split() if len(x.split(",")) == 3)
    out = []
    for node in nodes:
        def field(k): return node.findtext("c:" + k, "", NS)
        if field("status") != "Actual" or field("msgType") not in {"Alert", "Update"} or field("scope") != "Public":
            continue
        if not field("identifier") or field("identifier") in cancelled or not field("sender"):
            continue
        if inmet and not field("sender").lower().endswith("@inmet.gov.br"):
            continue
        for info in node.findall("c:info", NS):
            def val(k): return info.findtext("c:" + k, "", NS)
            if val("language") and not val("language").lower().startswith("pt"):
                continue
            event = val("event")
            if not event or re.search(r"\b(teste|simulado|demonstracao|exercicio)\b", norm(event + " " + val("headline"))):
                continue
            try:
                sent = datetime.fromisoformat(field("sent"))
                start = datetime.fromisoformat(val("onset") or val("effective") or field("sent"))
                end = datetime.fromisoformat(val("expires"))
                if not (sent.tzinfo and start.tzinfo and end.tzinfo and sent <= now + timedelta(minutes=5)
                        and start < end and end > now and start <= now + timedelta(hours=24)):
                    continue
            except (ValueError, TypeError):
                continue
            matches = False
            for geo in info.findall(".//c:geocode", NS):
                label = norm(geo.findtext("c:valueName", "", NS))
                if ("ibge" in label or "municip" in label) and geo.findtext("c:value", "", NS).strip() == code:
                    matches = True
            for param in info.findall("c:parameter", NS):
                if "municip" in norm(param.findtext("c:valueName", "", NS)):
                    if code in re.findall(r"\b\d{7}\b", param.findtext("c:value", "", NS)):
                        matches = True
            if matches:
                out.append((event[:100], val("severity"), end.astimezone(TZ)))
    return out


@lru_cache(maxsize=2)
def download(url, bucket):
    r = requests.get(url, timeout=6)
    r.raise_for_status()
    return r.content


@lru_cache(maxsize=64)
def inmet_cap(alert_id, bucket):
    r = requests.get("https://apiprevmet3.inmet.gov.br/avisos/rss/" + alert_id, timeout=6)
    r.raise_for_status()
    return r.content


def lookup(handle, name):
    code = CODES.get(handle, {}).get(name)
    if not code:
        return "Não foi possível confirmar o código IBGE desta localidade. Consulte avisos.inmet.gov.br e a Defesa Civil local."
    now = datetime.now(TZ)
    bucket = int(monotonic() // 600)
    found, failures = [], []
    try:
        found += [("Defesa Civil", *a) for a in cap(download(IDAP, bucket), code, now)]
    except (requests.RequestException, ValueError, ET.ParseError):
        failures.append("Defesa Civil")
    try:
        data = json.loads(download(INMET, bucket))
        if not isinstance(data.get("hoje"), list) or not isinstance(data.get("futuro"), list):
            raise ValueError("Lista INMET inválida")
        # Lista de municípios deve trazer código explícito; não usar nomes isolados.
        ids = {str(x["id"]) for x in data["hoje"] + data["futuro"]
               if code in re.findall(r"\b\d{7}\b", str(x.get("municipios", "")))
               and str(x.get("id", "")).isdigit()}
        for aid in sorted(ids)[:5]:
            found += [("INMET", *a) for a in cap(inmet_cap(aid, bucket), code, now, True)]
    except (requests.RequestException, ValueError, KeyError, ET.ParseError, TypeError):
        failures.append("INMET")
    labels = {"Extreme": "extremo", "Severe": "severo", "Moderate": "moderado", "Minor": "baixo"}
    lines = ["Avisos oficiais (município/DF, não bairro):"]
    for source, event, severity, end in sorted(set(found), key=lambda x: x[3])[:3]:
        lines.append(f"{source}: {event} ({labels.get(severity, severity or 'não informado')}) até {end:%d/%m %H:%M}.")
    if not found:
        lines.append("Nenhum aviso com código municipal confirmado nesta consulta; isso não exclui avisos locais.")
    if failures:
        lines.append("Consulta incompleta: " + ", ".join(failures) + ".")
    lines.append("Confira avisos.inmet.gov.br e a Defesa Civil local. Emergência: 199/193.")
    return "\n".join(lines)
