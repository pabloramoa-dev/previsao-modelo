"""Roteiro dos canais que NÃO usam o "Comunicado em dupla" (RJ, Sul Fluminense,
SP, PR e BSB) -> mesmo YAML do comunicado, que o tema 'alerta' já lê.

Entrada (JSON): {"beats": [{tipo, fala, legenda?, quem?, dados{}}], "legenda",
"titulo"?, "fonte"?, "validade"?, "selo"?, "oficial": bool}
As falas não mudam: só ganham a cena correspondente.

  python meteorologia-3d-engine/tools/de_beats.py roteiro_3d.json --saida roteiro_3d.yaml
"""
import argparse, json, re
from pathlib import Path

import yaml


def converter(r):
    bs = [b for b in r["beats"] if (b.get("fala") or "").strip()]
    if len(bs) < 2:
        raise SystemExit("roteiro sem falas suficientes")
    falas, oficial = [], bool(r.get("oficial"))
    placa = next((b["dados"] for b in bs if (b.get("dados") or {}).get("titulo")), {})
    titulo = str(r.get("titulo") or placa.get("titulo") or "ALERTA").upper()
    quem = bs[0].get("quem") if bs[0].get("quem") in ("bia", "bira") else "bia"
    for i, b in enumerate(bs):
        d = b.get("dados") or {}
        q = b.get("quem") if b.get("quem") in ("bia", "bira") else ("bia", "bira")[i % 2]
        f = {"quem": q, "fala": b["fala"].strip(), "legenda": (b.get("legenda") or b["fala"]).strip()}
        ult = i == len(bs) - 1
        orienta = str(d.get("titulo", "")).upper().startswith("ORIENTA")
        if ult:
            ch = str(d.get("chamada") or "COMPARTILHE")
            f.update(cena="cta", chamada="MANDE PRA QUEM MORA AÍ" if len(ch) > 26 else ch, sub="Defesa Civil 199 • Bombeiros 193")
        elif i and oficial and d.get("titulo") and not orienta and not d.get("fonte_painel"):
            # convite no meio do vídeo (ex.: "ENVIE SUA FOTO OU VÍDEO")
            f.update(cena="frase", cartao="PARTICIPE", orientacao=str(d["titulo"]).capitalize() + (f": {d['detalhe'].lower()}" if d.get("detalhe") else ""))
        elif i == 0 or (d.get("titulo") and not orienta):
            grau = str(d.get("grau_alerta") or "").lower()
            f.update(cena="cartaz", nome=str(d.get("titulo") or titulo), risco=str(d.get("titulo") or titulo), onde=str(d.get("detalhe") or ""),
                     quando=str(d.get("validade_painel") or d.get("janela") or ""))
            if oficial and grau in ("amarelo", "laranja", "vermelho"): f["gravidade"] = grau
            if re.search(r"\d\s*(mm|km/h)", f["onde"], re.I):     # número da previsão não é lugar
                tipo = "VENTOS" if "km" in f["onde"].lower() else "CHUVA"
                f["detalhe"] = f"{tipo}: a partir de {f['onde'].lower()}"
                f["onde"] = str(placa.get("detalhe") or "")
                f["nome"] = f["risco"] = titulo
            ex = d.get("extras_painel") or []
            if ex: f["detalhe"] = " · ".join(f"{k}: {v}" for k, v in ex)
        else:
            f["cena"] = "frase"
        falas.append({k: v for k, v in f.items() if v})
    fonte = str(r.get("fonte") or placa.get("fonte_painel") or "")
    selo = r.get("selo") or ("AVISO OFICIAL" if oficial else "RISCO PREVISTO")
    out = {"tipo": "alerta", "apresenta": quem, "titulo": re.sub(r"\s+", " ", titulo)[:60],
           "etiquetas": [fonte[:34] or "AVISO OFICIAL" if oficial else "PREVISÃO DOS MODELOS"], "selo": selo, "selo_capa": selo, "ceu": "tempestade", "trilha": False,
           "fonte": fonte, "ticker": ["DEFESA CIVIL 199", "BOMBEIROS 193"], "falas": falas, "legenda": r["legenda"], "simulacao": bool(r.get("simulacao"))}
    if r.get("validade"): out["validade"] = str(r["validade"])
    # o comunicado exige que a abertura seja de quem apresenta
    falas[0]["quem"] = quem
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("entrada"); ap.add_argument("--saida", required=True); a = ap.parse_args()
    y = converter(json.loads(Path(a.entrada).read_text(encoding="utf-8")))
    Path(a.saida).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print("[alerta-3d] roteiro convertido:", y["titulo"], "|", len(y["falas"]), "falas")
