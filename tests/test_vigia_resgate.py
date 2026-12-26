import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

ARQ = Path(__file__).resolve().parents[1] / "scripts/rede/vigia_resgate.py"
spec = importlib.util.spec_from_file_location("vigia_resgate", ARQ)
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)


def em(h, m=0):
    return datetime(2026, 12, 24, h, m, tzinfo=V.R.FUSO)


@pytest.mark.parametrize("agora, turno", [
    (em(6, 5), None), (em(6, 35), "manha"), (em(11, 5), "manha"), (em(12, 5), None),
    (em(18, 5), None), (em(18, 35), "noite"), (em(22, 35), "noite"), (em(23, 5), None)])
def test_so_vigia_depois_do_horario_e_dentro_da_validade(agora, turno):
    assert V.turno_vigiado(agora) == turno


def preparar(monkeypatch, feito=None, rodando=(), chamadas=0):
    acionados = []
    monkeypatch.setattr(V.R, "publicado_no_canal", lambda *a: feito)
    monkeypatch.setattr(V.R, "em_andamento", lambda repo, w: {"id": 1} if w in rodando else None)
    monkeypatch.setattr(V, "chamadas_no_turno", lambda *a: chamadas)
    monkeypatch.setattr(V, "acionar", acionados.append)
    monkeypatch.setenv("ADAPTADOR", "fila")
    return acionados


@pytest.mark.parametrize("kw, aciona, atencao", [
    ({"feito": {"media_id": "1"}}, False, False),
    ({"rodando": ("reel_manha.yml",)}, False, False),
    ({"rodando": ("resgate_publicacao.yml",)}, False, False),
    ({"chamadas": 3}, False, True),
    ({}, True, False)])
def test_aciona_so_o_pendente(monkeypatch, kw, aciona, atencao):
    acionados = preparar(monkeypatch, **kw)
    _, alerta = V.conferir("previsao-rs", {}, "manha", em(7), False)
    assert bool(acionados) is aciona and alerta is atencao


def test_simulacao_nao_aciona(monkeypatch):
    acionados = preparar(monkeypatch)
    V.conferir("previsao-rs", {}, "manha", em(7), True)
    assert not acionados


def test_canal_em_pausa_nao_e_cobrado_nem_acionado(monkeypatch):
    acionados = preparar(monkeypatch)
    cfg = {"a_partir_de": "2026-12-25T18:00:00-03:00"}
    texto, alerta = V.conferir("previsao-pa", cfg, "manha", em(7), False)
    assert "em pausa" in texto and not alerta and not acionados
    V.conferir("previsao-pa", {"a_partir_de": "2026-12-23T18:00:00-03:00"}, "manha", em(7), False)
    assert acionados


def test_amazonas_so_e_cobrado_na_hora_de_manaus(monkeypatch):
    acionados = preparar(monkeypatch)
    cfg = dict(V.CANAIS["previsao-am"], a_partir_de="2026-12-23T00:00:00-03:00")
    texto, alerta = V.conferir("previsao-am", cfg, "manha", em(6, 40), False)
    assert "ainda não" in texto and not alerta and not acionados
    V.conferir("previsao-am", cfg, "manha", em(7, 30), False)
    assert acionados
