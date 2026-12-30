"""Testes da central com Meta e fontes simuladas (sem rede)."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
import requests

from central.app import create_app
from central.config import Ajustes, Conta
from central.meta import ErroMeta

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------- fontes falsas
class Resp:
    def __init__(self, status, corpo=None, conteudo=b""):
        self.status_code, self._corpo, self.content = status, corpo, conteudo

    def json(self):
        return self._corpo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def open_meteo(params):
    hoje = datetime.now(TZ).date()
    tempos, dias = [], []
    for d in range(7):
        dia = hoje + timedelta(days=d)
        dias.append(dia.isoformat())
        for h in range(24):
            tempos.append(f"{dia.isoformat()}T{h:02d}:00")
    n = len(tempos)
    prob = [80 if 15 <= int(t[11:13]) <= 18 else 10 for t in tempos]
    mm = [3.0 if p == 80 else 0.0 for p in prob]
    return dict(hourly=dict(time=tempos, temperature_2m=[22 + (i % 24) / 3 for i in range(n)],
                            precipitation_probability=prob, precipitation=mm,
                            wind_speed_10m=[12] * n, wind_gusts_10m=[35] * n, weather_code=[3] * n),
                daily=dict(time=dias, temperature_2m_max=[29.6] * 7, temperature_2m_min=[18.2] * 7,
                           precipitation_sum=[12.0] * 7, precipitation_probability_max=[80] * 7,
                           wind_speed_10m_max=[18] * 7, wind_gusts_10m_max=[35] * 7,
                           weather_code=[81] * 7, uv_index_max=[9] * 7))


def cap_inmet(ident, sev="Severe"):
    agora = datetime.now(timezone.utc)
    return f"""<?xml version="1.0"?><alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
<identifier>{ident}</identifier><sender>cap@inmet.gov.br</sender><sent>{agora.isoformat()}</sent>
<status>Actual</status><msgType>Alert</msgType><scope>Public</scope>
<info><event>Tempestade</event><severity>{sev}</severity>
<onset>{(agora - timedelta(hours=1)).isoformat()}</onset><expires>{(agora + timedelta(hours=20)).isoformat()}</expires>
<description>Chuva entre 30 e 60 mm/h</description><instruction>Evite abrigo sob árvores</instruction>
<web>https://alertas2.inmet.gov.br/{ident}</web>
<parameter><valueName>Municipios</valueName><value>Resende - RJ (3304201), Itatiaia - RJ (3302254)</value></parameter>
</info></alert>""".encode()


def feed_idap():
    agora = datetime.now(timezone.utc)
    return f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><identifier>DC-1</identifier><sender>cenad</sender>
<sent>{agora.isoformat()}</sent><status>Actual</status><msgType>Alert</msgType><scope>Public</scope>
<source>Defesa Civil</source>
<info><event>Alagamentos</event><severity>Moderate</severity><headline>Alerta Moderado de alagamentos</headline>
<senderName>Defesa Civil do Estado do Rio de Janeiro</senderName>
<onset>{(agora - timedelta(hours=1)).isoformat()}</onset><expires>{(agora + timedelta(hours=10)).isoformat()}</expires>
<area><areaDesc>Barra Mansa/RJ</areaDesc></area></info></alert></feed>""".encode()


class SessaoFalsa:
    def __init__(self):
        self.fora = set()
        self.chamadas = []

    def get(self, url, params=None, headers=None, timeout=None, allow_redirects=True):
        self.chamadas.append(url)
        if any(f in url for f in self.fora):
            raise requests.ConnectionError("fora do ar")
        if "open-meteo" in url:
            return Resp(200, open_meteo(params))
        if url.endswith("/avisos/ativos"):
            return Resp(200, {"hoje": [{"id": 555, "municipios": "Resende - RJ (3304201), Itatiaia - RJ (3302254)"}],
                              "futuro": []})
        if "/avisos/rss/" in url:
            return Resp(200, conteudo=cap_inmet(url.rsplit("/", 1)[-1]))
        if "idap" in url:
            return Resp(200, conteudo=feed_idap())
        if "met.no" in url:
            return Resp(503)
        return Resp(404)


