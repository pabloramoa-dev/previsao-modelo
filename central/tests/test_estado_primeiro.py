"""Casos reais dos comentários do @previsaorj (25 a 29/12/2026) que saíam errados."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from central.clima import ceu_do_dia
from central.config import AQUI, carregar_contas
from central.geo import Catalogo
from central.nlu import interpretar, pergunta_sem_cidade
from central.tests.test_central import ambiente  # noqa: F401 - fixture

CONTAS = carregar_contas()


@pytest.fixture(scope="module")
def cat():
    c = Catalogo()
    for h, conta in CONTAS.items():
        if conta.bairros:
            c.carregar_bairros(h, AQUI / "dados" / conta.bairros)
            if conta.bairros_estado:
                c.somar_bairros_do_estado(h, AQUI / "dados" / conta.bairros_estado)
    return c


def resolver(cat, texto, perfil="previsaorj"):
    conta = CONTAS[perfil]
    return cat.resolver(texto, perfil, conta.uf, conta.regiao_ibge)


@pytest.mark.parametrize("texto,esperado", [
    ("São Gonçalo Rio de Janeiro", "São Gonçalo (RJ)"),
    ("Maricá, Rio de Janeiro", "Maricá (RJ)"),
    ("@previsaorj , Maricá é uma cidade do Rio de Janeiro.", "Maricá (RJ)"),
    ("Duque de caxias, Rio de janeiro", "Duque de Caxias (RJ)"),
    ("Mesquita R.J", "Mesquita (RJ)"),
    ("Caxias", "Duque de Caxias (RJ)"),
    ("São Pedro", "São Pedro da Aldeia (RJ)"),
    ("Búzios", "Armação dos Búzios (RJ)"),
    ("N.iguacu", "Nova Iguaçu (RJ)"),
    ("Rio de Janeiro", "Rio de Janeiro (RJ)"),
    ("Penedo, Itatiaia", "Itatiaia (RJ)"),
    ("Maricá tava o fervo hoje kkkk socorro", "Maricá (RJ)"),
    ("Piedade", "Piedade, Rio de Janeiro (RJ)"),
    ("Anchieta", "Anchieta, Rio de Janeiro (RJ)"),
    ("Grande tijuca( Grajaú)", "Tijuca, Rio de Janeiro (RJ)"),
    ("Realengo", "Realengo, Rio de Janeiro (RJ)"),
    ("Santo Aleixo", "Santo Aleixo, Magé (RJ)"),
    ("São Gonçalo jardim Catarina", "Jardim Catarina, São Gonçalo (RJ)"),
    ("Niterói bairro:Santa Rosa.", "Santa Rosa, Niterói (RJ)"),
    ("Santa Cruz da Serra, Duque de Caxias", "Santa Cruz da Serra, Duque de Caxias (RJ)"),
    ("Barra de São João", "Barra de São João, Casimiro de Abreu (RJ)"),
    ("Conceição do Jacareí?", "Conceição de Jacareí, Mangaratiba (RJ)"),
    ("E a zona oeste?", "Zona Oeste (referência: Campo Grande), Rio de Janeiro (RJ)"),
    # fora do estado só quando a pessoa quer mesmo
    ("Valença BA", "Valença (BA)"),
    ("Ouro Preto MG amanhã e pra frente", "Ouro Preto (MG)"),
    ("Nova Fátima ,bahia", "Nova Fátima (BA)"),
    ("Belo Horizonte", "Belo Horizonte (MG)"),
    ("Juiz de Fora", "Juiz de Fora (MG)"),
])
def test_estado_do_perfil_vem_primeiro(cat, texto, esperado):
    r = resolver(cat, texto)
    assert r.situacao == "ok" and r.local.rotulo == esperado, r


@pytest.mark.parametrize("texto", [
    "Eu odeio o verão!", "Socorro Deus 😮", "Socorro!!🔥", "Não tem um dia de vitória! Só derrota pqp", "Caraio",
    "Tomara que não venha nada disso e o clima se mantenha “agradável” igual hoje",
    "Vamos que vamos assar .. frango", "Chegou a pior estação",
    "É para matar a população mesmo.", "monte de gente sem água e sem luz no Natal",
    "Coloquem potes de água na sombra para os animais que estão nas ruas",
    "São Pedro deu uma brisa gostosa de manha e agora tbm, desde ontem de noite",
])
def test_desabafo_nao_vira_cidade(cat, texto):
    assert resolver(cat, texto).situacao == "nenhum", resolver(cat, texto)


@pytest.mark.parametrize("texto,esperado", [
    ("Niterói", "Niterói (RJ)"), ("São Gonçalo RJ", "São Gonçalo (RJ)"), ("Cantagalo", "Cantagalo (RJ)"),
    ("Niterói VR", "Niterói, Volta Redonda (RJ)"), ("Niterói, Volta Redonda", "Niterói, Volta Redonda (RJ)"),
    ("Rio das Flores", "Rio das Flores (RJ)"), ("Santa Rosa", "Santa Rosa, Barra Mansa (RJ)"),
    ("São Pedro", "São Pedro, Barra Mansa (RJ)"), ("Taquara/RJ", "Taquara, Rio de Janeiro (RJ)"),
    ("Campo Grande RJ", "Campo Grande, Rio de Janeiro (RJ)"), ("Valença", "Valença (RJ)"),
    ("Aterrado", "Aterrado, Volta Redonda (RJ)"), ("Bom Jesus", "Bom Jesus, Volta Redonda (RJ)"),
])
def test_sul_fluminense(cat, texto, esperado):
    r = resolver(cat, texto, "previsaosulflu")
    assert r.situacao == "ok" and r.local.rotulo == esperado, r


def test_barra_no_sul_fluminense_pergunta_entre_as_duas(cat):
    r = resolver(cat, "Barra", "previsaosulflu")
    assert r.situacao == "ambiguo" and "Barra Mansa" in r.pergunta and "Barra do Piraí" in r.pergunta
    assert resolver(cat, "Barra Mansa", "previsaosulflu").local.municipio.nome == "Barra Mansa"
    assert resolver(cat, "Barra da Tijuca", "previsaosulflu").local.bairro == "Barra da Tijuca"


def test_duas_cidades_do_estado(cat):
    r = resolver(cat, "Itaborai e saquarema")
    assert r.situacao == "varios"
    assert [x.municipio.nome for x in r.locais] == ["Itaboraí", "Saquarema"]


@pytest.mark.parametrize("perfil", [h for h in CONTAS if CONTAS[h].uf != "DF"])
def test_toda_cidade_do_estado_resolve_nela(cat, perfil):
    """Em nenhum perfil um homônimo de outro estado passa na frente."""
    uf = CONTAS[perfil].uf
    for m in cat.por_ibge.values():
        if m.uf != uf:
            continue
        for modelo in ("{}", "{} " + uf, "previsão para {}", "{} amanhã"):
            r = resolver(cat, modelo.format(m.nome), perfil)
            if r.situacao == "ok":
                assert r.local.municipio.uf == uf, (perfil, modelo, m.nome, r.local.rotulo)
            else:
                assert r.situacao == "ambiguo", (perfil, modelo, m.nome, r)


def test_quem_so_reclama_nao_recebe_pergunta():
    for t in ("Mais quente que hoje??", "Que chuva ???? Aqui não caiu nem uma gota",
              "Vendo pista primeiro lote Alok amanhã.", "Pelo amor de Deus"):
        assert not pergunta_sem_cidade(t), t
    for t in ("Quando chega a chuva?!!", "E amanhã?", "Qual a previsão do tempo?", "vai chover?"):
        assert pergunta_sem_cidade(t), t


def test_desabafo_nao_e_elogio():
    hoje = date(2026, 12, 29)
    for t in ("Acabaaaaa pelo amor de Deus kkkkk", "que amostra do inferno"):
        assert interpretar(t, hoje).intencao not in {"elogio", "agradecimento"}, t
    assert interpretar("Amo esse perfil, parabéns!", hoje).intencao == "elogio"


def test_datas_escritas():
    hoje = date(2026, 12, 29)
    for t, d, rot in (("Bangu 31/12", date(2026, 12, 31), "depois de amanhã"),
                      ("Niterói no réveillon", date(2026, 12, 31), "depois de amanhã"),
                      ("Maricá dia 2", date(2027, 1, 2), "dia 2"),
                      ("Pavuna amanhã dia 30/12", date(2026, 12, 30), "amanhã")):
        p = interpretar(t, hoje)
        assert p.dias == [d] and p.rotulo_periodo == rot and p.explicito, (t, p)


def test_ceu_coerente_com_o_dia():
    horas = [dict(t=f"2026-12-29T{h:02d}:00", cod=45 if h < 7 else 1) for h in range(24)]
    assert ceu_do_dia(dict(cod=45, prob=5, mm=0), horas) == 1
    assert ceu_do_dia(dict(cod=95, prob=80, mm=9), horas) == 95


def test_texto_publico(ambiente, monkeypatch):  # noqa: F811
    _, ctx, _, _ = ambiente
    at = ctx["at"]
    t = at.montar("previsaosulflu", "Resende", None, "comentario", "x")["publico"]
    assert "Hoje (" in t and "Amanhã (" in t or "Quarta (" in t or "Sábado (" in t or "Domingo (" in t
    assert t.count("Defesa Civil 199") == 1 and "http" not in t
    monkeypatch.setattr(type(at), "agora", staticmethod(
        lambda fuso="America/Sao_Paulo": datetime.now(ZoneInfo(fuso)).replace(hour=20)))
    t = at.montar("previsaosulflu", "Resende", None, "comentario", "x")["publico"]
    assert "Amanhã (" in t and "Hoje (" not in t
    assert "Hoje (" in at.montar("previsaosulflu", "Resende hoje", None, "comentario", "x")["publico"]
    # conversa: só continua com pergunta de verdade
    ctx["banco"].salvar_contexto("previsaosulflu", "9", "3304201", None)
    assert at.montar("previsaosulflu", "aí eu vou fritar", "9", "comentario", "x")["tipo"] == "ignorar"
    assert "Resende" in at.montar("previsaosulflu", "e amanhã?", "9", "comentario", "x")["publico"]
    v = at.montar("previsaosulflu", "Resende e Paraty", None, "comentario", "x")["publico"]
    assert "📍 Resende (RJ)" in v and "📍 Paraty (RJ)" in v
