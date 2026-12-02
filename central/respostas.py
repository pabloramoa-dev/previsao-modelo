"""Textos de resposta. Previsão (modelo) e alerta oficial sempre separados."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .alertas import COR_INMET, SEGURANCA, grave, tema
from .clima import DESCRICAO_WMO, horas_do_dia, janela_chuva

SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
DIAS_EXTENSO = {0: "Segunda", 1: "Terça", 2: "Quarta", 3: "Quinta", 4: "Sexta", 5: "Sábado", 6: "Domingo"}


def _escolher(opcoes, semente: str):
    return opcoes[hashlib.sha256(semente.encode()).digest()[0] % len(opcoes)]


def _num(v, casas=0):
    if v is None:
        return None
    return f"{v:.{casas}f}".replace(".", ",")


def _hora_local(iso_utc: str, fuso: str) -> str:
    d = datetime.fromisoformat(iso_utc).replace(tzinfo=timezone.utc).astimezone(ZoneInfo(fuso))
    return d.strftime("%d/%m %Hh%M").replace("h00", "h")


def _icone(a):
    if a["fonte"] == "INMET":
        return COR_INMET.get(a["severidade"], ("", "", "⚠️"))[2] or "⚠️"
    return {"Extreme": "🔴", "Severe": "🟠", "Moderate": "🟡"}.get(a["severidade"], "⚠️")


def linha_alerta(a, fuso) -> str:
    if a["fonte"] == "INMET":
        nivel = a["titulo"]  # "Laranja — perigo"
    else:
        nivel = f"{a['titulo']} (severidade informada: {a['nivel']})"
    inicio = datetime.fromisoformat(a["inicio"]).replace(tzinfo=timezone.utc)
    if inicio > datetime.now(timezone.utc):
        validade = f"De {_hora_local(a['inicio'], fuso)} até {_hora_local(a['fim'], fuso)}"
    else:
        validade = f"Válido até {_hora_local(a['fim'], fuso)}"
    return f"{_icone(a)} {a['orgao']}: {a['evento']} — {nivel}. {validade}. {a['url']}"


def bloco_alertas(alertas, estado_fontes, fuso, agora_local) -> str:
    consultadas = [n for n, ok in (("INMET", estado_fontes.get("inmet")),
                                   ("Defesa Civil/IDAP", estado_fontes.get("defesa_civil_idap"))) if ok]
    falhas = [n for n, ok in (("INMET", estado_fontes.get("inmet")),
                              ("Defesa Civil/IDAP", estado_fontes.get("defesa_civil_idap"))) if not ok]
    linhas = []
    if alertas:
        linhas.append("🚨 ALERTA OFICIAL VIGENTE")
        for a in alertas[:4]:
            linhas.append("• " + linha_alerta(a, fuso))
        if len(alertas) > 4:
            linhas.append(f"• e mais {len(alertas) - 4} aviso(s) nas fontes oficiais.")
        temas = []
        for a in alertas:
            t = tema(a["evento"])
            if t not in temas:
                temas.append(t)
        linhas.append("🛟 " + " ".join(SEGURANCA[t] for t in temas[:2]) + " " + SEGURANCA["geral"])
    elif consultadas:
        linhas.append(f"✅ Nenhum aviso oficial vigente foi localizado em {' e '.join(consultadas)} "
                      f"(consulta às {agora_local:%Hh%M}). Isso não garante ausência de risco.")
    if falhas:
        linhas.append(f"⚠️ Não consegui consultar agora: {', '.join(falhas)}.")
    return "\n".join(linhas)


def _resumo_dia(prev, dia, rotulo, agora_local, detalhado=True):
    d = prev["dias"].get(dia)
    if not d:
        return None
    eh_hoje = dia == agora_local.strftime("%Y-%m-%d")
    horas = horas_do_dia(prev, dia, agora_local if eh_hoje else None)
    data = datetime.fromisoformat(dia)
    if rotulo in DIAS_EXTENSO.values():
        cab = f"{rotulo} ({data:%d/%m})"
    else:
        cab = f"{rotulo[:1].upper() + rotulo[1:]} ({SEMANA[data.weekday()]} {data:%d/%m})"
    partes = [f"🌡️ {_num(d['tmin'])}° a {_num(d['tmax'])}°"]
    if d.get("cod") in DESCRICAO_WMO:
        partes.append(DESCRICAO_WMO[d["cod"]])
    chuva = []
    if d.get("prob") is not None:
        chuva.append(f"{_num(d['prob'])}% de chance")
    if d.get("mm") is not None:
        chuva.append("sem volume relevante" if d["mm"] < 0.5 else f"até {_num(d['mm'], 1)} mm")
    linhas = [cab, " · ".join(partes)]
    if chuva:
        linhas.append("☔ Chuva: " + ", ".join(chuva))
    if detalhado:
        j = janela_chuva(horas)
        if j:
            linhas.append(f"🕒 Maior chance de chuva {j}" + (" (restante do dia)" if eh_hoje else ""))
        vento = f"💨 Vento até {_num(d['vento'])} km/h"
        if d.get("rajada") is not None:
            vento += f", rajadas até {_num(d['rajada'])} km/h"
        linhas.append(vento)
    return "\n".join(linhas)


def rodape_fonte(prev, fuso):
    at = datetime.fromisoformat(prev["atualizado"])
    txt = f"Previsão: {prev['fonte']} ({prev['licenca']}), atualizada {at:%d/%m %Hh%M}."
    if prev.get("dados_antigos"):
        txt += " ⚠️ Fontes fora do ar agora: estes são os últimos dados obtidos."
    if prev["fonte"] == "MET Norway":
        txt += " Esta fonte não informa probabilidade de chuva nem rajadas."
    return txt


def resposta_direct(pedido, local, prev, alertas, estado_fontes, agora_local, assinatura,
                    texto_original="") -> str:
    fuso = prev["fuso"] if prev else local.municipio.fuso
    linhas = [f"📍 {local.rotulo}"]
    alertas_txt = bloco_alertas(alertas, estado_fontes, fuso, agora_local)
    if pedido.intencao in {"alerta"} or alertas:
        linhas += ["", alertas_txt]
    if prev:
        linhas.append("")
        linhas.append("📊 PREVISÃO (modelo meteorológico, não é alerta oficial)")
        foco = _foco(pedido, prev, agora_local, alertas, texto_original)
        if foco:
            linhas.append(foco)
        for i, dia in enumerate(pedido.dias[:5]):
            rot = pedido.rotulo_periodo if len(pedido.dias) == 1 else \
                ("hoje" if dia == agora_local.date() else DIAS_EXTENSO[dia.weekday()])
            bloco = _resumo_dia(prev, dia.isoformat(), rot, agora_local, detalhado=len(pedido.dias) <= 2)
            if bloco:
                linhas += ["", bloco]
        if pedido.intencao != "alerta" and not alertas:
            linhas += ["", alertas_txt]
        linhas += ["", rodape_fonte(prev, fuso)]
    else:
        linhas += ["", "⚠️ A previsão está temporariamente indisponível nas fontes que consulto. "
                   "Tente de novo em alguns minutos."]
        if pedido.intencao != "alerta" and not alertas:
            linhas += ["", alertas_txt]
    linhas += ["", assinatura]
    return "\n".join(linhas)[:990]


def _foco(pedido, prev, agora_local, alertas=(), texto_original="") -> str | None:
    dia = pedido.dias[0].isoformat()
    d = prev["dias"].get(dia)
    if not d:
        return None
    eh_hoje = dia == agora_local.strftime("%Y-%m-%d")
    horas = horas_do_dia(prev, dia, agora_local if eh_hoje else None)
    i = pedido.intencao
    if i == "horario":
        j = janela_chuva(horas)
        return f"🕒 Chuva mais provável {j}." if j else "🕒 Não há horário com chance relevante de chuva no período."
    if i == "acumulado":
        if d.get("mm") is None:
            return "💧 O acumulado não está disponível nesta fonte agora."
        return f"💧 Acumulado previsto: {_num(d['mm'], 1)} mm no dia" + (
            " — volume alto, atenção." if d["mm"] >= 30 else ".")
    if i == "vento":
        txt = f"💨 Vento máximo de {_num(d['vento'])} km/h"
        return txt + (f" e rajadas de até {_num(d['rajada'])} km/h." if d.get("rajada") else ".")
    if i == "guarda_chuva":
        p, mm = d.get("prob"), d.get("mm") or 0
        if (p is not None and p >= 50) or mm >= 2:
            return "☂️ Sim, leve o guarda-chuva."
        if (p is not None and p >= 25) or mm >= 0.5:
            return "☂️ Vale levar por precaução."
        return "☂️ Pela previsão, não deve precisar."
    if i == "praia":
        p = d.get("prob") or 0
        if p < 30 and (d.get("tmax") or 0) >= 26:
            return "🏖️ Pela previsão, dá praia: pouca chance de chuva e calor. Use protetor."
        if p < 30:
            return "🏖️ Sem muita chuva, mas a temperatura não ajuda tanto."
        return "🏖️ Pela previsão, há chance considerável de chuva. Não é o melhor dia."
    if i == "alerta":
        partes = []
        if alertas:
            a = alertas[0]
            nivel = a["titulo"] if a["fonte"] == "INMET" else f"{a['titulo']} ({a['nivel']})"
            partes.append(f"🚨 Nível mais alto vigente: {nivel} — {a['orgao']}.")
        if "graniz" in texto_original.casefold() or "pedra" in texto_original.casefold():
            cods = {h.get("cod") for h in horas} | {d.get("cod")}
            if cods & {96, 99}:
                partes.append("🧊 O modelo indica trovoadas com possibilidade de granizo.")
            elif any(c is not None for c in cods):
                partes.append("🧊 O modelo não indica granizo para o período (granizo é difícil de prever com antecedência).")
        return " ".join(partes) or None
    if i == "infra":
        return ("ℹ️ Sobre abertura de comportas e interdição de estradas eu não tenho uma fonte "
                "oficial automática. Confira nos canais oficiais da operadora da represa, da "
                "concessionária da rodovia, da PRF e da Defesa Civil.")
    return None


def resposta_publica(pedido, local, prev, alertas, semente) -> str:
    """Resumo curto e verdadeiro para responder o comentário."""
    partes = []
    if prev:
        dia = pedido.dias[0].isoformat()
        d = prev["dias"].get(dia)
        if d:
            txt = f"{local.municipio.nome} {pedido.rotulo_periodo}: {_num(d['tmin'])}° a {_num(d['tmax'])}°"
            if d.get("prob") is not None:
                txt += f", chuva {_num(d['prob'])}%"
            if d.get("mm") is not None and d["mm"] >= 1:
                txt += f" (até {_num(d['mm'], 1)} mm)"
            partes.append(txt + ".")
    if alertas:
        a = alertas[0]
        nivel = a["nivel"] if a["fonte"] == "INMET" else a["titulo"]
        partes.append(f"{_icone(a)} Aviso oficial {a['orgao']} vigente: {a['evento']} ({nivel}).")
        if any(grave(x) for x in alertas):
            partes.append(SEGURANCA[tema(a["evento"])] + " Emergência: 199 / 193.")
    elif not prev:
        return ""
    abertura = _escolher(["", "📍 ", "🌦️ ", "👀 "], semente)
    return (abertura + " ".join(partes))[:600]


def social(tipo: str, semente: str, handle: str) -> str:
    if tipo == "agradecimento":
        op = ["Nós que agradecemos! 💙", "Por nada! Conte com a gente. 🌦️",
              "Disponha! Qualquer dúvida do tempo, é só chamar. ☀️", "Valeu você! 🙌"]
    elif tipo == "elogio":
        op = ["Obrigado pelo carinho! 💙", "Que bom que está ajudando! 🌦️",
              "Valeu demais! A Bia e o Bira agradecem. 🙌", "Fico feliz! Compartilhe com quem precisa. ☀️"]
    else:
        op = ["Oi! Me diga a cidade ou o bairro que eu te passo a previsão. 🌦️",
              "Olá! Qual cidade você quer consultar? 📍"]
    return _escolher(op, semente)


PEDIR_CIDADE = ("Me diga a cidade (ou o bairro) que eu te passo a previsão e os alertas "
                "oficiais. Ex.: \"Resende amanhã\" ou \"Tem alerta em Barra Mansa?\" 🌦️")