class MetaFalsa:
    def __init__(self, conta, registro):
        self.conta, self.reg = conta, registro

    def enviar_dm(self, destino, texto):
        if self.reg.get("falhar"):
            erro = self.reg["falhar"].pop(0)
            raise erro
        self.reg.setdefault("dm", []).append((destino, texto))
        return "mid.1"

    def responder_comentario(self, cid, texto):
        self.reg.setdefault("pub", []).append((cid, texto))
        return "c.1"

    def respostas_do_comentario(self, cid):
        return [{"id": "c.1", "username": self.conta.handle}] if self.reg.get("pub") else []

    def segue_perfil(self, uid):
        return self.reg.get("segue", True)

    def quem_sou(self):
        return {"id": "17841400000000001", "username": self.conta.handle}

    def assinar_webhooks(self):
        return {"success": True}


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    conta = Conta(handle="previsaosulflu", nome="Sul Flu", api="instagram", uf="RJ",
                  regiao_ibge={"3306305", "3300407", "3304201", "3302254"},
                  assinatura="— Bia e Bira", trava_seguidor=True, ativo=True,
                  bairros="bairros_sulflu.json", access_token="t", app_secret="segredo",
                  verify_token="v", instagram_id="17841400000000001")
    reg = {}
    sessao = SessaoFalsa()
    aj = Ajustes(dados=tmp_path, sal="s", monitor=False)
    # relógio fixo às 10h: o texto muda conforme a hora (à noite mostra amanhã)
    from central.atendimento import Atendimento
    monkeypatch.setattr(Atendimento, "agora", staticmethod(
        lambda fuso="America/Sao_Paulo": datetime.now(ZoneInfo(fuso)).replace(hour=10, minute=0)))
    app = create_app(aj, {"previsaosulflu": conta}, iniciar_threads=False,
                     cliente_fabrica=lambda c: MetaFalsa(c, reg), sessao_http=sessao)
    ctx = app.extensions["central"]
    ctx["mon"].alertas.atualizar_inmet()
    ctx["mon"].alertas.atualizar_idap()
    return app, ctx, reg, sessao


def assinar(corpo):
    bruto = json.dumps(corpo).encode()
    return bruto, "sha256=" + hmac.new(b"segredo", bruto, hashlib.sha256).hexdigest()


def comentario(cid, texto, autor="999"):
    return {"object": "instagram", "entry": [{"id": "17841400000000001", "time": 1, "changes": [
        {"field": "comments", "value": {"id": cid, "text": texto, "from": {"id": autor, "username": "fulano"},
                                         "media": {"id": "m1"}}}]}]}


def dm(mid, texto, autor="999"):
    return {"object": "instagram", "entry": [{"id": "17841400000000001", "time": 1, "messaging": [
        {"sender": {"id": autor}, "recipient": {"id": "17841400000000001"},
         "message": {"mid": mid, "text": texto}}]}]}


def rodar(ctx, vezes=3):
    at = ctx["at"]
    for _ in range(vezes):
        for ev in ctx["banco"].proximos_eventos():
            at.processar_evento(ev)
        for s in ctx["banco"].proximas_saidas():
            at.enviar_saida(s)


def postar(app, corpo, assinatura=None):
    bruto, sig = assinar(corpo)
    return app.test_client().post("/webhook/previsaosulflu", data=bruto,
                                  headers={"X-Hub-Signature-256": assinatura or sig,
                                           "Content-Type": "application/json"})


# ---------------------------------------------------------------- testes
def test_cidade_sozinha_traz_previsao_e_alerta(ambiente):
    app, ctx, reg, _ = ambiente
    assert postar(app, dm("m1", "Resende")).status_code == 200
    rodar(ctx)
    texto = reg["dm"][0][1]
    assert "Resende (RJ)" in texto and "ALERTA OFICIAL" in texto and "Laranja (perigo)" in texto
    assert "PREVISÃO (modelo" in texto and "Open-Meteo" in texto and "atualizada" in texto


def test_bairro_e_ambiguidade(ambiente):
    app, ctx, reg, _ = ambiente
    postar(app, dm("m1", "Aterrado"))
    postar(app, dm("m2", "Vila Santa Cecília", autor="888"))
    rodar(ctx)
    assert "Aterrado, Volta Redonda (RJ)" in reg["dm"][0][1]
    assert "Volta Redonda ou Resende" in reg["dm"][1][1]


