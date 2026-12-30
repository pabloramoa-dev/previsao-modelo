"""Interpretação por regras (sem IA paga): intenção e período da pergunta."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from .geo import norm

DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4,
        "sabado": 5, "domingo": 6}

INTENCOES = [
    # (intenção, padrão sobre texto normalizado) — ordem importa
    ("infra", r"\b(funil|comporta|represa|barragem|furnas|light|vertedouro|serra das araras|"
              r"interdi|bloquei|rodovia|dutra|br ?116|br ?101|br ?393|rio sp|ccr|pista)"),
    ("alerta", r"\b(alerta|aviso|defesa civil|nivel|perigo|risco|alagamento|alagar|"
               r"enchente|inunda|deslizamento|desliza|granizo|pedra de gelo|temporal|"
               r"tempestade|vendaval|ciclone|tornado|sirene|transbord)"),
    ("horario", r"\b(que horas?|qual horario|horario|a partir de que|quando (?:vai|comeca|para|volta)|"
                r"comeca a chover|que hora|ate que horas?)"),
    ("acumulado", r"\b(acumulado|quantos? (?:mm|milimetros?)|mm\b|milimetro|chover muito|"
                  r"muita chuva|quanto (?:vai )?chover|volume)"),
    ("vento", r"\b(vento|ventania|rajada|ventar|venta)"),
    ("guarda_chuva", r"\b(guarda ?chuva|sombrinha|capa de chuva)"),
    ("praia", r"\b(praia|piscina|cachoeira|sol forte|dar praia|banho de mar)"),
    ("temperatura", r"\b(calor|frio|temperatura|graus|quente|esfriar|esquentar)"),
    ("chuva", r"\b(chuv|chover|chove|garoa|molhar|seco)"),
]

MENCAO = re.compile(r"@[\w.]+")

AGRADECE = r"\b(obrigad|valeu|vlw|brigad|agradec|thanks|tmj)"
ELOGIO = r"\b(parabens|excelente\b|otim[oa]s?\b|maravilh|amo\b|amei\b|adoro\b|adorei\b|top\b|show\b|"\
         r"muito bom|incrivel|melhor perfil|melhores|sensacional|acertaram|acertou|acertam)"
# Desabafo não é elogio: "pelo amor de Deus", "show de horror", "ótimo, mais calor"...
DESABAFO = r"\b(inferno|calor|socorro|pqp|porra|merda|aguento|insuportavel|morr\w+|horror|horrivel|"\
           r"misericordia|deus|nao|nunca|pior|ruim|el nino)\b"
SAUDACAO = r"^(oi+|ola|bom dia|boa tarde|boa noite|e ai|opa|salve|hey)\b"
RISADA = r"^(k{3,}|(?:ha){2,}|(?:rs){2,})$"


@dataclass
class Pedido:
    intencao: str            # previsao|alerta|horario|acumulado|vento|guarda_chuva|praia|
                             # temperatura|chuva|infra|agradecimento|elogio|saudacao|vazio
    dias: list[date]
    rotulo_periodo: str
    social: str | None = None  # agradecimento/elogio junto com pedido
    explicito: bool = False    # a pessoa disse o dia ("amanhã", "sábado", "31/12")


# Pergunta de verdade sobre o tempo (para comentários sem cidade): evita responder
# "me diga a cidade" a quem só está reclamando do calor.
PERGUNTA = (r"\b(previsao (?:para|pra|de|do|da)|qual (?:e )?a? ?(?:previsao|temperatura)|"
            r"quando (?:\w+ ){0,3}(?:chuva|chover|esfria\w*|refresca\w*|frio|melhora\w*|ameniza\w*)|"
            r"(?:vai|sera que vai) (?:chover|esfriar|ventar|refrescar|melhorar|fazer (?:frio|calor|sol))|"
            r"que horas? (?:\w+ ){0,3}(?:chuva|chover)|tem (?:previsao|alerta|aviso)|"
            r"como (?:vai|sera|fica|esta) (?:\w+ ){0,3}(?:tempo|clima|previsao)|"
            r"(?:levar|preciso de) guarda ?chuva)")


def pergunta_sem_cidade(texto: str) -> bool:
    t = norm(MENCAO.sub(" ", texto))
    palavras = t.split()
    if not palavras or len(palavras) > 16:
        return False
    if re.fullmatch(r"(?:e |e para |e pra )?(?:hoje|amanha|depois de amanha|sabado|domingo|"
                    r"(?:no |o )?fim de semana|semana que vem)", t):
        return True
    return bool(re.search(PERGUNTA, t))


def _data_escrita(texto: str, hoje: date) -> date | None:
    """"31/12", "dia 31", "réveillon"."""
    t = norm(texto)
    m = re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/\d{2,4})?(?![\d/])", texto)
    dia, mes = (int(m[1]), int(m[2])) if m else (None, None)
    if dia is None:
        m = re.search(r"\bdia (\d{1,2})\b(?! (?:graus|anos))", t)
        if m:
            dia = int(m[1])
    if dia is None and re.search(r"\b(reveillon|virada do ano|noite da virada|vespera de ano novo)\b", t):
        dia, mes = 31, 12
    if dia is None:
        return None
    for salto in range(0, 13):
        ano, m0 = hoje.year + (hoje.month - 1 + salto) // 12, (hoje.month - 1 + salto) % 12 + 1
        if mes and m0 != mes:
            continue
        try:
            d = date(ano, m0, dia)
        except ValueError:
            continue
        if d >= hoje:
            return d
    return None


def periodo(texto_norm: str, hoje: date) -> tuple[list[date], str]:
    t = " " + texto_norm + " "
    if re.search(r" depois de amanha ", t):
        d = hoje + timedelta(days=2)
        return [d], "depois de amanhã"
    if re.search(r" (amanha|amanhan|amanh) ", t):
        return [hoje + timedelta(days=1)], "amanhã"
    if re.search(r" (fim de semana|final de semana|fds|fim de semana) ", t):
        sab = hoje + timedelta(days=(5 - hoje.weekday()) % 7)
        if hoje.weekday() == 6:
            return [hoje], "domingo (hoje)"
        dom = sab + timedelta(days=1)
        return [sab, dom], "fim de semana"
    for nome, wd in DIAS.items():
        if re.search(rf" (?:na |no |nessa |nesse |essa |esse |proxim[oa] )?{nome}(?:[ -]feira)? ", t):
            delta = (wd - hoje.weekday()) % 7
            d = hoje + timedelta(days=delta)
            rot = "hoje" if delta == 0 else (f"{nome}-feira" if wd < 5 else nome)
            rot = rot.replace("sabado", "sábado").replace("terca", "terça")
            return [d], rot
    if re.search(r" (semana|proximos dias|essa semana|7 dias) ", t):
        return [hoje + timedelta(days=i) for i in range(5)], "próximos dias"
    return [hoje], "hoje"


def interpretar(texto: str, hoje: date) -> Pedido:
    texto = MENCAO.sub(" ", texto)
    t = norm(texto)
    dias, rotulo = periodo(t, hoje)
    explicito = rotulo != "hoje" or bool(re.search(r"\b(hoje|hj|agora|hoje a noite)\b", t))
    data = _data_escrita(texto, hoje)
    if data and (not explicito or rotulo in {"hoje", "amanhã"}):
        falta = (data - hoje).days
        rotulo = {0: "hoje", 1: "amanhã", 2: "depois de amanhã"}.get(falta, f"dia {data.day}")
        dias, explicito = [data], True
    social = None
    if re.search(AGRADECE, t):
        social = "agradecimento"
    elif re.search(ELOGIO, t) and not re.search(DESABAFO, t):
        social = "elogio"
    intencao = "previsao"
    for nome, padrao in INTENCOES:
        if re.search(padrao, t):
            intencao = nome
            break
    if intencao == "previsao" and social and len(t.split()) <= 8:
        return Pedido(social, dias, rotulo)
    if intencao == "previsao" and (re.search(SAUDACAO, t) and len(t.split()) <= 3):
        return Pedido("saudacao", dias, rotulo)
    if not t or re.fullmatch(RISADA, t.replace(" ", "")):
        return Pedido("vazio", dias, rotulo)
    return Pedido(intencao, dias, rotulo, social, explicito)
