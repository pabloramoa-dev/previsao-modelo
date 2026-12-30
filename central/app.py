"""Central de Atendimento da Rede de Previsão do Tempo (Render).

Início: gunicorn 'central.app:create_app()' --workers 1 --threads 4 --timeout 60
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, request

from .alertas import Alertas
from .atendimento import Atendimento, extrair_eventos
from .clima import Clima
from .config import AQUI, Ajustes, carregar_contas
from .db import Banco
from .geo import Catalogo
from .monitor import Monitor

VERSAO = "central-1.0"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("central")
_iniciado = threading.Lock()


def create_app(ajustes: Ajustes | None = None, contas=None, iniciar_threads=True,
               cliente_fabrica=None, sessao_http=None):
    aj = ajustes or Ajustes()
    if not aj.sal:
        sal_arq = Path(aj.dados) / ".sal"
        Path(aj.dados).mkdir(parents=True, exist_ok=True)
        if not sal_arq.exists():
            sal_arq.write_text(secrets.token_hex(32))
            os.chmod(sal_arq, 0o600)
        aj.sal = sal_arq.read_text().strip()
    contas = contas if contas is not None else carregar_contas()
    for c in contas.values():
        import json as _j
        c.extras = _j.loads((AQUI / "perfis.json").read_text(encoding="utf-8")).get(c.handle, {})
    banco = Banco(Path(aj.dados) / "central.sqlite3", aj.sal)
    cat = Catalogo()
    for h, c in contas.items():
        if c.bairros:
            cat.carregar_bairros(h, AQUI / "dados" / c.bairros)
            if c.bairros_estado:
                cat.somar_bairros_do_estado(h, AQUI / "dados" / c.bairros_estado)
    clima = Clima(banco, sessao=sessao_http)
    alertas = Alertas(banco, cat, sessao=sessao_http)
    at = Atendimento(banco, cat, clima, alertas, contas, aj, cliente_fabrica)
    mon = Monitor(banco, alertas, at, contas, aj)

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 512 * 1024
    app.extensions["central"] = dict(banco=banco, at=at, mon=mon, contas=contas, cat=cat)
    inicio = time.time()
    log.info("Central iniciada: %s perfis ativos de %s", sum(c.ativo for c in contas.values()), len(contas))

    estado_threads = {"pid": None}

    def garantir_threads():
        """Inicia fila e monitor no processo que atende (seguro com fork do gunicorn)."""
        if not iniciar_threads or estado_threads["pid"] == os.getpid():
            return
        with _iniciado:
            if estado_threads["pid"] == os.getpid():
                return
            estado_threads["pid"] = os.getpid()
            banco.reabrir()
            threading.Thread(target=at.laco, name="fila", daemon=True).start()
            if aj.monitor:
                threading.Thread(target=mon.laco, name="monitor", daemon=True).start()
                threading.Thread(target=lambda: (mon._tokens(), mon.assinar()), name="meta-inicio",
                                 daemon=True).start()
            log.info("Rotinas de fundo iniciadas no processo %s", os.getpid())

    app.before_request(garantir_threads)
    app.extensions["central"]["garantir_threads"] = garantir_threads

    @app.get("/")
    @app.get("/ping")
    def ping():
        return jsonify(ok=True, servico="central-previsao", versao=VERSAO,
                       perfis_ativos=sorted(h for h, c in contas.items() if c.ativo),
                       uptime_s=int(time.time() - inicio))

    @app.get("/health")
    def health():
        return "ok", 200

    @app.get("/status")
    def status():
        with banco.conexao() as c:
            fila = {l["status"]: l["n"] for l in c.execute(
                "SELECT status, COUNT(*) n FROM eventos GROUP BY status")}
            saidas = {l["status"]: l["n"] for l in c.execute(
                "SELECT status, COUNT(*) n FROM saidas GROUP BY status")}
            saude = {l["perfil"]: dict(token_ok=bool(l["token_ok"]), erro=l["erro"],
                                       verificado=int(l["verificado"] or 0), username=l["username"])
                     for l in c.execute("SELECT * FROM perfis_saude")}
            metr = {}
            for l in c.execute("SELECT dia,perfil,nome,valor FROM metricas WHERE dia>=date('now','-7 day')"):
                metr.setdefault(l["perfil"] or "geral", {}).setdefault(l["dia"], {})[l["nome"]] = l["valor"]
            falhas = [dict(quando=int(l["instante"]), origem=l["origem"], perfil=l["perfil"], codigo=l["codigo"])
                      for l in c.execute("SELECT * FROM falhas ORDER BY instante DESC LIMIT 30")]
            alertas_vig = c.execute("SELECT COUNT(*) FROM alertas WHERE fim>strftime('%Y-%m-%dT%H:%M:%S','now')").fetchone()[0]
        perfis = {h: dict(ativo=c.ativo, api=c.api, credenciais=c.credenciais_completas,
                          **saude.get(h, {})) for h, c in contas.items()}
        return jsonify(versao=VERSAO, uptime_s=int(time.time() - inicio), perfis=perfis,
                       eventos=fila, saidas=saidas, metricas=metr, falhas_recentes=falhas,
                       fontes=banco.fontes(), alertas_vigentes_total=alertas_vig,
                       monitor={k: v for k, v in mon.estado.items()},
                       municipios_catalogo=len(cat))

    @app.get("/simular")
    def simular():
        """Mostra a resposta que seria enviada (não envia nada à Meta)."""
        if not aj.simular:
            abort(404)
        handle = (request.args.get("perfil") or "").casefold()
        texto = (request.args.get("texto") or "")[:300]
        if handle not in contas or not texto:
            abort(400)
        if not banco.dentro_do_limite("_simular", None, 120, 600):
            abort(429)
        r = at.montar(handle, texto, None, request.args.get("canal", "dm"), semente=texto)
        r.pop("local", None)
        r.pop("alertas", None)
        return jsonify(r)

    @app.route("/webhook/<handle>", methods=["GET", "POST"])
    def webhook(handle):
        handle = handle.casefold()
        conta = contas.get(handle)
        if conta is None or not conta.verify_token:
            abort(404)
        if request.method == "GET":
            if request.args.get("hub.mode") == "subscribe" and hmac.compare_digest(
                    request.args.get("hub.verify_token", ""), conta.verify_token):
                return request.args.get("hub.challenge", ""), 200
            abort(403)
        if not conta.app_secret:
            abort(503)
        corpo_bruto = request.get_data(cache=True)
        esperado = "sha256=" + hmac.new(conta.app_secret.encode(), corpo_bruto, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(esperado, request.headers.get("X-Hub-Signature-256", "")):
            banco.falha("webhook", handle, "assinatura", "")
            abort(403)
        corpo = request.get_json(silent=True) or {}
        banco.somar(handle, "webhooks_recebidos")
        if corpo.get("object") not in {"instagram", "page"}:
            banco.somar(handle, f"webhook_objeto_{str(corpo.get('object'))[:20]}")
            return "", 200
        mesmos = {h: c.instagram_id for h, c in contas.items() if c.app_secret == conta.app_secret}
        novos = 0
        descartes = {}
        for perfil, tipo, ident, rem, texto, midia in extrair_eventos(corpo, mesmos, handle, descartes):
            if perfil not in mesmos:
                continue
            if banco.registrar_evento(perfil, tipo, ident, rem, texto, midia):
                novos += 1
                banco.somar(perfil, "eventos_" + tipo)
        for motivo, n in descartes.items():
            banco.somar(handle, "descarte:" + motivo, n)
            log.warning("webhook %s: descartado %s x%s", handle, motivo, n)
        if novos:
            at.acordar.set()
        return "", 200

    return app