def test_municipio_homonimo_vale_o_do_estado(ambiente):
    _, ctx, _, _ = ambiente
    # existe Bom Jesus em vários estados; no Sul Flu é o bairro de Volta Redonda
    r = ctx["at"].montar("previsaosulflu", "Bom Jesus", None, "dm", "x")
    assert "Bom Jesus, Volta Redonda (RJ)" in r["dm"]
    assert "Valença (RJ)" in ctx["at"].montar("previsaosulflu", "Valença", None, "dm", "x")["dm"]
    # capital famosa que também é bairro da região: aí pergunta
    assert ctx["at"].montar("previsaosulflu", "Belo Horizonte", None, "dm", "x")["tipo"] == "pergunta"
    r2 = ctx["at"].montar("previsaosulflu", "Valença BA", None, "dm", "x")
    assert "Valença (BA)" in r2["dm"]


def test_amanha_fim_de_semana_horario_acumulado(ambiente):
    _, ctx, _, _ = ambiente
    at = ctx["at"]
    assert "Amanhã (" in at.montar("previsaosulflu", "Amanhã vai ter temporal em Resende?", None, "dm", "a")["dm"]
    fds = at.montar("previsaosulflu", "Como estará o tempo no fim de semana em Paraty?", None, "dm", "b")["dm"]
    assert "Sábado (" in fds and "Domingo (" in fds
    hor = at.montar("previsaosulflu", "Que horas começa a chover em Volta Redonda?", None, "dm", "c")["dm"]
    assert "entre 15h e 19h" in hor
    acc = at.montar("previsaosulflu", "Qual o acumulado de chuva em Piraí?", None, "dm", "d")["dm"]
    assert "Acumulado previsto: 12,0 mm" in acc
    assert "80% de chance" in acc


def test_continuidade_da_conversa(ambiente):
    app, ctx, reg, _ = ambiente
    postar(app, dm("m1", "Barra Mansa"))
    rodar(ctx)
    postar(app, dm("m2", "e amanhã, preciso levar guarda-chuva?"))
    rodar(ctx)
    assert "Barra Mansa (RJ)" in reg["dm"][1][1] and "guarda-chuva" in reg["dm"][1][1]


def test_alerta_defesa_civil_basta(ambiente):
    _, ctx, _, _ = ambiente
    r = ctx["at"].montar("previsaosulflu", "Tem alerta em Barra Mansa?", None, "dm", "x")
    assert "Defesa Civil do Estado do Rio de Janeiro" in r["dm"]
    assert "Alerta Moderado de alagamentos" in r["dm"]


def test_ausencia_de_alerta_nao_garante(ambiente):
    _, ctx, _, _ = ambiente
    r = ctx["at"].montar("previsaosulflu", "Tem alerta em Paraty?", None, "dm", "x")
    assert "Nenhum aviso oficial vigente foi localizado" in r["dm"]
    assert "não garante ausência de risco" in r["dm"]


def test_fonte_indisponivel_informa(ambiente):
    _, ctx, _, sessao = ambiente
    sessao.fora |= {"open-meteo", "met.no", "inmet"}
    ctx["mon"].alertas.atualizar_inmet()
    r = ctx["at"].montar("previsaosulflu", "Valença", None, "dm", "x")
    assert "temporariamente indisponível" in r["dm"]
    assert "Não consegui consultar agora: INMET" in r["dm"]


def test_previsao_responde_no_proprio_comentario(ambiente):
    app, ctx, reg, _ = ambiente
    reg["segue"] = False
    postar(app, comentario("c1", "Resende tem alerta de chuva?"))
    rodar(ctx)
    ident, resposta = reg["pub"][0]
    assert ident == "c1"
    assert "Resende (RJ)" in resposta and "INMET" in resposta and "199" in resposta
    assert "Chuva:" in resposta and "Direct" not in resposta
    assert "dm" not in reg


def test_pedido_sem_cidade_recebe_pergunta_publica(ambiente):
    app, ctx, reg, _ = ambiente
    postar(app, comentario("c9", "Qual a previsão do tempo?"))
    rodar(ctx)
    assert "cidade" in reg["pub"][0][1]
    assert "dm" not in reg


