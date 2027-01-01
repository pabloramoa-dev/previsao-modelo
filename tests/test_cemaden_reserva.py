"""Reserva Cemaden: sem rede, sem publicação e sem inferir municípios."""
from datetime import datetime
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "rede"))
from radar import cemaden, cemaden_regional, config


@pytest.fixture
def copia(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    agora = datetime(2027, 1, 1, 14, 30, tzinfo=cemaden.FUSO)
    doc = {
        "data": "2027-01-01",
        "conferido_em": "2027-01-01T12:40:00-03:00",
        "fonte": cemaden.BASE + "01-01-2027-previsao-de-riscos-geo-hidrologicos-1",
        "status": "verificado",
        "publicacao": False,
        "regioes": [
            {"uf":"SC","regiao":"Criciúma","tipo":"geológico","nivel":"moderado"},
            {"uf":"SC","regiao":"Florianópolis","tipo":"geológico","nivel":"moderado"},
        ],
    }
    pasta = tmp_path / "data" / "cemaden_regional"
    pasta.mkdir(parents=True)
    caminho = pasta / "2027-01-01.json"
    caminho.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(config, "canais_ativos", lambda: {
        "previsao-sc": {"uf": "SC", "handle": "previsaosc"},
        "recorte-sc": {"uf": "SC", "recorte": "local", "handle": "local"},
    })
    return agora, doc, caminho


def test_reserva_cemaden_mantem_regioes_e_nao_publica(copia, tmp_path, monkeypatch):
    agora, doc, _ = copia
    fonte, dados = cemaden.dados_da_copia(agora)
    assert fonte == doc["fonte"]
    assert dados == {"previsao-sc": {("geológico", "moderado"): {"Criciúma", "Florianópolis"}}}
    monkeypatch.setattr(cemaden.roteiro, "gravar", lambda *args: None)
    edicoes = cemaden.gerar(fonte, dados, agora, tmp_path)
    assert len(edicoes) == 1
    assert edicoes[0]["publicar"] is False


@pytest.mark.parametrize("alteracao", [
    {"data": "2026-12-31"},
    {"publicacao": True},
    {"fonte": "https://example.com/boletim"},
    {"conferido_em": "2027-01-01T15:00:00-03:00"},
])
def test_reserva_cemaden_rejeita_copia_invalida(copia, alteracao):
    agora, doc, caminho = copia
    caminho.write_text(json.dumps({**doc, **alteracao}), encoding="utf-8")
    with pytest.raises(ValueError):
        cemaden.dados_da_copia(agora)


def test_reserva_cemaden_sem_copia_nao_inventa_risco(copia):
    agora, _, caminho = copia
    caminho.unlink()
    with pytest.raises(FileNotFoundError):
        cemaden.dados_da_copia(agora)
