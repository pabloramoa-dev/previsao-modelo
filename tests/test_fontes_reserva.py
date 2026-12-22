"""Quedas simuladas: nada aqui acessa a internet."""
import base64
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/rede"))
import fontes_reserva as fr  # noqa: E402

INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
OM = "https://api.open-meteo.com/v1/forecast"


def resp(corpo, status=200):
    r = requests.Response()
    r.status_code, r._content, r.url = status, corpo, "https://x/"
    return r


def serie(chuva=0.0, simbolo="cloudy", horas=40):
    t0 = dt.datetime(2026, 12, 22, 16, tzinfo=dt.timezone.utc)
    return [{"time": (t0 + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "data": {"instant": {"details": {"wind_speed": 5.0, "air_temperature": 25.0}},
                      "next_1_hours": {"summary": {"symbol_code": simbolo},
                                       "details": {"precipitation_amount": chuva}}}} for i in range(horas)]


@pytest.fixture
def rede(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    estado = {"idade": 1.0, "chuva": 0.0, "cai": {"INMET", "Open-Meteo"}, "modelos_caidos": None, "tem_copia": True}

    def get(url, params=None, **kw):
        if url == fr.COPIA:
            if not estado["tem_copia"]:
                raise requests.ConnectionError("fora")
            em = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=estado["idade"])).isoformat()
            itens = {INMET: {"em": em, "tipo": "application/json",
                             "b64": base64.b64encode(b'{"hoje":[],"futuro":[]}').decode()}}
            return resp(gzip.compress(json.dumps({"itens": itens}).encode()))
        if url == fr.MET:
            return resp(json.dumps({"properties": {"timeseries": serie(estado["chuva"])}}).encode())
        fonte = fr.fonte_de(url)
        if fonte in estado["cai"] and (fonte != "Open-Meteo" or estado["modelos_caidos"] is None
                                       or params["models"] in estado["modelos_caidos"]):
            raise requests.ConnectTimeout("fora do ar")
        return resp(b'{"vivo": true}')
    import urllib.request as ur
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(ur, "urlopen", ur.urlopen)
    estado["reserva"] = fr.instalar(fr.Reserva(espera=(0, 0)))
    return estado


def modelo(nome, campos="precipitation,wind_gusts_10m,weather_code"):
    return requests.get(OM, params={"latitude": "-12.9,-13.0", "longitude": "-38.5,-38.6", "hourly": campos,
                                    "models": nome, "wind_speed_unit": "kmh"}, timeout=10)


def registro():
    return json.loads(fr.REGISTRO.read_text())


def test_inmet_caido_usa_copia_recente(rede):
    r = requests.get(INMET, timeout=5)
    r.raise_for_status()
    assert r.json() == {"hoje": [], "futuro": []} and r.url == INMET
    assert "INMET" in registro()["copia"] and not registro()["sem_resposta"]


@pytest.mark.parametrize("mudanca", [{"idade": 3.1}, {"tem_copia": False}])
def test_copia_velha_ou_ausente_nao_vale(rede, mudanca):
    rede.update(mudanca)
    with pytest.raises(fr.ErroSemReserva):
        requests.get(INMET, timeout=5)
    assert "INMET" in registro()["sem_resposta"]


def test_urlopen_tambem_tem_reserva(rede, monkeypatch):
    import urllib.request as ur
    with ur.urlopen(ur.Request(INMET), timeout=0.001) as r:
        assert json.load(r) == {"hoje": [], "futuro": []} and r.status == 200


def test_fonte_no_ar_nao_usa_reserva(rede):
    rede["cai"] = set()
    assert requests.get(INMET, timeout=5).json() == {"vivo": True}
    assert not fr.REGISTRO.exists()


def test_outros_enderecos_passam_direto(rede):
    assert requests.get("https://graph.facebook.com/x").json() == {"vivo": True}


def test_met_cobre_um_modelo(rede):
    rede.update(chuva=25.0, modelos_caidos={"gfs_seamless"})
    j = modelo("gfs_seamless").json()
    assert len(j) == 2 and j[0]["hourly_units"]["precipitation"] == "mm"
    h = j[0]["hourly"]
    # 16h UTC = 13h de Brasília; a chuva das 13h às 14h é a das 14h no Open-Meteo
    assert h["time"][0] == "2026-12-22T14:00" and h["precipitation"][0] == 25.0
    assert h["wind_gusts_10m"][0] == 18.0
    assert modelo("icon_seamless").json() == {"vivo": True}
    assert "MET Norway" in fr.rotulo_modelos()


def test_met_nao_vale_pelos_dois_modelos(rede):
    rede["chuva"] = 25.0
    modelo("icon_seamless")
    with pytest.raises(fr.ErroSemReserva):
        modelo("gfs_seamless")
    assert "Open-Meteo" in registro()["sem_resposta"]


def test_met_descarta_risco_com_os_dois_fora(rede):
    modelo("icon_seamless")
    assert len(modelo("gfs_seamless").json()) == 2
    assert not registro()["sem_resposta"]