def test_duplicidade_e_reinicio(ambiente, tmp_path):
    app, ctx, reg, sessao = ambiente
    postar(app, dm("m1", "Resende"))
    postar(app, dm("m1", "Resende"))  # Meta reenviando o mesmo evento
    # "reinício": nova app sobre o mesmo disco, antes de processar
    conta = ctx["contas"]["previsaosulflu"]
    app2 = create_app(Ajustes(dados=tmp_path, sal="s", monitor=False), {"previsaosulflu": conta},
                      iniciar_threads=False, cliente_fabrica=lambda c: MetaFalsa(c, reg), sessao_http=sessao)
    rodar(app2.extensions["central"])
    rodar(ctx)
    assert len(reg["dm"]) == 1


def test_assinatura_invalida_rejeitada(ambiente):
    app, ctx, reg, _ = ambiente
    assert postar(app, dm("m1", "Resende"), assinatura="sha256=00").status_code == 403
    assert ctx["banco"].proximos_eventos() == []


def test_trava_seguidor_libera_alerta(ambiente):
    app, ctx, reg, _ = ambiente
    reg["segue"] = False
    for i in range(2):
        postar(app, dm(f"p{i}", "Paraty", autor="777"))
        rodar(ctx)
    assert "por conta da casa" in reg["dm"][0][1]
    assert "quem segue" in reg["dm"][1][1]
    postar(app, dm("p9", "Resende", autor="777"))  # com alerta oficial: sempre libera
    rodar(ctx)
    assert "ALERTA OFICIAL" in reg["dm"][2][1]


def test_token_190_nao_perde_mensagem(ambiente):
    app, ctx, reg, _ = ambiente
    reg["falhar"] = [ErroMeta(400, 190, mensagem="invalid token")]
    postar(app, dm("m1", "Resende"))
    rodar(ctx, 1)
    with ctx["banco"].conexao() as c:
        st = c.execute("SELECT status, erro FROM saidas").fetchone()
    assert st["status"] == "pendente" and st["erro"] == "token inválido"


def test_elogio_e_infra(ambiente):
    _, ctx, _, _ = ambiente
    assert ctx["at"].montar("previsaosulflu", "Parabéns pelo trabalho!", None, "comentario", "x")["tipo"] == "social"
    r = ctx["at"].montar("previsaosulflu", "A represa do Funil abriu as comportas? Resende", None, "dm", "x")
    assert "não tenho uma fonte" in r["dm"]


def test_sem_dados_pessoais_apos_envio(ambiente):
    app, ctx, reg, _ = ambiente
    postar(app, dm("m1", "Resende"))
    rodar(ctx)
    with ctx["banco"].conexao() as c:
        ev = c.execute("SELECT texto, remetente, status FROM eventos").fetchone()
        s = c.execute("SELECT destino, texto FROM saidas").fetchone()
    assert ev["status"] == "concluido" and ev["texto"] is None and ev["remetente"] is None
    assert s["destino"] is None and s["texto"] is None


def test_nivel_e_granizo_e_janela(ambiente):
    _, ctx, _, _ = ambiente
    r = ctx["at"].montar("previsaosulflu", "Qual o nível do alerta em Resende?", None, "dm", "x")["dm"]
    assert "Nível mais alto vigente: Laranja (perigo) — INMET" in r
    g = ctx["at"].montar("previsaosulflu", "Tem previsão de granizo em Paraty?", None, "dm", "x")["dm"]
    assert "🧊" in g
    from central.clima import janela_chuva
    horas = [dict(t=f"2026-12-02T{h:02d}:00", prob=80 if h >= 10 else 0, mm=1 if h >= 10 else 0) for h in range(24)]
    assert janela_chuva(horas) == "a partir das 10h até a meia-noite"
    assert janela_chuva([dict(t=f"2026-12-05T{h:02d}:00", prob=90, mm=2) for h in range(24)]) == "ao longo de todo o dia"


def test_pontos_de_referencia(ambiente):
    _, ctx, _, _ = ambiente
    cat = ctx["cat"]
    r = cat.resolver("A Serra das Araras estará interditada?", "previsaosulflu", "RJ", set())
    assert r.local.municipio.nome == "Piraí"
    assert cat.resolver("represa do Funil", "previsaosulflu", "RJ", set()).local.municipio.nome == "Resende"


