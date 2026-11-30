"""Normaliza os cadastros editoriais baixados dos seis repositórios."""
import ast
import json
import sys
from pathlib import Path

import yaml


SOURCES = {
    "previsaomg": ("previsaomg", "config/locais.yaml"),
    "previsaopr": ("previsao-pr", "config/locais.yaml"),
    "previsaors": ("previsao-rs", "config/locais.yaml"),
    "otemposp": ("o-tempo-sp", "config/locais_sp.yaml"),
    "previsaobsb": ("previsao-bsb", "boletim.py"),
    "previsaoba": ("previsaobahia", "config/locais.yaml"),
    "previsaovr": ("previsaovr-instagram", "bot.py"),
}


def assignments(source):
    return {
        node.targets[0].id: node.value
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }


def normalize(profile, source):
    if profile == "previsaobsb":
        groups = ast.literal_eval(assignments(source)["REGIOES"])
        return [[name, lat, lon, name.split("/")] for group in groups.values()
                for name, lat, lon in group]
    if profile == "previsaovr":
        values = assignments(source)
        cities = next(ast.literal_eval(node) for node in values.values()
                      if isinstance(node, ast.List) and node.elts
                      and isinstance(node.elts[0], ast.Dict)
                      and any(isinstance(key, ast.Constant) and key.value == "lat"
                              for key in node.elts[0].keys))
        return [[row["nome"].removesuffix(" - RJ"), row["lat"], row["lon"],
                 [row["hashtag"]]] for row in [*cities, ast.literal_eval(values["ANGRA"])]]
    return [[row["name"], row["latitude"], row["longitude"], row.get("aliases", [])]
            for row in yaml.safe_load(source)["locations"]]


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    # Preserve cobertura integral e pontos já desambiguados.
    catalog = json.loads(Path(__file__).with_name("catalogos.json").read_text())
    for profile, (repo, path) in SOURCES.items():
        source = directory / repo / path
        if not source.exists():
            continue
        known = {row[0] for row in catalog[profile]}
        aliases = {alias for row in catalog[profile] for alias in row[3]}
        missing = [row[0] for row in normalize(profile, source.read_text())
                   if row[0] not in known and row[0] not in aliases]
        if missing:
            print(f"{profile}: revisar novas localidades e códigos IBGE: {missing}", file=sys.stderr)
    print(json.dumps(catalog, ensure_ascii=False, separators=(",", ":")))
