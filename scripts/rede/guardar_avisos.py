"""Robô central: guarda a última resposta do INMET, da Defesa Civil (IDAP) e do IBGE.

  python scripts/rede/guardar_avisos.py coletar saida.json.gz
  python scripts/rede/guardar_avisos.py juntar final.json.gz anterior.json.gz coleta1.json.gz ...

Cada fonte entra inteira, sem misturar duas coletas. Quem usa é
fontes_reserva.py, que descarta o que tem mais de 3 h.
"""
import base64
import datetime as dt
import gzip
import json
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
CAP = "https://apiprevmet3.inmet.gov.br/avisos/rss/"
IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
HOSTS_IDAP = ("idapfile.mdr.gov.br", "idap.mdr.gov.br", "idapfile.midr.gov.br")
IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{}/municipios"
ESTADOS = {"31": 853, "33": 92, "35": 645, "41": 399}
UA = {"User-Agent": "PrevisaoRede/1.0 github.com/pabloramoa-dev/previsao-modelo"}
TETO = 40_000_000


def agora():
    return dt.datetime.now(dt.timezone.utc)


def baixar(url, tentativas=3):
    for i in range(tentativas):
        try:
            r = requests.get(url, headers=UA, timeout=(12, 60))
            r.raise_for_status()
            if urlparse(r.url).hostname != urlparse(url).hostname:
                raise ValueError("redirecionamento para outro endereço")
            return r
        except (requests.RequestException, ValueError):
            if i == tentativas - 1:
                raise
            time.sleep(5 * (i + 1))


def item(r, em):
    return {"em": em, "tipo": r.headers.get("Content-Type", ""), "b64": base64.b64encode(r.content).decode()}


def inmet():
    em = agora().isoformat()
    r = baixar(INMET)
    j = r.json()
    if not isinstance(j.get("hoje"), list) or not isinstance(j.get("futuro"), list):
        raise ValueError("lista do INMET incompleta")
    ids = sorted({str(a["id"]) for a in j["hoje"] + j["futuro"]})
    if any(not i.isdigit() for i in ids):
        raise ValueError("identificador inválido")
    itens = {INMET: item(r, em)}

    def um(i):
        # O INMET às vezes lista um aviso cujo detalhe dá erro 500 para todos. A
        # lista tem os mesmos dados: fontes_reserva.py monta o detalhe a partir dela.
        try:
            c = baixar(CAP + i, 2)
            if not ET.fromstring(c.content).tag.endswith("}alert"):
                raise ValueError("CAP não reconhecido")
            return {CAP + i: item(c, em)}
        except (requests.RequestException, ValueError, ET.ParseError) as exc:
            print(f"::warning::INMET: detalhe do aviso {i} com erro ({str(exc)[:60]})")
            return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for parte in pool.map(um, ids):
            itens.update(parte)
    return itens


def idap():
    em = agora().isoformat()
    r = baixar(IDAP)
    if len(r.content) > TETO:
        raise ValueError("IDAP grande demais")
    raiz = ET.fromstring(r.content)
    if raiz.tag.split("}")[-1] not in ("rss", "feed", "alert"):
        raise ValueError("formato IDAP desconhecido")
    itens = {IDAP: item(r, em)}
    if raiz.findall(".//{urn:oasis:names:tc:emergency:cap:1.2}alert"):
        return itens   # os avisos já vêm inteiros na lista
    links = []
    for n in raiz.iter():
        if n.tag.split("}")[-1] in ("item", "entry"):
            for x in n:
                if x.tag.split("}")[-1] in ("link", "enclosure"):
                    u = urljoin(IDAP, x.get("href") or x.get("url") or (x.text or "").strip())
                    if urlparse(u).scheme == "https" and urlparse(u).hostname in HOSTS_IDAP and u != IDAP:
                        links.append(u)
    with ThreadPoolExecutor(max_workers=4) as pool:
        itens.update(pool.map(lambda u: (u, item(baixar(u), em)), list(dict.fromkeys(links))[:150]))
    return itens


def ibge():
    em = agora().isoformat()
    itens = {}
    for uf, total in ESTADOS.items():
        r = baixar(IBGE.format(uf))
        if len(r.json()) == total:
            itens[IBGE.format(uf)] = item(r, em)
    return itens


def gravar(p, itens):
    Path(p).write_bytes(gzip.compress(json.dumps({"gerado_em": agora().isoformat(), "itens": itens}).encode(), mtime=0))


def ler(p):
    try:
        return json.loads(gzip.decompress(Path(p).read_bytes()))["itens"]
    except Exception:  # noqa: BLE001
        return {}


def coletar(saida):
    itens = {}
    for nome, f in (("INMET", inmet), ("Defesa Civil", idap), ("IBGE", ibge)):
        try:
            novos = f()
            itens.update(novos)
            print(f"{nome}: ok, {len(novos)} itens")
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::{nome}: {type(exc).__name__}: {str(exc)[:160]}")
    gravar(saida, itens)


def grupo(url):
    h = urlparse(url).hostname or ""
    return "inmet" if "inmet" in h else "idap" if h in HOSTS_IDAP else url


def juntar(saida, *entradas, momento=None):
    """Por fonte, fica a coleta mais nova INTEIRA (nunca mistura duas listas)."""
    momento = momento or agora()
    melhor = {}
    for p in entradas:
        por = {}
        for url, it in ler(p).items():
            por.setdefault(grupo(url), {})[url] = it
        for g, its in por.items():
            em = max(dt.datetime.fromisoformat(i["em"]) for i in its.values())
            if g in ("inmet", "idap") and momento - em > dt.timedelta(hours=3):
                continue
            if g not in melhor or em > melhor[g][0]:
                melhor[g] = (em, its)
    itens = {u: i for _, its in melhor.values() for u, i in its.items()}
    gravar(saida, itens)
    for g in ("inmet", "idap"):
        if g in melhor:
            print(f"{g}: cópia de {melhor[g][0]:%d/%m %H:%M} UTC, {len(melhor[g][1])} itens")
        else:
            print(f"::warning::{g}: sem cópia válida agora")
    return itens


if __name__ == "__main__":
    {"coletar": coletar, "juntar": juntar}[sys.argv[1]](*sys.argv[2:])
