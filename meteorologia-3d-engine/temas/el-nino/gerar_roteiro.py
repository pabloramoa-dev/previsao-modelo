"""Roteiro do vídeo do El Niño para um estado (parte comum + fala do estado).

  python meteorologia-3d-engine/temas/el-nino/gerar_roteiro.py --uf sc --handle previsaosc --saida out/roteiro.yaml
"""
import argparse, sys
from pathlib import Path

import yaml

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[1] / "tools"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uf", required=True)
    ap.add_argument("--handle", required=True)
    ap.add_argument("--saida", required=True)
    ap.add_argument("--cenario", default="cidade-rio")
    a = ap.parse_args()
    uf = a.uf.lower()
    E = yaml.safe_load(open(AQUI / "estados.yaml", encoding="utf-8"))
    from importlib import util
    spec = util.spec_from_file_location("grupos", AQUI / "grupos.py"); gm = util.module_from_spec(spec); spec.loader.exec_module(gm)
    grupo = gm.grupo_de(uf)
    est = E["estados"][uf]
    fala_estado = est.get("fala") or E["padrao"][grupo].format(prep=est["prep"], estado=est["nome"])
    F = lambda quem, cena, texto, **kw: {"quem": quem, "cena": cena, "texto": texto, **kw}
    falas = [
        F("bia", "cidade_gancho", "Chuva forte no Sul, calor e seca no Norte e no Nordeste. Por trás disso tem um nome: El Niño. Vem entender em um minuto."),
        F("bira", "globo_pacifico", "O El Niño é o aquecimento fora do normal das águas do Oceano Pacífico, perto da linha do Equador."),
        F("bia", "globo_elnino", "Normalmente, os ventos empurram a água quente para o lado da Austrália. No El Niño, eles enfraquecem, e a água quente se espalha até perto do Peru."),
        F("bira", "globo_america", "Isso muda o caminho da chuva na América do Sul. Neste verão, o fenômeno está muito forte, com pico previsto entre dezembro e janeiro.",
          destaque=["MUITO FORTE", "PICO ENTRE DEZEMBRO E JANEIRO"]),
        F("bia", "brasil", "No Brasil, o Sul tende a ter mais chuva e temporais, o Norte e o Nordeste ficam mais secos, e o calor fica acima da média em boa parte do país."),
        F("bira", "estado", fala_estado),
        F("bia", "cidade_final", "Mas atenção: o El Niño aumenta as chances, não decide cada chuva. Acompanhe a previsão aqui no perfil e, em situação de risco, ligue para a Defesa Civil, no um nove nove.",
          legenda="Mas atenção: o El Niño aumenta as chances, não decide cada chuva. Acompanhe a previsão aqui no perfil e, em situação de risco, ligue para a Defesa Civil: 199.",
          destaque=["199", "DEFESA CIVIL"]),
    ]
    rot = {
        "tema": "el-nino", "personagens": ["bia", "bira"], "cenario": a.cenario, "handle": a.handle, "uf": uf.upper(),
        "estado": est["nome"], "grupo": grupo, "titulo": "El Niño e as chuvas", "titulo_capa": ["EL NIÑO", "E AS CHUVAS"],
        "selo_capa": f"EXPLICADO EM 3D · {uf.upper()}", "fontes": "NOAA · OMM · INMET · CEMADEN",
        "camera_capa": {"p": [-4.97, 1.55, 14.2], "a": [-4.97, 1.95, 8.85], "fov": 46}, "trilha": True, "capa_cena": "cidade_final",
        "pausa_falas": .3, "pausa_cenas": .3,
        "cenas": [{"id": f"f{i}", "falas": [f]} for i, f in enumerate(falas)],
    }
    Path(a.saida).parent.mkdir(parents=True, exist_ok=True)
    yaml.safe_dump(rot, open(a.saida, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    print(f"[el-nino] {uf.upper()} ({grupo}): {fala_estado}")


if __name__ == "__main__":
    main()