def test_bairros_curados_do_rj():
    from pathlib import Path
    from central.geo import Catalogo
    c = Catalogo()
    c.carregar_bairros("previsaorj", Path(__file__).parents[1] / "dados" / "bairros_rj.json")
    reg = {"3304557", "3303302"}
    r = c.resolver("Vai chover no Maracanã?", "previsaorj", "RJ", reg)
    assert r.local.bairro == "Maracanã" and r.local.coord
    assert c.resolver("Barra", "previsaorj", "RJ", reg).local.bairro == "Barra da Tijuca"
    assert c.resolver("Campo Grande", "previsaorj", "RJ", reg).local.municipio.uf == "RJ"
    assert c.resolver("Campo Grande MS", "previsaorj", "RJ", reg).local.municipio.uf == "MS"
    assert c.resolver("Centro", "previsaorj", "RJ", reg).situacao == "ambiguo"
    assert c.resolver("Icaraí", "previsaorj", "RJ", reg).local.municipio.nome == "Niterói"


def test_deteccao_de_token_facebook():
    from central.config import Conta
    from central.meta import ClienteMeta

    class R:
        def __init__(s, st, j): s.status_code, s._j = st, j
        def json(s): return s._j

    class H:
        def __init__(s): s.urls = []
        def request(s, m, url, params=None, **kw):
            s.urls.append(url)
            if "graph.instagram.com" in url:
                return R(400, {"error": {"code": 190, "message": "Cannot parse access token"}})
            if url.endswith("/me") and "facebook" in url:
                return R(200, {"id": "u1", "name": "Pablo"})
            if url.endswith("me/accounts"):
                return R(200, {"data": [{"id": "PG1", "access_token": "pagtok",
                                         "instagram_business_account": {"id": "IG9", "username": "previsaors"}}]})
            return R(200, {})
    c = Conta(handle="previsaors", nome="RS", api="auto", uf="RS", regiao_ibge=set(), assinatura="a",
              trava_seguidor=False, ativo=True, access_token="systok", app_secret="x", verify_token="v")
    h = H()
    eu = ClienteMeta(c, sessao=h).quem_sou()
    assert eu == {"id": "IG9", "username": "previsaors"}
    assert c.api == "facebook" and c.page_id == "PG1" and c.access_token == "pagtok"


def test_verify_token_unico_da_rede(monkeypatch):
    from central.config import carregar_contas
    monkeypatch.setenv("REDE_VERIFY_TOKEN", "unico")
    assert carregar_contas()["otemposp"].verify_token == "unico"


def test_token_instagram_aceito_no_host_facebook():
    from central.config import Conta
    from central.meta import ClienteMeta

    class R:
        def __init__(s, st, j): s.status_code, s._j = st, j
        def json(s): return s._j

    class H:
        def request(s, m, url, params=None, **kw):
            if "graph.instagram.com" in url:
                return R(400, {"error": {"code": 190}})
            if url.endswith("/IG7"):
                return R(200, {"id": "IG7", "username": "otemposp"})
            return R(200, {"message_id": "x"})
    c = Conta(handle="otemposp", nome="SP", api="auto", uf="SP", regiao_ibge=set(), assinatura="a",
              trava_seguidor=False, ativo=True, access_token="t", app_secret="x", verify_token="v",
              instagram_id="IG7")
    cli = ClienteMeta(c, sessao=H())
    assert cli.quem_sou() == {"id": "IG7", "username": "otemposp"}
    assert c.api == "facebook_ig" and cli._remetente() == "IG7"


def test_previsaope_variacoes_e_ambiguidade():
    from central import geo
    c = geo.Catalogo()
    r = c.resolver("previsão para Jaboatão", perfil="previsaope", uf_perfil="PE")
    assert r.situacao == "ok" and r.local.municipio.nome == "Jaboatão dos Guararapes"
    assert c.resolver("Noronha", perfil="previsaope", uf_perfil="PE").local.municipio.ibge == "2605459"
    assert c.resolver("Porto de Galinhas", perfil="previsaope", uf_perfil="PE").local.municipio.nome == "Ipojuca"
    r = c.resolver("santa cruz", perfil="previsaope", uf_perfil="PE")
    assert r.situacao == "ambiguo" and "Santa Cruz do Capibaribe" in r.pergunta
    assert c.resolver("Santa Cruz do Capibaribe", perfil="previsaope", uf_perfil="PE").situacao == "ok"
    # outros perfis seguem como antes
    assert c.resolver("Cabo Frio", perfil="previsaosulflu", uf_perfil="RJ").local.municipio.nome == "Cabo Frio"
    assert "santa cruz" not in c.ambiguos.get("previsaosulflu", {})


