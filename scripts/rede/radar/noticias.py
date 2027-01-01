"""Plantão editorial conservador: evidência por fonte e por tipo de fato.

Uma previsão / alerta nunca confirma ocorrência. O motor legado fica em
simulação; somente esta trilha pode solicitar publicação de notícia nacional.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from . import config, seguranca, validacao

TZ = ZoneInfo("America/Sao_Paulo")
RISCO = re.compile(r"\b(?:alerta|aviso|previs[aã]o|previst\w*|possibilidade|pode[m]?|risco|suspeita|investiga\w*|nao|descart\w*|simulacao|retrospectiva|relembre)\b")
# Cada padrão prova um tipo de fato, e não apenas a presença da palavra.
PADROES = {
    "tornado": r"\b(?:confirm\w*|diagnostic\w*|identific\w*|registr\w*)\b.{0,65}\btornado\b|\btornado\b.{0,65}\b(?:confirmad\w*|diagnosticad\w*|identificad\w*)\b",
    "microexplosao": r"\b(?:confirm\w*|diagnostic\w*|identific\w*|registr\w*)\b.{0,65}\b(?:microexplosao|downburst)\b|\b(?:microexplosao|downburst)\b.{0,65}\b(?:confirmad\w*|diagnosticad\w*|identificad\w*)\b",
    "alagamento": r"\b(?:alag(?:ou|aram|a|am|ad[oa]s?)|inund(?:ou|a|aram|ad[oa]s?)|(?:provoca|causa|registra|provocou|causou|registrou)\s+alagamentos?)\b",
    "vendaval": r"\b(?:vendaval|ventania|ventos fortes|rajadas? de vento)\b.{0,70}\b(?:ating\w*|derrub\w*|destelh\w*|provoc\w*|caus\w*)\b",
    "granizo": r"\b(?:granizo\s+(?:caiu|cai|atingiu|atinge|provocou|provoca)|(?:caiu|cai|registrou|registra|registrad[oa]|confirmou)\s+(?:chuva de |queda de )?granizo|chuva com granizo\s+(?:caiu|cai|atingiu|atinge))\b",
    "deslizamento": r"\b(?:deslizamentos?\s+(?:atingiu|atingem?|provocou|causou|foi registrado)|(?:registra|registrou|causou|provocou|provoca)\s+deslizamentos?)\b",
    "interdicao": r"\b(?:rodovias?|estradas?|vias?|ponte)\b.{0,65}\b(?:interditad\w*|bloquead\w*|danificad\w*|atingid\w*)\b",
    "energia": r"\b(?:deix(?:ou|a|aram|am)|fic(?:ou|aram|a|am)|estao|segue[m]?)\b.{0,100}\b(?:sem luz|sem energia)\b",
    "agua": r"\b(?:deix(?:ou|a|aram|am)|fic(?:ou|aram|a|am)|estao|segue[m]?)\b.{0,100}\b(?:sem agua|sem abastecimento)\b",
    "cancelamento": r"\b(?:reveillon|festa|evento|show)\b.{0,65}\b(?:cancelad\w*|suspens\w*)\b|\b(?:cancela|cancelou|suspende|suspendeu)\b.{0,40}\b(?:reveillon|festa|evento|show)\b",
    "calor_observado": r"\b(?:registr\w*|ating\w*|marc\w*|bateu)\b.{0,65}\b(?:recorde|maior temperatura|maior maxima|dia mais quente|\d{2}[,.]?\d?\s*°?c)\b|\b(?:recorde|maior temperatura|dia mais quente)\b.{0,55}\b(?:registrad\w*|registrou|atingiu)\b",
    "nivel_rio": r"\b(?:rio|nivel)\b.{0,60}\b(?:subiu|sobe|atingiu|atinge|registrou|chegou|chega)\b.{0,70}\b(?:metros?|cota|centimetros?)\b",
    "temporal": r"\b(?:temporal|tempestade|chuva forte|chuva intensa)\b.{0,60}\b(?:atingiu|atinge|provoca|provocou|causa|causou|derruba|derrubou|alagou|alaga|deixa|deixou)\b",
}
LABEL = {
    "tornado": ("TORNADO", "houve registro oficialmente confirmado de tornado"),
    "microexplosao": ("MICROEXPLOSÃO", "houve registro oficialmente confirmado de microexplosão"),
    "alagamento": ("ALAGAMENTOS", "foram registrados alagamentos"),
    "vendaval": ("VENTOS FORTES", "foram registrados ventos fortes com impactos"),
    "granizo": ("GRANIZO", "houve registro de queda de granizo"),
    "deslizamento": ("DESLIZAMENTO", "houve registro de deslizamento"),
    "interdicao": ("VIAS ATINGIDAS", "foram noticiados danos ou interrupções em vias"),
    "energia": ("FALTA DE ENERGIA", "houve registro de interrupção no fornecimento de energia"),
    "agua": ("FALTA DE ÁGUA", "houve registro de interrupção no abastecimento de água"),
    "cancelamento": ("EVENTO INTERROMPIDO", "houve notícia de cancelamento ou suspensão de evento"),
    "calor_observado": ("CALOR OBSERVADO", "foi registrada temperatura elevada"),
    "nivel_rio": ("NÍVEL DO RIO", "foi registrada elevação no nível de um rio"),
    "temporal": ("TEMPORAL", "houve registro de temporal"),
}
# Impactos de infraestrutura só são notícia meteorológica quando a relação
# está escrita na mesma fonte; não atribuir apagões comuns ao tempo.
IMPACTOS = {"interdicao", "energia", "agua", "cancelamento"}
METEO = re.compile(r"\b(?:chuva|temporais?|tempestades?|vendaval|ventania|alag\w*|enchente|calor|seca|inund\w*)\b")


def tipos_confirmados(e):
    # O título é mais confiável para a frase factual; o trecho serve apenas
    # quando há uma sentença autônoma sem linguagem de previsão, negação etc.
    t = config.norm(e.get("titulo", ""))
    if RISCO.search(t):
        return set()
    tipos = {k for k, v in PADROES.items() if re.search(v, t)}
    if "sensacao" in t:
        tipos.discard("calor_observado")
    if not METEO.search(t):
        tipos -= IMPACTOS
    return tipos


def prova(candidato, evidencias, agora):
    """Uma fonte oficial direta OU dois domínios independentes sobre o mesmo fato.
    Títulos idênticos/sindicados não contam duas vezes. Tornado/downburst
    exigem confirmação nominal de fonte oficial direta, nunca só imprensa.
    """
    cidade = candidato["cidade"]
    agrupado = {}
    for e in evidencias:
        if not e.get("publicado") or not validacao.evidencia_relevante(e, cidade, agora, 24)[0]:
            continue
        if not re.search(r"(?<![a-z])" + re.escape(config.norm(cidade)) + r"(?![a-z])", config.norm(e.get("titulo", ""))):
            continue
        url = e.get("url", "")
        raiz = validacao.dominio_raiz(e.get("dominio", ""))
        if not seguranca.url_segura(url) or not raiz or raiz in validacao.AGREGADORES:
            continue
        for tipo in tipos_confirmados(e):
            agrupado.setdefault(tipo, []).append(e)
    for tipo in PADROES:
        es = agrupado.get(tipo, [])
        unicas = {}
        titulos = set()
        for e in es:
            raiz = validacao.dominio_raiz(e.get("dominio", ""))
            t = re.sub(r"\W+", " ", config.norm(e.get("titulo", ""))).strip()
            if raiz not in unicas and not any(SequenceMatcher(None,t,x).ratio() >= .91 for x in titulos):
                unicas[raiz] = e
                titulos.add(t)
        diretas = [e for e in unicas.values()
                   if e.get("oficial") and seguranca.eh_oficial(e.get("dominio", ""))
                   and seguranca.eh_oficial(seguranca.dominio(e.get("url", "")))]
        if tipo in ("tornado", "microexplosao") and (not diretas or candidato.get("uf") in {"PR", "RS", "SC"}):
            continue  # Sul usa o diagnóstico técnico dedicado, sem edição duplicada
        if diretas or len(unicas) >= 2:
            # Para calor/nível não afirmar recorde nem número que título não prove.
            valores = {}
            if tipo == "calor_observado":
                for e in unicas.values():
                    if "sensacao" in config.norm(e["titulo"]): continue
                    for v in re.findall(r"(?<![\d])([34]\d(?:[,.]\d)?)\s*°?\s*[cC]\b",e["titulo"]):
                        k=v.replace(",",".")
                        valores.setdefault(k,[]).append(e)
            elif tipo == "nivel_rio":
                for e in unicas.values():
                    for v in re.findall(r"(?<![\d])(\d{1,2}[,.]\d{1,2})\s*metros?\b", e["titulo"],re.I):
                        k=v.replace(",",".")
                        valores.setdefault(k,[]).append(e)
            confirmados = [v for v,es in valores.items() if len(es)>=2 or any(e in diretas for e in es)]
            return {"tipo": tipo, "fontes": list(unicas.values())[:4], "oficial_direta": bool(diretas),
                    "valor_observado": confirmados[0] if len(confirmados)==1 else None}
    return None


def montar(c, p, agora, canal):
    tipo = p["tipo"]
    titulo, fato = LABEL[tipo]
    cidade = c["cidade"]
    nomes = list(dict.fromkeys(seguranca.limpar(e.get("veiculo") or e["dominio"], 80) for e in p["fontes"]))
    fontes = "; ".join(nomes)
    # A data é da matéria, não do fenômeno (evita 'acontecendo agora').
    data = max(datetime.fromisoformat(e["publicado"].replace("Z", "+00:00")) for e in p["fontes"]).astimezone(TZ)
    data_txt = data.strftime("%d/%m/%Y")
    fala = f"Em {cidade}, {fato}, conforme registros divulgados até {data_txt}."
    if p.get("valor_observado") and tipo in ("calor_observado","nivel_rio"):
        valor = p["valor_observado"].replace(".",",")
        unidade = "graus Celsius" if tipo == "calor_observado" else "metros"
        fala += f" O valor informado foi de {valor} {unidade}."
    falas = [
        {"cena":"abertura", "fala":f"Notícia confirmada em {cidade}, {config.estados()[c['uf']]}."},
        {"cena":"alerta", "titulo":titulo, "detalhe":cidade.upper(), "fala":fala},
        {"cena":"frase", "fala":f"A informação foi conferida nas fontes {fontes}. O registro é de um fato relatado, não de uma previsão."},
        {"cena":"frase", "fala":"As referências das notícias estão na legenda. Não estamos afirmando que o fenômeno continua ocorrendo neste momento."},
        {"cena":"cta", "chamada":"ACOMPANHE AS ATUALIZAÇÕES", "fala":f"Siga o perfil para acompanhar novas informações e a previsão do tempo de {cidade}."}
    ]
    refs = "\n".join(f"{seguranca.limpar(e.get('veiculo') or e['dominio'],80)}: {e['url']}" for e in p["fontes"][:2])
    legenda = f"{cidade.upper()} — NOTÍCIA CONFIRMADA: {titulo}\n{fala}\nFontes consultadas:\n{refs}\n@{canal['handle']}"
    return dict(tipo="alerta", apresenta="bia", validade=(agora+timedelta(hours=4)).astimezone(TZ).strftime("%Y-%m-%dT%H:%M"),
                titulo=f"{cidade.upper()}: {titulo}"[:34], etiquetas=["NOTÍCIA CONFIRMADA", data_txt], ceu="sol" if tipo=="calor_observado" else "chuva",
                trilha=False, fonte=fontes, ticker=[cidade.upper(),titulo,"FONTES NA LEGENDA"], falas=falas, legenda=legenda,
                _radar={"duracao_estimada_s": round(sum(len(f["fala"].split()) for f in falas)/2.55+6,1)})
