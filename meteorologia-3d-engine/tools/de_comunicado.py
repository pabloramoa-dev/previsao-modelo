"""Converte o roteiro do "Comunicado em dupla" (o mesmo YAML que a rede já
usa para ALERTAS, radar, eventos e lembretes) no roteiro do motor 3D.

A validação, a alternância Bia/Bira, a validade e a troca de {arroba}/{marca}
são as do próprio repositório (hyperframes/comunicado_dupla.py), então o vídeo
3D diz exatamente o que o vídeo 2D diria. Qualquer pipeline que já gera esse
YAML ganha a versão 3D sem mudar nada no roteiro.

  python meteorologia-3d-engine/tools/de_comunicado.py output/plantao/roteiro.yaml \
      --saida output/edu3d/roteiro.yaml [--consulta output/plantao/consulta.json] [--cenario floripa]
"""
import argparse, json, re, sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ / "hyperframes"), str(RAIZ)]

GRAU = {"amarelo": "amarelo", "yellow": "amarelo", "moderate": "amarelo", "laranja": "laranja", "orange": "laranja",
        "severe": "laranja", "vermelho": "vermelho", "red": "vermelho", "extreme": "vermelho"}


def grau_de(texto):
    t = (texto or "").lower()
    for k, v in GRAU.items():       # palavra inteira: "Redenção" não é "red"
        if re.search(rf"(?<!\w){k}(?!\w)", t):
            return v
    return None


def evento_de(texto, ceu):
    """Clima 3D do alerta, pelo texto oficial (nunca inventa fenômeno)."""
    t = (texto or "").lower()
    ev = []
    if any(k in t for k in ("tempestade", "temporal", "chuva", "chuvas", "alagamento", "inunda")): ev.append("chuva")
    if "granizo" in t: ev.append("granizo")
    if any(k in t for k in ("vento", "vendaval", "rajada", "ciclone")): ev.append("vento")
    if any(k in t for k in ("calor", "onda de calor", "baixa umidade", "seca")): ev.append("calor")
    if any(k in t for k in ("frio", "geada", "massa de ar polar")): ev.append("frio")
    if any(k in t for k in ("nevoeiro", "neblina")): ev.append("nevoeiro")
    if not ev:
        ev = {"tempestade": ["chuva"], "chuva": ["chuva"], "calor": ["calor"], "frio": ["frio"]}.get(ceu or "", ["chuva"])
    return ev


def linhas_capa(titulo, larg=18):
    """Quebra o título em até 2 linhas equilibradas para a capa."""
    p = titulo.replace("—", " ").split()
    if len(titulo) <= larg or len(p) < 2:
        return [titulo]
    melhor = min(range(1, len(p)), key=lambda i: abs(len(" ".join(p[:i])) - len(" ".join(p[i:]))))
    return [" ".join(p[:melhor]), " ".join(p[melhor:])]


ALAGA = ("alagamento", "inunda", "enxurrada", "enchente", "transbord", "hidrológic", "hidrologic")
SEV = {"Extreme": 3, "Severe": 2, "Moderate": 1, "Minor": 0}
MEDIDA = re.compile(r"(\d+(?:[.,]\d+)?)(?:\s*(?:e|a|-|–)\s*(\d+(?:[.,]\d+)?))?\s*(mm\s*/\s*(?:h|dia)|mm\s+em\s+\d+\s*h(?:oras?)?|mm|km\s*/\s*h)(?!\w)", re.I)
ORIENTA = re.compile(r"^(não|evite|procure|fique|afaste|durante|quem mora|acompanhe|siga|beba|desligue|busque|mantenha)", re.I)


def medidas(texto, oficial=""):
    """Números do próprio aviso (chuva e vento), o maior de cada um. O rótulo
    respeita o texto oficial: faixa = ATÉ, "superior a" = ACIMA DE, senão DE."""
    achou = {}
    for m in MEDIDA.finditer(texto or ""):
        a, b, un = m.group(1), m.group(2), re.sub(r"\s*/\s*", "/", m.group(3).lower())
        val = b or a
        tipo = "VENTO" if un.startswith("km") else "CHUVA"
        antes = (texto[max(0, m.start() - 18):m.start()]).lower()
        fonte = re.search(r"(superior|acima|maior|mais)[^.\d]{0,12}" + re.escape(val) + r"\s*" + un[:2], (oficial or "").lower())
        rot = ("ACIMA DE" if fonte or re.search(r"(superior|acima|maior|mais)[^.\d]{0,12}$", antes)
               else "A PARTIR DE" if re.search(r"a partir de\s*$", antes) else "ATÉ" if b or re.search(r"até\s*$", antes) else "DE")
        n = float(val.replace(",", "."))
        if tipo not in achou or n > achou[tipo][0]:
            achou[tipo] = (n, {"rotulo": f"{tipo} {rot}", "valor": val, "unidade": un})
    return [achou[k][1] for k in ("CHUVA", "VENTO") if k in achou]