def test_previsaopara_cidades_nomes_curtos_e_distritos():
    from central import geo
    from central.config import AQUI
    c = geo.Catalogo()
    c.carregar_bairros("previsaopara", AQUI / "dados" / "bairros_pa.json")

    def r(t):
        return c.resolver(t, perfil="previsaopara", uf_perfil="PA", ibges_regiao={"1501402"})
    pa = [m for m in c.por_ibge.values() if m.uf == "PA"]
    assert len(pa) == 144
    for m in pa:
        for modelo in ("{}", "{} PA", "previsão para {}", "Previsão para {} Pará", "{} - PA"):
            x = r(modelo.format(m.nome))
            assert x.situacao == "ok" and x.local.municipio.ibge == m.ibge, (modelo, m.nome, x)
    for t, esperado in {"Salinas": "Salinópolis", "Canaã": "Canaã dos Carajás", "Mosqueiro": "Belém",
                        "Icoaraci": "Belém", "Alter do Chão": "Santarém", "Castelo dos Sonhos": "Altamira",
                        "previsão para salinas": "Salinópolis", "santa isabel": "Santa Izabel do Pará"}.items():
        x = r(t)
        assert x.situacao == "ok" and x.local.municipio.nome == esperado, (t, x)
    assert r("Castelo dos Sonhos").local.coord == (-8.32, -55.10)   # fica longe da sede
    x = r("São Domingos")
    assert x.situacao == "ambiguo" and "Capim" in x.pergunta and "Araguaia" in x.pergunta
    assert r("Salinas MG").local.municipio.uf == "MG"
    for t in ("Pará", "previsão para o Pará", "boa noite para todos", "manda para mim"):
        assert r(t).situacao == "nenhum", t
    # os outros perfis não herdam os nomes curtos do Pará
    assert c.resolver("Salinas", perfil="previsaomg", uf_perfil="MG").local.municipio.uf == "MG"
    assert c.resolver("Bom Jesus do Tocantins", perfil="previsaomg", uf_perfil="MG").local.municipio.uf == "TO"


def test_app_compartilhado_herda_so_o_segredo(monkeypatch):
    from central.config import carregar_contas
    monkeypatch.delenv("INSTAGRAM_CONTAS", raising=False)
    monkeypatch.setenv("PERFIS_ATIVOS", "previsaomg")
    monkeypatch.setenv("PERFIS_ATIVOS_ADICIONAIS", "previsaopara")
    monkeypatch.setenv("IG_PREVISAOMG_APP_SECRET", "segredo-mg")
    monkeypatch.setenv("IG_PREVISAOMG_TOKEN", "token-mg")
    monkeypatch.setenv("REDE_VERIFY_TOKEN", "v")
    monkeypatch.delenv("IG_PREVISAOPARA_APP_SECRET", raising=False)
    monkeypatch.delenv("IG_PREVISAOPARA_TOKEN", raising=False)
    c = carregar_contas()["previsaopara"]
    assert c.ativo and c.app_secret == "segredo-mg" and c.access_token == ""
    assert not c.credenciais_completas
    monkeypatch.setenv("IG_PREVISAOPARA_TOKEN", "token-pa")
    c = carregar_contas()["previsaopara"]
    assert c.credenciais_completas and c.access_token == "token-pa"


def test_previsaoma_cidades_nomes_curtos_e_distritos():
    from central import geo
    from central.config import AQUI
    c = geo.Catalogo()
    c.carregar_bairros("previsaoma", AQUI / "dados" / "bairros_ma.json")

    def r(t):
        return c.resolver(t, perfil="previsaoma", uf_perfil="MA", ibges_regiao={"2111300"})
    ma = [m for m in c.por_ibge.values() if m.uf == "MA"]
    assert len(ma) == 217
    for m in ma:
        for modelo in ("{}", "{} MA", "previsão para {}", "Previsão para {} Maranhão", "{} - MA"):
            x = r(modelo.format(m.nome))
            assert x.situacao == "ok" and x.local.municipio.ibge == m.ibge, (modelo, m.nome, x)
    for t, esperado in {"São Luiz": "São Luís", "slz": "São Luís", "Atins": "Barreirinhas",
                        "Ribamar": "São José de Ribamar", "Itapecuru": "Itapecuru Mirim",
                        "Governador Edison Lobão": "Ribeirãozinho do Maranhão"}.items():
        x = r(t)
        assert x.situacao == "ok" and x.local.municipio.nome == esperado, (t, x)
    x = r("São João")
    assert x.situacao == "ambiguo" and "Patos" in x.pergunta and "Soter" in x.pergunta
    for t in ("Maranhão", "previsão para o Maranhão", "boa noite para todos", "manda para mim", "Sarney"):
        assert r(t).situacao == "nenhum", t
    # os outros perfis não herdam os nomes curtos do Maranhão
    assert c.resolver("São Luiz", perfil="previsaomg", uf_perfil="MG").local.municipio.uf == "RR"


