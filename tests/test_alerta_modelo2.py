"""Alerta 3D modelo 2 (padrão da rede; `modelo: "1"` volta ao anterior)."""
import importlib.util
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]


def carregar(nome):
    s = importlib.util.spec_from_file_location(nome, RAIZ / f"meteorologia-3d-engine/tools/{nome}.py")
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    return m


def test_acao_usa_o_modelo_2():
    a = yaml.safe_load((RAIZ / ".github/actions/alerta-3d/action.yml").read_text(encoding="utf-8"))
    assert a["inputs"]["modelo"]["default"] == "2"


def test_citadas_na_ordem_da_fala_sem_nome_dentro_de_outro():
    m = carregar("de_comunicado")
    fala = "Alerta laranja, do INMET, para São José dos Campos, Santos e São Paulo."
    assert m.citadas(["São Paulo", "Santos", "São José", "São José dos Campos", "Bauru"], fala) == ["São José dos Campos", "Santos", "São Paulo"]


def test_palavras_ancoradas_nas_pausas():
    np = pytest.importorskip("numpy"); pytest.importorskip("scipy")
    m = carregar("narrar")
    sr, rng = m.SR, np.random.default_rng(1)
    voz = lambda d: rng.uniform(-.5, .5, int(d * sr)).astype("float32")
    s = np.concatenate([voz(1.0), np.zeros(int(.4 * sr), "float32"), voz(1.0)])
    pal = m.ancorar(m.palavras_da_fala("casa azul, casa azul.", 2.0, 4.4), s, 2.0)
    assert pal[2]["t0"] == pytest.approx(3.4, abs=.05)
    assert all(a["t1"] <= b["t0"] + 1e-6 for a, b in zip(pal, pal[1:]))
