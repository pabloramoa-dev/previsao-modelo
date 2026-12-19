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
    for k, v in GRAU.items():
        if k in t:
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("comunicado")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--consulta", help="consulta.json do plantão (lista completa de cidades)")
    ap.add_argument("--cenario", default="cidade-rio")
    ap.add_argument("--ignorar-validade", action="store_true", help="só para teste; nunca publicar")
    a = ap.parse_args()

    import comunicado_dupla as CD
    from src.previsao import estado
    bruto = yaml.safe_load(open(a.comunicado, encoding="utf-8"))
    meta, bat, falante = CD.carregar_roteiro(a.comunicado, ignorar_validade=a.ignorar_validade)
    cidades = []
    if a.consulta and Path(a.consulta).exists():
        c = json.load(open(a.consulta, encoding="utf-8"))
        for av in c.get("avisos_oficiais") or []:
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
    grau = next((g for g in [grau_de(b["dados"].get("gravidade")) for b in bat] if g), None) or grau_de(todo) or "laranja"
    rot = {
        "tema": "alerta", "tipo": meta["tipo"], "personagens": [meta["apresenta"], meta["outro"]],
        "cenario": a.cenario, "handle": estado.arroba().lstrip("@"), "uf": estado.carregar().get("uf", ""),
        "titulo": meta["titulo"], "etiquetas": meta["etiquetas"], "selo": meta["selo"], "ceu": meta["ceu"],
        "ticker": meta["ticker"], "fonte": meta["fonte"], "grau": grau, "eventos": evento_de(todo, meta["ceu"]),
        "cidades": cidades[:40], "simulacao": bool(bruto.get("simulacao")) or "simula" in todo.lower(),
        "validade": str(bruto.get("validade") or ""),
        "titulo_capa": linhas_capa(meta["titulo"]),
        "selo_capa": f"ALERTA {grau.upper()}" if meta["tipo"] == "alerta" else meta["selo"],
        "camera_capa": {"p": [-4.97, 1.55, 14.2], "a": [-4.97, 1.95, 8.85], "fov": 46},
        "pausa_falas": .3, "pausa_cenas": .3,
        "cenas": [{"id": f"f{i}", "falas": [{"texto": b["fala"], "legenda": b["legenda"], "quem": falante[i],
                                             "cena": b["cena"], "tipo": b["tipo"], "dados": b["dados"]}]}
                  for i, b in enumerate(bat)],
    }
    Path(a.saida).parent.mkdir(parents=True, exist_ok=True)
    yaml.safe_dump(rot, open(a.saida, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    (Path(a.saida).parent / "LEGENDA.txt").write_text(meta["legenda"] + "\n", encoding="utf-8")
    print(f"[alerta-3d] {meta['tipo']} · {grau} · {rot['eventos']} · {len(bat)} falas · {len(cidades)} cidades")


if __name__ == "__main__":
    main()
