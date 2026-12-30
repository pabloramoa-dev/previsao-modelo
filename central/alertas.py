"""Alertas oficiais: INMET (avisos meteorológicos) e Defesa Civil via IDAP (CAP).

- Um aviso oficial vigente da Defesa Civil basta, sem exigir o INMET.
- INMET usa as cores oficiais: Amarelo = perigo potencial, Laranja = perigo,
  Vermelho = grande perigo.
- A classificação da Defesa Civil é preservada como veio (título/severidade CAP).
- Ligação com o município sempre pelo código IBGE (7 dígitos); nome só quando
  vem acompanhado da UF, para não confundir homônimos.
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timedelta, timezone

import requests
from defusedxml import ElementTree as XML

INMET = "https://apiprevmet3.inmet.gov.br"
IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}

COR_INMET = {"Moderate": ("amarelo", "perigo potencial", "🟡"),
             "Severe": ("laranja", "perigo", "🟠"),
             "Extreme": ("vermelho", "grande perigo", "🔴")}
FOLGA_RETIRADA = 45 * 60  # segundos sem aparecer na lista do INMET
ORDEM = {"Extreme": 3, "Severe": 2, "Moderate": 1, "Minor": 0, "Unknown": 0}
SEV_PT = {"Extreme": "extrema", "Severe": "severa", "Moderate": "moderada", "Minor": "baixa",
          "Unknown": "não informada"}

SEGURANCA = {
    "chuva": "Evite áreas alagadas e encostas; não atravesse ruas ou rios com correnteza.",
    "vento": "Fique longe de árvores, postes e estruturas soltas; recolha objetos do quintal.",
    "granizo": "Proteja-se em local coberto e longe de janelas; não abrigue sob árvores.",
    "calor": "Evite sol e esforço físico entre 10h e 16h; atenção a idosos, crianças e animais.",
    "geral": "Siga as orientações da Defesa Civil. Emergência: Defesa Civil 199 · Bombeiros 193.",
}


def _utc(iso: str) -> str:
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(hours=-3)))
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _campo(no, nome):
    return (no.findtext("c:" + nome, "", NS) or "").strip()


def tema(evento: str) -> str:
    e = evento.casefold()
    if re.search(r"calor", e):
        return "calor"
    if re.search(r"granizo", e):
        return "granizo"
    if re.search(r"vendaval|vento|ciclone|tornado", e):
        return "vento"
    if re.search(r"chuv|tempest|temporal|inunda|alaga|enxurr|desliza|enchent|massa|transbord", e):
        return "chuva"
    return "geral"


class Alertas:
    def __init__(self, banco, catalogo, sessao=None):
        self.banco = banco
        self.cat = catalogo
        self.http = sessao or requests.Session()
        self.nome_uf = {}
        for m in catalogo.por_ibge.values():
            self.nome_uf[(_n(m.nome), m.uf)] = m.ibge

    # ------------------------------------------------------------ coleta
    def atualizar_inmet(self) -> int:
        try:
            r = self.http.get(INMET + "/avisos/ativos", timeout=(10, 30), allow_redirects=False)
            r.raise_for_status()
            ativos = r.json()
            itens = (ativos.get("hoje") or []) + (ativos.get("futuro") or [])
            if not isinstance(itens, list):
                raise ValueError("formato inesperado")
            novos = 0
            for item in itens:
                ident = str(item.get("id", ""))
                if not ident.isdecimal():
                    continue
                codigos = set(re.findall(r"\((\d{7})\)", str(item.get("municipios", ""))))
                codigos |= set(re.findall(r"\b(\d{7})\b", str(item.get("geocodes", ""))))
                chave = "inmet:" + ident
                if self._existe(chave):
                    self._tocar(chave, codigos)
                    continue
                cap = self.http.get(f"{INMET}/avisos/rss/{ident}", timeout=(10, 30),
                                    allow_redirects=False)
                cap.raise_for_status()
                for a in self._ler_cap_inmet(cap.content, ident, codigos):
                    self._gravar(a)
                    novos += 1
            # Só com a lista completa ("hoje" e "futuro") dá para saber o que saiu dela.
            if isinstance(ativos.get("hoje"), list) and isinstance(ativos.get("futuro"), list):
                self._retirar_encerrados()
            self.banco.fonte("inmet", True)
            return novos
        except Exception as exc:  # noqa: BLE001
            self.banco.fonte("inmet", False, type(exc).__name__ + ": " + str(exc)[:120])
            self.banco.falha("fonte", "", "inmet", type(exc).__name__)
            return 0

    def _ler_cap_inmet(self, xml, ident, codigos):
        raiz = XML.fromstring(xml)
        if _campo(raiz, "status") != "Actual" or not _campo(raiz, "sender").lower().endswith("inmet.gov.br"):
            return []
        saida = []
        for info in raiz.findall("c:info", NS):
            sev = _campo(info, "severity")
            evento = _campo(info, "event")
            inicio = _campo(info, "onset") or _campo(info, "effective") or _campo(raiz, "sent")
            fim = _campo(info, "expires")
            if not fim or not evento:
                continue
            mun = set(codigos)
            for p in info.findall("c:parameter", NS):
                if _n(_campo(p, "valueName")) in {"municipios", "geocodes", "municipio"}:
                    mun |= set(re.findall(r"\((\d{7})\)", _campo(p, "value")))
                    mun |= set(re.findall(r"\b(\d{7})\b", _campo(p, "value")))
            cor = COR_INMET.get(sev)
            web = _campo(info, "web")
            if not re.fullmatch(r"https://(?:alertas2|avisos)\.inmet\.gov\.br/\d+/?", web or ""):
                web = f"https://alertas2.inmet.gov.br/{ident}"
            saida.append(dict(chave="inmet:" + ident, fonte="INMET", orgao="INMET", evento=evento,
                              severidade=sev, nivel=(cor[0] if cor else "oficial"),
                              titulo=(f"{cor[0].capitalize()} ({cor[1]})" if cor else sev),
                              inicio=_utc(inicio), fim=_utc(fim),
                              municipios=",".join(sorted(m for m in mun if m in self.cat.por_ibge)),
                              descricao=_campo(info, "description")[:800],
                              instrucoes=_campo(info, "instruction")[:600], url=web))
        return saida

    def atualizar_idap(self) -> int:
        try:
            r = self.http.get(IDAP, timeout=(10, 60), allow_redirects=False)
            r.raise_for_status()
            raiz = XML.fromstring(r.content)
            alertas = [raiz] if raiz.tag == "{%s}alert" % NS["c"] else raiz.findall(".//c:alert", NS)
            cancelados = set()
            for a in alertas:
                if _campo(a, "msgType") in {"Cancel", "Update"}:
                    for ref in _campo(a, "references").split():
                        partes = ref.split(",")
                        if len(partes) >= 2:
                            cancelados.add(partes[1])
            novos = 0
            for a in alertas:
                ident = _campo(a, "identifier")
                if (not ident or ident in cancelados or _campo(a, "status") != "Actual"
                        or _campo(a, "scope") != "Public" or _campo(a, "msgType") not in {"Alert", "Update"}):
                    continue
                for n, info in enumerate(a.findall("c:info", NS)):
                    fim = _campo(info, "expires")
                    if not fim:
                        continue
                    codigos = self._municipios_cap(info)
                    if not codigos:
                        continue
                    sev = _campo(info, "severity") or "Unknown"
                    chave = "dc:" + hashlib.sha1(f"{ident}:{n}".encode()).hexdigest()[:20]
                    titulo = _campo(info, "headline") or _campo(info, "event")
                    a_dict = dict(chave=chave, fonte="Defesa Civil",
                                  orgao=_campo(info, "senderName") or "Defesa Civil",
                                  evento=_campo(info, "event"), severidade=sev,
                                  nivel=SEV_PT.get(sev, sev), titulo=titulo,
                                  inicio=_utc(_campo(info, "onset") or _campo(info, "effective")
                                              or _campo(a, "sent")), fim=_utc(fim),
                                  municipios=",".join(sorted(codigos)),
                                  descricao=_campo(info, "description")[:800],
                                  instrucoes=_campo(info, "instruction")[:600],
                                  url=_campo(info, "web") or "https://idap.mdr.gov.br/")
                    if not self._existe(chave):
                        novos += 1
                    self._gravar(a_dict)
            self.banco.fonte("defesa_civil_idap", True)
            return novos
        except Exception as exc:  # noqa: BLE001
            self.banco.fonte("defesa_civil_idap", False, type(exc).__name__ + ": " + str(exc)[:120])
            self.banco.falha("fonte", "", "idap", type(exc).__name__)
            return 0

    def _municipios_cap(self, info) -> set[str]:
        cods = set()
        textos = []
        for area in info.findall("c:area", NS):
            textos.append(_campo(area, "areaDesc"))
            for geo in area.findall("c:geocode", NS):
                textos.append(_campo(geo, "value"))
        for p in info.findall("c:parameter", NS):
            if re.search(r"MUNICIP|IBGE|GEOCOD", _campo(p, "valueName").upper()):
                textos.append(_campo(p, "value"))
        for t in textos:
            cods |= {c for c in re.findall(r"\b(\d{7})\b", t) if c in self.cat.por_ibge}
            for nome, uf in re.findall(r"([A-Za-zÀ-ú' .\-]{3,60}?)\s*[/\-]\s*([A-Z]{2})\b", t):
                ibge = self.nome_uf.get((_n(nome.strip(" -")), uf))
                if ibge:
                    cods.add(ibge)
        return cods

    # ------------------------------------------------------------ armazenamento
    def _existe(self, chave):
        with self.banco.conexao() as c:
            return c.execute("SELECT 1 FROM alertas WHERE chave=?", (chave,)).fetchone() is not None

    def _tocar(self, chave, codigos):
        with self.banco.transacao() as c:
            c.execute("UPDATE alertas SET visto=? WHERE chave=?", (time.time(), chave))

    def _retirar_encerrados(self):
        """Aviso que o INMET tirou da lista (substituído ou cancelado) não é mais vigente,
        mesmo que a validade original ainda não tenha passado. A folga evita apagar tudo
        por uma única resposta incompleta; se o aviso voltar à lista, é lido de novo."""
        with self.banco.transacao() as c:
            c.execute("DELETE FROM alertas WHERE chave LIKE 'inmet:%' AND visto<?",
                      (time.time() - FOLGA_RETIRADA,))

    def _gravar(self, a):
        with self.banco.transacao() as c:
            c.execute("INSERT INTO alertas (chave,fonte,orgao,evento,severidade,nivel,titulo,inicio,fim,"
                      "municipios,descricao,instrucoes,url,visto,novo) VALUES "
                      "(:chave,:fonte,:orgao,:evento,:severidade,:nivel,:titulo,:inicio,:fim,:municipios,"
                      ":descricao,:instrucoes,:url,:visto,1) ON CONFLICT(chave) DO UPDATE SET "
                      "fim=excluded.fim, municipios=excluded.municipios, severidade=excluded.severidade,"
                      " nivel=excluded.nivel, titulo=excluded.titulo, visto=excluded.visto",
                      {**a, "visto": time.time()})

    # ------------------------------------------------------------ consulta
    def vigentes(self, ibge: str, ate_horas: int = 48) -> list[dict]:
        agora = datetime.now(timezone.utc)
        limite = (agora + timedelta(hours=ate_horas)).strftime("%Y-%m-%dT%H:%M:%S")
        agora_s = agora.strftime("%Y-%m-%dT%H:%M:%S")
        with self.banco.conexao() as c:
            linhas = c.execute(
                "SELECT * FROM alertas WHERE fim>? AND inicio<=? AND (','||municipios||',') LIKE ?",
                (agora_s, limite, f"%,{ibge},%")).fetchall()
        lista = [dict(l) for l in linhas]
        lista.sort(key=lambda a: (-ORDEM.get(a["severidade"], 0), a["inicio"]))
        return lista

    def estado_fontes(self) -> dict:
        f = self.banco.fontes()
        return {k: f.get(k, {}).get("ok") for k in ("inmet", "defesa_civil_idap")}


def _n(s):
    from .geo import norm
    return norm(s)


def grave(alerta: dict) -> bool:
    return ORDEM.get(alerta.get("severidade"), 0) >= 2
