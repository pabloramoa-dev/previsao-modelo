"""Textos de resposta. Previsão (modelo) e alerta oficial sempre separados."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .alertas import COR_INMET, SEGURANCA, grave, tema
from .clima import DESCRICAO_WMO, ceu_do_dia, horas_do_dia, janela_chuva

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


def _curto(texto: str, limite: int = 110) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= limite else texto[:limite].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def _frase(evento: str) -> str:
    return evento[:1].upper() + evento[1:].lower() if evento.isupper() else evento


def alerta_publico(alertas, fuso) -> str:
    """Alerta enxuto para comentário: sem link (não é clicável ali) e sem frase repetida."""
    a = alertas[0]
    if a["fonte"] == "INMET":
        linha = f"{_icone(a)} Alerta do INMET: {_frase(a['evento'])} — {a['titulo']}."
    else:
        linha = f"{_icone(a)} Alerta da {a['orgao']}: {_curto(_frase(a['evento']))} (nível: {a['nivel']})."
    inicio = datetime.fromisoformat(a["inicio"]).replace(tzinfo=timezone.utc)
    if inicio > datetime.now(timezone.utc):
        linha += f" De {_hora_local(a['inicio'], fuso)} até {_hora_local(a['fim'], fuso)}."
    else:
        linha += f" Válido até {_hora_local(a['fim'], fuso)}."
    t = tema(a["evento"])
    dica = SEGURANCA[t] + " " if t != "geral" else ""
    return linha + f"\n🛟 {dica}Emergência: Defesa Civil 199 · Bombeiros 193."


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
        dicas = [SEGURANCA[t] for t in temas if t != "geral"][:2] + [SEGURANCA["geral"]]
        linhas.append("🛟 " + " ".join(dicas))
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
    if d.get("sens") is not None and d["sens"] >= (d["tmax"] or 0) + 2:
        partes.append(f"sensação de até {_num(d['sens'])}°")
    # Hoje: só o que falta do dia (às 20h não interessa a chuva das 9h).
    prob, mm = d.get("prob"), d.get("mm")
    if eh_hoje and horas and agora_local.hour >= 6:
        probs = [h["prob"] for h in horas if h.get("prob") is not None]
        mms = [h["mm"] for h in horas if h.get("mm") is not None]
        prob = max(probs) if probs else prob
        mm = round(sum(mms), 1) if mms else mm
    ceu = ceu_do_dia(dict(d, prob=prob, mm=mm), horas)
    if ceu in DESCRICAO_WMO:
        partes.append(DESCRICAO_WMO[ceu])
    chuva = []
    if prob is not None and prob < 20 and (mm or 0) < 0.5:
        chuva.append("não deve chover")
    else:
        if prob is not None:
            chuva.append(f"{_num(prob)}% de chance")
        if mm is not None:
            chuva.append("volume baixo" if mm < 0.5 else f"até {_num(mm, 1)} mm")
    if chuva and eh_hoje and agora_local.hour >= 12:
        chuva[-1] += " no restante do dia"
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
                _rotulo(dia, agora_local)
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


def _rotulo(dia, agora_local) -> str:
    falta = (dia - agora_local.date()).days
    if falta == 0:
        return "hoje"
    if falta == 1 and dia.weekday() < 5:
        return "amanhã"
    return DIAS_EXTENSO[dia.weekday()]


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


def resposta_varios(itens, alertas, fontes, agora_local) -> str:
    """Duas ou três cidades na mesma mensagem: um bloco curto para cada."""
    blocos = []
    if alertas:
        blocos.append(alerta_publico(alertas, "America/Sao_Paulo"))
    prev = None
    for pedido, local, p in itens:
        linhas = [f"📍 {local.rotulo}"]
        if p:
            prev = p
            for dia in pedido.dias[:2]:
                rotulo = pedido.rotulo_periodo if len(pedido.dias) == 1 else _rotulo(dia, agora_local)
                r = _resumo_dia(p, dia.isoformat(), rotulo, agora_local, detalhado=False)
                if r:
                    linhas.append(r)
        else:
            linhas.append("⚠️ Previsão temporariamente indisponível.")
        blocos.append("\n".join(linhas))
    if prev:
        blocos.append(rodape_fonte(prev, prev["fuso"]))
    return "\n\n".join(blocos)


def resposta_publica(pedido, local, prev, alertas, fontes, agora_local, texto_original) -> str:
    """Responde à consulta na própria conversa do comentário."""
    partes = [f"📍 {local.rotulo}"]
    fuso = prev["fuso"] if prev else local.municipio.fuso
    if alertas:
        partes.append(alerta_publico(alertas, fuso))
    elif pedido.intencao == "alerta":
        partes.append(bloco_alertas([], fontes, fuso, agora_local))
    if prev:
        foco = _foco(pedido, prev, agora_local, alertas, texto_original)
        if foco:
            partes.append(foco)
        for dia in pedido.dias[:5]:
            rotulo = pedido.rotulo_periodo if len(pedido.dias) == 1 else _rotulo(dia, agora_local)
            resumo = _resumo_dia(prev, dia.isoformat(), rotulo, agora_local, detalhado=False)
            if resumo:
                partes.append(resumo)
        partes.append(rodape_fonte(prev, fuso))
    else:
        partes.append("⚠️ Previsão temporariamente indisponível. Tente novamente em alguns minutos.")
    return "\n\n".join(partes)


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


def pedir_cidade(a: str = "Resende", b: str = "Barra Mansa") -> str:
    """Exemplos com cidades do próprio perfil (o do RS não sugere Resende)."""
    return (f"Me diga a cidade (ou o bairro) que eu te passo a previsão e os alertas "
            f"oficiais. Ex.: \"{a} amanhã\" ou \"Tem alerta em {b}?\" 🌦️")