def ate_quando(quando):
    m = re.search(r"\baté\s+(.+)$", quando or "", re.I)
    if not m:
        return ""
    t = re.sub(r"\s+(\d{1,2}h)", r" · \1", m.group(1).strip().rstrip("."))
    return f"ATÉ {t}".upper() if len(t) <= 30 else ""


def orientacao_de(fala):
    """Só a orientação da fala (sem fonte, validade e telefones), para o cartão."""
    fala = re.split(r"\b(?:Em emergência|Emergência)", fala)[0]
    fr = [f.strip() for f in re.split(r"(?<=[.!?])\s+", fala) if ORIENTA.match(f.strip())]
    fr = [f for f in fr if "descrição" not in f.lower() and "perfil" not in f.lower()][:2]
    if len(" ".join(fr)) > 120:
        fr = fr[:1]
    return " ".join(fr) if fr and len(fr[0]) <= 120 else ""


def juntar(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " e " + xs[-1]


def citadas(cidades, fala):
    """Cidades do aviso que a 1ª fala diz, na ordem em que são ditas."""
    achou, resto = [], fala
    for c in sorted(set(cidades), key=len, reverse=True):     # "São José dos Campos" antes de "São José"
        m = re.search(rf"(?<!\w){re.escape(c)}(?!\w)", resto)
        if m:
            achou.append((m.start(), c)); resto = resto[:m.start()] + "#" * len(c) + resto[m.end():]
    return [c for _, c in sorted(achou)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("comunicado")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--consulta", help="consulta.json do plantão (lista completa de cidades)")
    ap.add_argument("--cenario", default="cidade-rio")
    ap.add_argument("--ignorar-validade", action="store_true", help="só para teste; nunca publicar")
    ap.add_argument("--modelo", type=int, default=1, choices=(1, 2), help="2 = cenas guiadas pela fala (temas/alerta/cenas_v2.js)")
    a = ap.parse_args()

    import comunicado_dupla as CD
    from src.previsao import estado
    bruto = yaml.safe_load(open(a.comunicado, encoding="utf-8"))
    meta, bat, falante = CD.carregar_roteiro(a.comunicado, ignorar_validade=a.ignorar_validade)
    cidades, oficial = [], ""
    if a.consulta and Path(a.consulta).exists():
        c = json.load(open(a.consulta, encoding="utf-8"))
        c = c if isinstance(c, dict) else {}
        avs = c.get("avisos_oficiais") or c.get("avisos_oficiais_correspondentes") or c.get("avisos_novos") or c.get("avisos") or c.get("alertas") or []
        oficial = " ".join(re.sub(r"<[^>]+>", " ", f'{av.get("descricao") or ""} {av.get("riscos") or ""}') for av in avs)
        # só as cidades do nível mais grave: é o que a narração anuncia
        topo = max((SEV.get(av.get("severidade"), 2) for av in avs), default=0)
        for av in [x for x in avs if SEV.get(x.get("severidade"), 2) == topo and x.get("severidade") in (*SEV, None)]:
            for nome in av.get("cidades") or []:
                if nome not in cidades:
                    cidades.append(nome)
    if not cidades:   # "Cidade A · Cidade B" no detalhe da placa
        for b in bat:
            d = b["dados"].get("detalhe", "")
            if "·" in d and b["cena"] == "alerta":
                cidades = [x.strip() for x in d.split("·") if x.strip()]
    todo = " ".join([meta["titulo"], meta["fonte"], " ".join(meta["ticker"])] + [b["fala"] for b in bat]
                    + [str(v) for b in bat for v in b["dados"].values()])
    grau = next((g for g in [grau_de(b["dados"].get("gravidade")) for b in bat] if g), None) or grau_de(todo)
    sem_grau = grau is None        # sem grau oficial: cor laranja, mas nunca escreve "ALERTA LARANJA"
    grau = grau or "laranja"
    # Cemaden usa níveis geo-hidrológicos próprios, não cores do INMET.
    cemaden = meta["titulo"].upper().startswith("CEMADEN:") and meta["fonte"].lower().startswith("cemaden")
    if cemaden:
        grau = "preventivo"
    selo = ("RISCO PREVENTIVO" if cemaden else (bruto.get("selo_capa") or meta["selo"] or "ALERTA") if sem_grau or meta["tipo"] != "alerta"
            else f"ALERTA {grau.upper()}")
    nucleo = " ".join([meta["titulo"]] + [str(b["dados"].get(k, "")) for b in bat for k in ("titulo", "nome", "risco", "detalhe")]
                      + [bat[0]["fala"]]).lower()
    alaga = any(k in nucleo for k in ALAGA)
    ev = evento_de(todo, meta["ceu"])
    placa = next((b["dados"] for b in bat if b["dados"].get("quando")),
                 next((b["dados"] for b in bat if b["cena"] in ("cartaz", "alerta")), {}))
    ate = ate_quando(placa.get("quando"))
    nums = medidas(" · ".join([str(b["dados"].get("detalhe", "")) for b in bat]
                              + [f'{b["dados"].get("numero", "")}' for b in bat if b["cena"] == "numero"]), oficial)
    m = re.search(r"(\d+)\s+(?:cidades|municípios)", bat[0]["fala"] + " " + str(placa.get("onde", "")))
    total = int(m.group(1)) if m and not re.search(r"mais\s+" + m.group(1), bat[0]["fala"]) else len(cidades)
    est = estado.carregar(); nome, regiao = est.get("nome") or "", est.get("curto") or ""
    if not regiao or regiao.lower() in nome.lower(): regiao = nome      # "Rio" -> "Rio de Janeiro"
    if cidades and len(cidades) <= 3 and total <= 3:
        onde = juntar(cidades)
    elif total > 1:
        onde = f"{regiao} · {total} cidades"
    else:
        onde = str(placa.get("onde") or regiao)
        onde = onde if len(onde) <= 44 else regiao
    titulo = re.sub(r"^(cemaden:|simulação\s*[—-])\s*", "", meta["titulo"], flags=re.I).strip()
    titulo = re.sub(r"\s*[—-]\s*(?:nível\s+)?(amarelo|laranja|vermelho|oficial)$", "", titulo, flags=re.I)   # o grau já está no selo
    m = re.match(r"^([^:]{3,30}):\s*(.{4,})$", titulo)      # radar: "BARRA MANSA: ENCHENTE"
    if m and not cidades:
        onde, titulo = m.group(1).title() if m.group(1).isupper() else m.group(1), m.group(2)
    simul = bool(bruto.get("simulacao")) or "simula" in todo.lower()
    for b in bat:                    # cartão "O QUE FAZER" com a orientação que é falada
        if b["cena"] in ("cta", "frase"):
            o = orientacao_de(b["fala"])
            if o: b["dados"]["orientacao"] = o
    extra = ([f"VALE {ate}"] if ate else []) + [f'{n["rotulo"]} {n["valor"]} {n["unidade"]}' for n in nums]
    ticker = extra + [t for t in meta["ticker"] if t not in extra]
    rot = {
        "tema": "alerta", "tipo": meta["tipo"], "personagens": [meta["apresenta"], meta["outro"]],
        "cenario": a.cenario, "handle": estado.arroba().lstrip("@"), "uf": estado.carregar().get("uf", ""),
        "titulo": titulo, "etiquetas": meta["etiquetas"], "selo": meta["selo"], "ceu": meta["ceu"],
        "ticker": ticker, "fonte": meta["fonte"], "grau": grau, "eventos": ev, "alaga": alaga, "numeros": nums,
        "cidades": cidades[:40], "total_cidades": total, "simulacao": simul,
        "validade": str(bruto.get("validade") or ""),
        "titulo_capa": linhas_capa(meta["titulo"]),
        "selo_risco": selo,
        "selo_capa": selo,
        "capa_alerta": {"grau": grau, "selo": selo, "titulo": titulo, "onde": onde, "ate": ate, "simulacao": simul,
                        "raio": "chuva" in ev or "granizo" in ev, "numero": nums[0] if nums else None},
        "tempo_capa": 0.6,           # a capa ocupa os primeiros 0,8 s do vídeo
        "pausa_falas": .3, "pausa_cenas": .3,
        "cenas": [{"id": f"f{i}", "falas": [{"texto": b["fala"], "legenda": b["legenda"], "quem": falante[i],
                                             "cena": b["cena"], "tipo": b["tipo"], "dados": b["dados"]}]}
                  for i, b in enumerate(bat)],
    }
    if a.modelo == 2:
        rot.update(modelo=2, citadas=citadas(cidades, bat[0]["legenda"]), pausa_falas=.22, pausa_cenas=.22)
    Path(a.saida).parent.mkdir(parents=True, exist_ok=True)
    yaml.safe_dump(rot, open(a.saida, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    (Path(a.saida).parent / "LEGENDA.txt").write_text(meta["legenda"] + "\n", encoding="utf-8")
    print(f"[alerta-3d] {meta['tipo']} · {grau} · {rot['eventos']} · {len(bat)} falas · {len(cidades)} cidades")


if __name__ == "__main__":
    main()