def test_met_nao_define_minima_do_dia(rede):
    rede["chuva"] = 25.0
    with pytest.raises(fr.ErroSemReserva):
        modelo("icon_seamless", "precipitation,wind_gusts_10m,weather_code,temperature_2m")


def test_rotulo_normal(rede):
    assert fr.rotulo_modelos() == "ICON + GFS"


@pytest.mark.parametrize("evento,faltas,esperado", [
    ("repository_dispatch", 2, 3), ("repository_dispatch", 99, 5), ("schedule", 99, 1)])
def test_insiste_ate_15h_so_no_disparo_externo(monkeypatch, tmp_path, evento, faltas, esperado):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", evento)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    relogio = [dt.datetime(2026, 12, 22, 14, 15, tzinfo=fr.TZ)]
    chamadas = []

    def uma(etapas):
        chamadas.append(1)
        return 0, {"sem_resposta": {"INMET": "x"} if len(chamadas) <= faltas else {}}
    monkeypatch.setattr(fr, "_uma_vez", uma)
    fr.executar([["m"]], "15:00", agora=lambda: relogio[0],
                dormir=lambda s: relogio.__setitem__(0, relogio[0] + dt.timedelta(seconds=s)))
    assert len(chamadas) == esperado


def test_alerta_pronto_nao_espera(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "repository_dispatch")
    out = tmp_path / "o"
    out.write_text("publicar=false\npublicar=true\n")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(fr, "_uma_vez", lambda e: (0, {"sem_resposta": {"INMET": "x"}}))
    assert fr.executar([["m"]], "23:59", dormir=lambda s: pytest.fail("não devia esperar")) == 0


def test_juntar_nao_mistura_listas(tmp_path):
    import guardar_avisos as g
    agora = dt.datetime.now(dt.timezone.utc)

    def it(h):
        return {"em": (agora - dt.timedelta(hours=h)).isoformat(), "tipo": "", "b64": ""}
    g.gravar(tmp_path / "a", {g.INMET: it(1), g.CAP + "1": it(1), g.IDAP: it(4)})
    g.gravar(tmp_path / "b", {g.INMET: it(0.1), g.CAP + "2": it(0.1)})
    itens = g.juntar(tmp_path / "c", tmp_path / "a", tmp_path / "b", tmp_path / "nao_existe")
    assert set(itens) == {g.INMET, g.CAP + "2"}   # a lista nova inteira; IDAP de 4 h descartado


def test_detalhe_com_erro_usa_a_lista_oficial(rede):
    import xml.etree.ElementTree as ET
    aviso = {"id": 56801, "codigo": "urn:oid:2.49.0.0.76.0.2026.1.1", "descricao": "Chuvas Intensas",
             "severidade": "Grande Perigo", "data_inicio": "2026-12-22T00:00:00.000Z", "hora_inicio": "09:00",
             "data_fim": "2026-12-23T00:00:00.000Z", "hora_fim": "23:59", "encerrado": False,
             "created_at": "2026-12-22T00:00:00.000Z", "municipios": "Ita & Cia - SC (4200051),Bom Jardim - SC (4200101)",
             "riscos": "['Chuva <100 mm/dia>.', 'Risco.']", "instrucoes": "['Ligue 199.']"}
    rede["reserva"].lista_inmet = json.dumps({"hoje": [aviso], "futuro": []}).encode()
    raiz = ET.fromstring(requests.get(fr.LISTA_INMET.replace("ativos", "rss/56801"), timeout=5).content)
    c = {x.tag.split("}")[1]: x.text for x in raiz.iter()}
    assert c["severity"] == "Extreme" and c["onset"] == "2026-12-22T09:00:00-03:00"
    assert c["description"] == "Chuva <100 mm/dia>. Risco."
    assert c["value"] == "Ita & Cia - SC (4200051), Bom Jardim - SC (4200101)"
    assert registro()["montados"] == ["56801"]
    aviso["severidade"] = "Outro"
    with pytest.raises(KeyError):
        fr.montar_cap(aviso)


@pytest.mark.parametrize("sent,esperado", [
    ("2026-12-22T13:28:26-03:00", "2026-12-22T10:28:26-03:00"),   # UTC com rótulo errado
    ("2026-12-22T10:00:00-03:00", "2026-12-22T10:00:00-03:00"),   # passado: não mexe
    ("2026-12-22T19:00:00-03:00", "2026-12-22T19:00:00-03:00"),   # futuro de verdade: não mexe
    ("2026-12-22T14:28:26+00:00", "2026-12-22T14:28:26+00:00")])
def test_hora_de_emissao_do_inmet(sent, esperado):
    agora = dt.datetime(2026, 12, 22, 11, 28, tzinfo=fr.TZ)
    assert fr.corrigir_emissao(f"<a><sent>{sent}</sent></a>".encode(), agora) == f"<a><sent>{esperado}</sent></a>".encode()