def test_previsaoam_cidades_nomes_curtos_distritos_e_fusos():
    from central import geo
    from central.config import AQUI
    c = geo.Catalogo()
    c.carregar_bairros("previsaoam", AQUI / "dados" / "bairros_am.json")

    def r(t):
        return c.resolver(t, perfil="previsaoam", uf_perfil="AM", ibges_regiao={"1302603"})
    am = [m for m in c.por_ibge.values() if m.uf == "AM"]
    assert len(am) == 62
    for m in am:
        for modelo in ("{}", "{} AM", "previsão para {}", "Previsão para {} Amazonas", "{} - AM"):
            x = r(modelo.format(m.nome))
            assert x.situacao == "ok" and x.local.municipio.ibge == m.ibge, (modelo, m.nome, x)
    for t, esperado in {"São Gabriel": "São Gabriel da Cachoeira", "Figueiredo": "Presidente Figueiredo",
                        "Ponta Negra": "Manaus", "Balbina": "Presidente Figueiredo", "Matupi": "Manicoré",
                        "Careiro Castanho": "Careiro", "São Paulo": "São Paulo"}.items():
        x = r(t)
        assert x.situacao == "ok" and x.local.municipio.nome == esperado, (t, x)
    for t in ("Amazonas", "previsão para o Amazonas", "am", "boa noite para todos", "manda para mim"):
        assert r(t).situacao == "nenhum", t
    fuso = {m.nome: m.fuso for m in am}
    assert fuso["Tabatinga"] == fuso["Eirunepé"] == "America/Rio_Branco"
    assert fuso["Manaus"] == fuso["Lábrea"] == "America/Porto_Velho"


def test_previsaopb_cidades_nomes_curtos_e_regioes():
    from central import geo
    from central.config import AQUI
    c = geo.Catalogo()
    c.carregar_bairros("previsaopb", AQUI / "dados" / "bairros_pb.json")

    def r(t):
        return c.resolver(t, perfil="previsaopb", uf_perfil="PB", ibges_regiao={"2507507"})
    pb = [m for m in c.por_ibge.values() if m.uf == "PB"]
    assert len(pb) == 223
    for m in pb:
        for modelo in ("{}", "{} PB", "previsão para {}", "Previsão para {} Paraíba", "{} - PB"):
            x = r(modelo.format(m.nome))
            if m.nome == "Manaíra":      # também é bairro de João Pessoa: pergunta
                assert x.situacao == "ambiguo"
                continue
            assert x.situacao == "ok" and x.local.municipio.ibge == m.ibge, (modelo, m.nome, x)
    for t, esperado in {"Jampa": "João Pessoa", "Campina": "Campina Grande", "Souza": "Sousa",
                        "Tambaú": "João Pessoa", "Jacumã": "Conde", "Belém": "Belém",
                        "Campo de Santana": "Tacima"}.items():
        x = r(t)
        assert x.situacao == "ok" and x.local.municipio.nome == esperado, (t, x)
        assert x.local.municipio.uf == "PB"
    for t in ("São José", "São João", "Santana", "Sertão", "Cariri"):
        assert r(t).situacao == "ambiguo", t
    for t in ("Paraíba", "previsão para a Paraíba", "boa noite para todos"):
        assert r(t).situacao == "nenhum", t
    # responder à pergunta de Manaíra encerra a dúvida
    assert r("cidade de Manaíra").local.municipio.nome == "Manaíra"
    assert r("bairro Manaíra").local.municipio.nome == "João Pessoa"
    # os outros perfis não herdam os nomes da Paraíba
    assert c.resolver("Sertão", perfil="previsaomg", uf_perfil="MG").local.municipio.uf == "RS"


