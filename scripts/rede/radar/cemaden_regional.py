"""Prévia regional do Cemaden: dados datados, sem equivalência CAP nem publicação."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from . import cemaden, config

UFS = set("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())
TIPOS = {"hidrológico", "geológico"}
NIVEIS = {"moderado", "alto", "muito alto"}
BASE = Path("data/cemaden_regional")

def validar(obj, agora):
    dia = agora.date().isoformat()
    url = urlparse(obj["fonte"])
    sufixo = agora.strftime("%d-%m-%Y")
    if (obj.get("data") != dia or obj.get("publicacao") is not False
        or obj.get("status") != "verificado"
        or url.scheme != "https" or url.netloc != "www.gov.br"
        or not re.fullmatch(r"/cemaden/pt-br/assuntos/riscos-geo-hidrologicos/" + sufixo +
            r"-previsao-de-riscos-geo-hidrologicos(?:-\d+)?/?", url.path)
        or url.query or url.fragment):
        raise ValueError("Boletim regional não corresponde à fonte e data exigidas")
    consulta = datetime.fromisoformat(obj["conferido_em"])
    if consulta.tzinfo is None or consulta.astimezone(cemaden.FUSO).date() != agora.date() or consulta > agora:
        raise ValueError("Conferência fora do dia ou no futuro")
    if not isinstance(obj.get("regioes"), list):
        raise ValueError("Lista de regiões inválida")
    vistos = set()
    for item in obj["regioes"]:
        if (set(item) != {"uf", "regiao", "tipo", "nivel"} or item["uf"] not in UFS
            or item["tipo"] not in TIPOS or item["nivel"] not in NIVEIS
            or not isinstance(item["regiao"], str) or not item["regiao"].strip()
            or len(item["regiao"]) > 150):
            raise ValueError("Região inválida")
        chave = tuple(item[k] for k in ("uf", "regiao", "tipo", "nivel"))
        if chave in vistos:
            raise ValueError("Região duplicada")
        vistos.add(chave)
    return obj

def ler_copia(agora, pasta=BASE):
    caminho = pasta / (agora.date().isoformat() + ".json")
    return validar(json.loads(caminho.read_text(encoding="utf-8")), agora)

def extrair_regioes(paragrafos):
    """Interpreta somente regiões explicitamente ligadas à UF. Não infere municípios."""
    registros = []
    nao_resolvidos = []
    for p in paragrafos:
        t = config.norm(p)
        risco = re.search(r"\b(muito alta|muito alto|moderada|moderado|alta|alto)\b", t)
        if not risco or not re.search(r"(possibilidade|probabilidade) de ocorrencia", t):
            continue
        if "movimentos de massa" in t or "deslizamento" in t:
            tipo = "geológico"
        elif any(x in t for x in ("eventos hidrologicos", "inundacao", "inundacoes", "enxurrada")):
            tipo = "hidrológico"
        else:
            nao_resolvidos.append(p)
            continue
        nivel = {"moderada":"moderado","moderado":"moderado","alta":"alto","alto":"alto",
                 "muito alta":"muito alto","muito alto":"muito alto"}[risco.group()]
        # Evita interpretar as justificativas meteorológicas como nomes de regiões.
        match = re.search(r"Regi(?:ão|ões) Geogr[áa]ficas? Intermedi[áa]rias?\s+de\s+(.+?)(?:[,;]?\s+(?:devido|em razão|em função|considerando)|\s*\(Figura|$)", p, re.I)
        if not match:
            nao_resolvidos.append(p)
            continue
        trecho = match.group(1)
        grupos = list(re.finditer(r"([^()]+)\(([A-Z]{2})\)", trecho))
        if not grupos or trecho[grupos[-1].end():].strip(" ,;:."):
            nao_resolvidos.append(p)
            continue
        for grupo in grupos:
            nomes, uf = grupo.groups()
            nomes = re.sub(r"^[\s,;]+", "", nomes)
            nomes = re.sub(r"^e\s+", "", nomes, flags=re.I)
            nomes = re.sub(r"^(?:nas?\s+)?Regi(?:ão|ões) Geogr[áa]ficas? Intermedi[áa]rias?\s+de\s+", "", nomes, flags=re.I)
            if uf not in UFS or not nomes.strip():
                nao_resolvidos.append(p)
                continue
            # Não separa hífens de denominações regionais; preserva qualificadores.
            for nome in re.split(r",\s*|\s+e\s+", nomes):
                nome = nome.strip(" ,;:.")
                if nome:
                    item = {"uf":uf,"regiao":nome,"tipo":tipo,"nivel":nivel}
                    if item not in registros:
                        registros.append(item)
    return registros, nao_resolvidos

def agrupar(regioes):
    saida = {}
    for r in regioes:
        saida.setdefault(r["uf"], []).append({k:v for k,v in r.items() if k != "uf"})
    return saida
