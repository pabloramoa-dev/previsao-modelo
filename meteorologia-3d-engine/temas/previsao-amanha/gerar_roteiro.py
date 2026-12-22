"""Roteiro 3D da previsão de AMANHÃ (turno das 18h) a partir do snapshot real.

Usa o mesmo "boletim útil" do pipeline (texto, números, quadro, CTA) e anexa a
previsão hora a hora do local de referência: é ela que comanda o céu, as nuvens
e a chuva da cidade 3D.

  python meteorologia-3d-engine/temas/previsao-amanha/gerar_roteiro.py \
      --snapshot output/snapshot.json --saida output/edu3d/roteiro_previsao.yaml
"""
import argparse, json, os, sys
from datetime import date
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "src")); sys.path.insert(0, str(RAIZ))
os.environ.setdefault("PREVISAO_RJ_HORA_ALVO", "18")
try:
    from previsao_rj.editorial import boletim_util as bu
except ImportError:
    from previsao.editorial import boletim_util as bu

DIAS = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--saida", required=True)
    ap.add_argument("--formato", default="amanha_no_rio")
    ap.add_argument("--local", default="centro_rio", help="id do local que comanda o céu 3D")
    ap.add_argument("--personagem", default="bia")
    ap.add_argument("--cenario", default="rio-orla")
    ap.add_argument("--handle", default="previsaorj")
    ap.add_argument("--titulo", default="AMANHÃ NO RIO", help="1ª linha do título/capa")
    a = ap.parse_args()

    snap = json.load(open(a.snapshot, encoding="utf-8"))
    if not bu.aplica(a.formato):
        raise SystemExit(f"formato {a.formato!r} não usa o boletim útil: fica o vídeo normal")
    batidas = bu.gerar(snap, a.formato)
    amanha = snap["forecast"]["tomorrow"]
    locs = amanha["locations"]
    loc = next((l for l in locs if l["id"] == a.local), locs[0])
    horas = []
    for h in loc.get("hourly") or []:
        horas.append({"h": int(h["time"][11:13]), "temp": h.get("temperature_2m"), "sens": h.get("apparent_temperature"),
                      "prob": h.get("precipitation_probability") or 0, "mm": h.get("precipitation") or 0,
                      "nuvens": h.get("cloud_cover") or 0, "codigo": h.get("weather_code")})
    d = date.fromisoformat(amanha["date"])
    rot = {
        "tema": "previsao-amanha", "personagem": a.personagem, "cenario": a.cenario, "handle": a.handle,
        "titulo": f"Previsão para amanhã, {DIAS[d.weekday()]} {d:%d/%m}",
        "titulo_capa": [a.titulo, f"{DIAS[d.weekday()]} {d:%d/%m}"],
        "selo_capa": "PREVISÃO DAS 18H",
        "camera_capa": {"p": [-3.5, 1.35, 12.6], "a": [-5.0, 1.75, 8.8], "fov": 46},
        **({"camera_abertura": {"de": {"p": [-13, 22, 26], "a": [8, 5, -36], "fov": 46},
                                "ate": {"p": [-12, 18, 20], "a": [8, 5, -36], "fov": 46}}} if a.cenario == "floripa" else {}),
        "pausa_falas": .45, "pausa_cenas": .65,
        "previsao": {"data": amanha["date"], "dia": DIAS[d.weekday()], "local": loc.get("name"), "horas": horas,
                     "fonte": "Open-Meteo (ICON/ECMWF/GFS) · snapshot " + snap.get("generated_at", "")[:16]},
        "cenas": [{"id": f"b{i}", "falas": [{"texto": b["fala"], "legenda": b.get("legenda", b["fala"]),
                                              "tipo": b.get("tipo", "nenhum"), "dados": b.get("dados", {})}]}
                  for i, b in enumerate(batidas)],
    }
    Path(a.saida).parent.mkdir(parents=True, exist_ok=True)
    yaml.safe_dump(rot, open(a.saida, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    print(f"[roteiro] {len(batidas)} falas · {rot['titulo']} · {len(horas)} horas de {loc.get('name')}")


if __name__ == "__main__":
    main()