def test_aviso_retirado_pelo_inmet_deixa_de_ser_vigente(ambiente):
    import time as relogio
    app, ctx, reg, sessao = ambiente
    al = ctx["mon"].alertas

    def inmet():
        return [a for a in al.vigentes("3304201") if a["fonte"] == "INMET"]

    def visto_ha(minutos):
        with ctx["mon"].banco.transacao() as c:
            c.execute("UPDATE alertas SET visto=?", (relogio.time() - minutos * 60,))
    assert inmet()
    visto_ha(300)
    al.atualizar_inmet()                 # continua na lista: permanece
    assert inmet()
    original = sessao.get

    def sem_avisos(url, **kw):
        if url.endswith("/avisos/ativos"):
            return Resp(200, {"hoje": [], "futuro": []})
        return original(url, **kw)
    sessao.get = sem_avisos
    visto_ha(10)
    al.atualizar_inmet()                 # sumiu agora: espera a folga
    assert inmet()
    visto_ha(60)
    al.atualizar_inmet()                 # segue fora da lista: sai
    assert not inmet()
    assert any(a["fonte"] == "Defesa Civil" for a in al.vigentes("3300407"))
    sessao.get = original
    al.atualizar_inmet()                 # voltou à lista: volta a valer
    assert inmet()


def test_previsaorj_distritos_e_sigla_de_sao_goncalo():
    from central import geo
    from central.config import AQUI, carregar_contas
    conta = carregar_contas()["previsaorj"]
    c = geo.Catalogo()
    c.carregar_bairros("previsaorj", AQUI / "dados" / conta.bairros)

    def r(t):
        return c.resolver(t, "previsaorj", "RJ", conta.regiao_ibge)
    for t, esperado in {"Tamoios": "Cabo Frio", "tamoios rj": "Cabo Frio", "Unamar": "Cabo Frio",
                        "Neves/ SG": "São Gonçalo", "Neves": "São Gonçalo", "SG": "São Gonçalo",
                        "Alcântara": "São Gonçalo", "Alcântara MA": "Alcântara",
                        "Ribeirão das Neves": "Ribeirão das Neves", "Cabo Frio": "Cabo Frio",
                        "São Gonçalo": "São Gonçalo"}.items():
        x = r(t)
        assert x.situacao == "ok" and x.local.municipio.nome == esperado, (t, x)


def test_token_do_sistema_com_reserva():
    from central.meta import ClienteMeta

    class Sessao:
        modo = "ok"

        def request(self, metodo, url, params=None, **kw):
            tok = params["access_token"]
            if tok == "sistema" and self.modo == "fora":
                return Resp(503, {})
            if tok == "sistema" and self.modo == "ok" and url.endswith("/me/accounts"):
                return Resp(200, {"data": []})
            if tok == "sistema" and self.modo == "ok" and url.endswith("/178"):
                return Resp(200, {"id": "178", "username": "previsaorj"})
            if tok == "reserva" and "graph.instagram.com" in url:
                return Resp(200, {"user_id": "178", "username": "previsaorj"})
            return Resp(400, {"error": {"code": 190, "message": "invalid"}})

    def cliente(modo):
        conta = Conta(handle="previsaorj", nome="RJ", api="auto", uf="RJ", regiao_ibge=set(), assinatura="",
                      trava_seguidor=True, ativo=True, access_token="sistema", token_reserva="reserva",
                      app_secret="s", verify_token="v", instagram_id="178")
        conta.api_original = "auto"
        s = Sessao()
        s.modo = modo
        return ClienteMeta(conta, sessao=s), conta
    cli, conta = cliente("ok")
    assert cli.quem_sou()["username"] == "previsaorj"
    assert conta.access_token == "sistema" and conta.api == "facebook_ig"
    cli, conta = cliente("recusado")
    assert cli.quem_sou()["username"] == "previsaorj"
    assert conta.access_token == "reserva" and conta.api == "instagram"
    cli, conta = cliente("fora")          # Meta fora do ar não é motivo para trocar
    with pytest.raises(Exception):
        cli.quem_sou()
    assert conta.access_token == "sistema"
