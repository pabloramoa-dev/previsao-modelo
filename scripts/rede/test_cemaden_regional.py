from datetime import datetime
import json
import pytest
from radar import cemaden_regional as c
from radar.cemaden import FUSO

def test_regional_preserva_uf_e_hifen():
    registros, pendentes = c.extrair_regioes([
        "Considera-se MODERADA a possibilidade de ocorrência ou permanência de eventos de inundação nas Regiões Geográficas Intermediárias de Região A (SP); Região B-Região C e Região D (RJ); e Região E (MG); devido às chuvas.",
        "Considera-se MUITO ALTA a possibilidade de ocorrência de eventos de movimentos de massa na Região Geográfica Intermediária de Região F (RS), devido à chuva.",
    ])
    assert not pendentes
    assert {r["uf"] for r in registros} == {"SP","RJ","MG","RS"}
    assert any(r["regiao"] == "Região B-Região C" for r in registros)
    assert any(r["nivel"] == "muito alto" and r["tipo"] == "geológico" for r in registros)
    assert len(registros) == 5

def test_copia_valida_apenas_mesmo_dia(tmp_path):
    hoje = datetime(2026, 12, 21, 13, 10, tzinfo=FUSO)
    obj = {"data":"2026-12-21", "conferido_em":"2026-12-21T12:50:00-03:00",
           "fonte":"https://www.gov.br/cemaden/pt-br/assuntos/riscos-geo-hidrologicos/21-12-2026-previsao-de-riscos-geo-hidrologicos-1/",
           "status":"verificado", "publicacao":False,
           "regioes":[{"uf":"RJ","regiao":"Região X","tipo":"hidrológico","nivel":"moderado"}]}
    (tmp_path/"2026-12-21.json").write_text(json.dumps(obj),encoding="utf-8")
    assert c.ler_copia(hoje,tmp_path) == obj
    assert c.agrupar(obj["regioes"])["RJ"][0]["regiao"] == "Região X"
    for invalido in ({**obj,"data":"2026-12-20"},{**obj,"publicacao":True},
                     {**obj,"fonte":"https://example.com/"},
                     {**obj,"conferido_em":"2026-12-21T14:00:00-03:00"}):
        with pytest.raises(ValueError):
            c.validar(invalido,hoje)
