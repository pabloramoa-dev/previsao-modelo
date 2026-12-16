"""Rotinas contínuas: alertas oficiais, tokens, saúde, GitHub Actions e limpeza."""
from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from datetime import datetime, timezone

import requests

from .meta import ErroMeta

log = logging.getLogger("central.monitor")

INTERVALOS = {
    "idap": int(os.getenv("INTERVALO_DEFESA_CIVIL", "300")),
    "inmet": int(os.getenv("INTERVALO_INMET", "600")),
    "saude": 300,
    "github": int(os.getenv("INTERVALO_GITHUB", "900")),
    "tokens": int(os.getenv("INTERVALO_TOKENS", str(6 * 3600))),
    "limpeza": 24 * 3600,
    "novos_alertas": 300,
    "comentarios_sp": 180,
}


def memoria_mb() -> float | None:
    try:
        with open("/proc/self/status") as f:
            for linha in f:
                if linha.startswith("VmRSS:"):
                    return round(int(linha.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def memoria_cgroup_mb() -> float | None:
    for caminho in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            return round(int(open(caminho).read().strip()) / 1048576, 1)
        except (OSError, ValueError):
            continue
    return None


class Monitor:
    def __init__(self, banco, alertas, atendimento, contas, ajustes):
        self.banco, self.alertas, self.at, self.contas, self.aj = banco, alertas, atendimento, contas, ajustes
        self.ultimo = {k: 0.0 for k in INTERVALOS}
        self.estado = {}
        self.parar = threading.Event()
        self.gh = requests.Session()
        tok = os.getenv("GITHUB_TOKEN_LEITURA")
        if tok:
            self.gh.headers["Authorization"] = "Bearer " + tok

    def laco(self):
        time.sleep(3)
        while not self.parar.is_set():
            agora = time.time()
            for nome, intervalo in INTERVALOS.items():
                if agora - self.ultimo[nome] >= intervalo:
                    self.ultimo[nome] = agora
                    try:
                        getattr(self, "_" + nome)()
                    except Exception:  # noqa: BLE001
                        log.exception("rotina %s falhou", nome)
                        self.banco.falha("monitor", "", nome, "excecao")
            self.parar.wait(15)

    def _idap(self):
        self.estado["idap_novos"] = self.alertas.atualizar_idap()

    def _inmet(self):
        self.estado["inmet_novos"] = self.alertas.atualizar_inmet()

    def _saude(self):
        uso = shutil.disk_usage(self.aj.dados)
        self.estado["disco"] = dict(total_mb=round(uso.total / 1048576), usado_mb=round(uso.used / 1048576),
                                    pct=round(uso.used * 100 / uso.total, 1))
        try:
            banco_mb = os.path.getsize(self.banco.caminho) / 1048576
        except OSError:
            banco_mb = 0
        self.estado["banco_mb"] = round(banco_mb, 2)
        self.estado["memoria_processo_mb"] = memoria_mb()
        self.estado["memoria_conteiner_mb"] = memoria_cgroup_mb()
        self.estado["cpu_s"] = round(time.process_time(), 1)
        if self.estado["disco"]["pct"] >= 70:
            self.banco.falha("saude", "", "disco_70", str(self.estado["disco"]))

    def _tokens(self):
        for h, conta in self.contas.items():
            if not conta.ativo:
                continue
            if not conta.credenciais_completas:
                log.warning("Meta %s: credenciais incompletas", h)
                self.at._marcar_token(h, False, "credenciais incompletas")
                continue
            try:
                eu = self.at.cliente(h).quem_sou()
                conta.instagram_id = conta.instagram_id or str(eu.get("id") or "")
                conta.username_confirmado = (eu.get("username") or "").casefold()
                ok = conta.username_confirmado in {h, ""}
                self.at._marcar_token(h, ok, None if ok else f"token de outra conta: {eu.get('username')}",
                                      eu.get("username"), conta.instagram_id)
                log.info("Meta %s: identidade validada=%s api=%s", h, ok, conta.api)
                if not ok:
                    conta.ativo = False  # nunca responder em nome da conta errada
            except ErroMeta as e:
                log.warning("Meta %s: identidade falhou HTTP=%s codigo=%s", h, e.http, e.codigo)
                self.at._marcar_token(h, False, f"HTTP {e.http} codigo {e.codigo}: {e.mensagem[:250]}")
                self.banco.falha("token", h, e.codigo or e.http, e.mensagem)

    def assinar(self):
        with self.banco.conexao() as c:
            ok = {l["perfil"] for l in c.execute("SELECT perfil FROM perfis_saude WHERE token_ok=1")}
        for h, conta in self.contas.items():
            if not conta.ativo or not conta.credenciais_completas:
                continue
            if h not in ok:
                self.estado.setdefault("assinaturas", {})[h] = "aguardando token válido"
                continue
            try:
                self.at.cliente(h).assinar_webhooks()
                self.estado.setdefault("assinaturas", {})[h] = "ok"
                log.info("Meta %s: assinatura webhook solicitada com sucesso", h)
            except ErroMeta as e:
                self.estado.setdefault("assinaturas", {})[h] = f"HTTP {e.http} codigo {e.codigo} {e.mensagem[:80]}"
                log.warning("Meta %s: assinatura falhou HTTP=%s codigo=%s", h, e.http, e.codigo)
                self.banco.falha("assinatura", h, e.codigo or e.http, e.mensagem)

    def _github(self):
        falhas = {}
        for h, conta in self.contas.items():
            repo = getattr(conta, "repositorio", None) or conta.extras.get("repositorio")
            if not repo:
                continue
            try:
                r = self.gh.get(f"https://api.github.com/repos/{repo}/actions/runs",
                                params={"per_page": 20}, timeout=15)
                if r.status_code != 200:
                    falhas[h] = f"api HTTP {r.status_code}"
                    continue
                ruins = [dict(workflow=x["name"], conclusao=x["conclusion"], quando=x["created_at"],
                              url=x["html_url"])
                         for x in r.json().get("workflow_runs", [])
                         if x.get("conclusion") in {"failure", "timed_out", "startup_failure"}]
                falhas[h] = ruins[:5]
            except requests.RequestException as exc:
                falhas[h] = type(exc).__name__
        self.estado["github_actions"] = falhas

    def _novos_alertas(self):
        """Registra alertas novos por perfil. Disparo de edição extraordinária fica
        desligado (EDICAO_EXTRA_ENABLED) para não duplicar com os monitores dos repositórios."""
        with self.banco.transacao() as c:
            novos = [dict(l) for l in c.execute("SELECT chave,municipios,evento,severidade FROM alertas WHERE novo=1")]
            c.execute("UPDATE alertas SET novo=0 WHERE novo=1")
        for a in novos:
            mun = set((a["municipios"] or "").split(","))
            for h, conta in self.contas.items():
                if conta.regiao_ibge & mun:
                    self.banco.somar(h, "alertas_detectados")
                    with self.banco.transacao() as c:
                        c.execute("INSERT OR IGNORE INTO execucoes VALUES (?,?,?)",
                                  (f"alerta:{h}:{a['chave']}", "detectado", time.time()))

    def _comentarios_sp(self):
        """Recuperação restrita a pedidos de previsão de SP, sem repetir respostas."""
        h = "otemposp"
        conta = self.contas.get(h)
        if not conta or not conta.ativo or not conta.credenciais_completas:
            log.warning("Recuperacao %s: perfil inativo ou credenciais incompletas", h)
            return
        # Nunca consultar/publicar com credenciais de outra conta.
        if conta.username_confirmado != h or not conta.instagram_id:
            log.warning("Recuperacao %s: aguardando identidade confirmada", h)
            return
        with self.banco.conexao() as c:
            saude = c.execute("SELECT token_ok FROM perfis_saude WHERE perfil=?", (h,)).fetchone()
        if not saude or not saude["token_ok"]:
            log.warning("Recuperacao %s: token nao validado", h)
            return
        cli = self.at.cliente(h)
        vistos = novos = 0
        limite = datetime.now(timezone.utc).timestamp() - 24 * 3600

        def paginas(caminho, campos, max_paginas):
            params = {"fields": campos, "limit": 50}
            for _ in range(max_paginas):
                j = cli._req("GET", caminho, params=dict(params))
                for item in j.get("data", []):
                    yield item
                paging = j.get("paging") or {}
                if not paging.get("next"):
                    return
                cursor = (paging.get("cursors") or {}).get("after")
                if not cursor or cursor == params.get("after"):
                    break
                params["after"] = cursor
            # Resultado incompleto: não presumir ausência de resposta.
            raise ErroMeta(409, mensagem="paginacao incompleta")

        try:
            # Limites intencionais: cinco publicações recentes, duas páginas de comentários.
            midias = cli._req("GET", f"{conta.instagram_id}/media",
                              params={"fields": "id", "limit": 5}).get("data", [])
            for midia in midias:
                mid = str(midia.get("id") or "")
                if not mid.isdecimal():
                    continue
                try:
                    for item in paginas(f"{mid}/comments", "id,text,timestamp,username,from", 2):
                        cid = str(item.get("id") or "")
                        texto = str(item.get("text") or "")[:500]
                        autor = item.get("from") or {}
                        usuario = str(item.get("username") or autor.get("username") or "").casefold()
                        pessoa = str(autor.get("id") or "")
                        if not cid.isdecimal() or not usuario or usuario == h or pessoa == conta.instagram_id:
                            continue
                        try:
                            ts = datetime.fromisoformat(str(item.get("timestamp") or "").replace("Z", "+00:00"))
                            if ts.tzinfo is None or ts.timestamp() < limite:
                                continue
                        except ValueError:
                            continue
                        # Não recuperar elogios, propaganda ou comentários sem município.
                        res = self.at.cat.resolver(texto, h, conta.uf, conta.regiao_ibge)
                        if res.situacao != "ok" or res.local.municipio.uf != conta.uf:
                            continue
                        vistos += 1
                        with self.banco.conexao() as c:
                            existente = c.execute(
                                "SELECT 1 FROM eventos WHERE perfil=? AND tipo='comentario' AND id=?",
                                (h, cid)).fetchone()
                        if existente:
                            continue
                        try:
                            respondeu = any(
                                str(x.get("username") or (x.get("from") or {}).get("username") or "").casefold() == h
                                or str((x.get("from") or {}).get("id") or "") == conta.instagram_id
                                for x in paginas(f"{cid}/replies", "id,username,from", 2))
                        except ErroMeta as e:
                            log.warning("Recuperacao %s: nao foi possivel conferir replies HTTP=%s codigo=%s", h, e.http, e.codigo)
                            continue
                        if respondeu:
                            continue
                        if self.banco.registrar_evento(h, "comentario", cid, pessoa or None, texto, mid):
                            novos += 1
                            self.banco.somar(h, "comentarios_recuperados")
                            self.at.acordar.set()
                            if novos >= 10:
                                break
                    if novos >= 10:
                        break
                except ErroMeta as e:
                    log.warning("Recuperacao %s: consulta comentarios HTTP=%s codigo=%s", h, e.http, e.codigo)
                    self.banco.falha("recuperacao_comentarios", h, e.codigo or e.http, "consulta comentarios")
            log.info("Recuperacao %s: pedidos encontrados=%s enfileirados=%s", h, vistos, novos)
        except ErroMeta as e:
            log.warning("Recuperacao %s: consulta midias HTTP=%s codigo=%s", h, e.http, e.codigo)
            self.banco.falha("recuperacao_comentarios", h, e.codigo or e.http, "consulta midias")

    def _limpeza(self):
        self.banco.limpar()
