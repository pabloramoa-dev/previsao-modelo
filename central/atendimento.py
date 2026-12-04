"""Processamento: evento gravado -> resposta enfileirada -> envio confirmado."""
from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import respostas
from .clima import FonteIndisponivel
from .geo import Local
from .meta import ClienteMeta, ErroMeta
from .nlu import interpretar

log = logging.getLogger("central")
ESPERAS = [30, 120, 600, 1800, 3600, 3 * 3600]  # repetição progressiva (s)
MAX_TENTATIVAS = len(ESPERAS)

# Comentário de previsão recebe resposta pública na conversa E resposta privada no Direct.
# A pública sai sempre; o sufixo só entra se o Direct foi aceito pela Meta.
AVISO_ENVIADO = ["📩 Também te mandei no Direct.", "📩 Mandei no seu Direct também.",
                 "📩 Enviei também no Direct."]


class Atendimento:
    def __init__(self, banco, catalogo, clima, alertas, contas, ajustes, cliente_fabrica=None):
        self.banco, self.cat, self.clima, self.alertas = banco, catalogo, clima, alertas
        self.contas, self.aj = contas, ajustes
        self._fabrica = cliente_fabrica or (lambda conta: ClienteMeta(conta, ajustes.versao_graph))
        self._clientes = {}
        self.acordar = threading.Event()
        self.parar = threading.Event()

    def cliente(self, handle):
        if handle not in self._clientes:
            self._clientes[handle] = self._fabrica(self.contas[handle])
        return self._clientes[handle]

    # ------------------------------------------------------------ montagem
    def montar(self, handle: str, texto: str, pessoa: str | None, canal: str, semente: str):
        """Devolve dict(tipo, dm, publico, local) sem enviar nada."""
        conta = self.contas[handle]
        if texto == "__anexo__":
            return dict(tipo="pergunta", texto="Por enquanto eu respondo só mensagens escritas. "
                        "Digite o nome da cidade ou do bairro. 🌦️")
        agora_local = datetime.now(ZoneInfo("America/Sao_Paulo"))
        pedido = interpretar(texto, agora_local.date())
        if pedido.intencao in {"agradecimento", "elogio", "saudacao"}:
            return dict(tipo="social", social=pedido.intencao,
                        texto=respostas.social(pedido.intencao, semente, handle))
        if pedido.intencao == "vazio":
            return dict(tipo="ignorar")
        res = self.cat.resolver(texto, handle, conta.uf, conta.regiao_ibge)
        local = None
        if res.situacao == "ambiguo":
            return dict(tipo="pergunta", texto=res.pergunta)
        if res.situacao == "ok":
            local = res.local
        elif pessoa:
            ctx = self.banco.contexto(handle, pessoa)
            if ctx:
                mun = self.cat.por_ibge[ctx[0]]
                local = self.cat._local_bairro(handle, mun, ctx[1]) if ctx[1] else Local(mun)
        if local is None:
            if canal == "comentario" and pedido.intencao == "previsao" and not re.search(
                    r"\b(previs[aã]o|tempo|clima)\b", texto, re.I):
                return dict(tipo="ignorar")
            return dict(tipo="pergunta", texto=respostas.PEDIR_CIDADE)
        if local.municipio.fuso != "America/Sao_Paulo":
            agora_local = datetime.now(ZoneInfo(local.municipio.fuso))
            pedido = interpretar(texto, agora_local.date())
        try:
            prev = self.clima.previsao(local.municipio, local.coord)
        except FonteIndisponivel as exc:
            log.warning("previsao indisponivel: %s", exc)
            self.banco.falha("previsao", handle, "indisponivel", str(exc)[:200])
            prev = None
        avisos = self.alertas.vigentes(local.municipio.ibge)
        fontes = self.alertas.estado_fontes()
        dm = respostas.resposta_direct(pedido, local, prev, avisos, fontes, agora_local,
                                       conta.assinatura, texto)
        publico = respostas.resposta_publica(pedido, local, prev, avisos, fontes, agora_local, texto)
        return dict(tipo="previsao", dm=dm, publico=publico, local=local, alertas=avisos,
                    tem_previsao=prev is not None)

    # ------------------------------------------------------------ eventos
    def processar_evento(self, ev: dict) -> None:
        handle = ev["perfil"]
        conta = self.contas.get(handle)
        if not conta or not conta.ativo:
            self.banco.finalizar_evento(ev, "ignorado", "perfil inativo")
            return
        pessoa = ev["remetente"]
        canal = "comentario" if ev["tipo"] == "comentario" else "dm"
        texto = (ev["texto"] or "")[:500]
        if pessoa and not self.banco.dentro_do_limite(handle, pessoa, self.aj.limite_hora_pessoa,
                                                      self.aj.limite_dia_pessoa):
            self.banco.somar(handle, "limitado_pessoa")
            self.banco.finalizar_evento(ev, "ignorado", "limite por pessoa")
            return
        if not self.banco.dentro_do_limite(handle, None, self.aj.limite_hora_perfil,
                                           self.aj.limite_dia_perfil):
            self.banco.somar(handle, "limitado_perfil")
            self.banco.adiar_evento(ev, "limite do perfil", 900)
            return
        r = self.montar(handle, texto, pessoa, canal, semente=f"{handle}:{ev['id']}")
        saidas = []
        if r["tipo"] == "ignorar":
            self.banco.finalizar_evento(ev, "ignorado", "sem pedido reconhecido")
            return
        if r["tipo"] == "social":
            if canal == "comentario":
                if not self._pode_social(handle):
                    self.banco.finalizar_evento(ev, "ignorado", "cota social")
                    return
                saidas.append(dict(canal="comentario", destino={"comment_id": ev["id"]}, texto=r["texto"]))
            else:
                saidas.append(dict(canal="dm", destino={"id": pessoa}, texto=r["texto"]))
        elif r["tipo"] == "pergunta":
            if canal == "comentario":
                saidas.append(dict(canal="resposta_privada", destino={"comment_id": ev["id"]},
                                   texto=r["texto"]))
                saidas.append(dict(canal="comentario", destino={"comment_id": ev["id"]},
                                   texto=r["texto"], depende_de=0))
            else:
                saidas.append(dict(canal="dm", destino={"id": pessoa}, texto=r["texto"]))
        else:
            local = r["local"]
            if pessoa:
                self.banco.salvar_contexto(handle, pessoa, local.municipio.ibge, local.bairro)
            tem_alerta = bool(r["alertas"])
            bloquear = False
            if canal == "dm" and conta.trava_seguidor and not tem_alerta and pessoa:
                segue = self.cliente(handle).segue_perfil(pessoa) if self.aj.envio_real else None
                if segue is False:
                    if self.banco.cortesia_usada(handle, pessoa):
                        bloquear = True
                    else:
                        self.banco.usar_cortesia(handle, pessoa)
                        r["dm"] = r["dm"].replace(
                            conta.assinatura,
                            f"🔔 Esta foi por conta da casa. Siga @{handle} para continuar "
                            f"recebendo a previsão do seu bairro. Alertas oficiais são sempre "
                            f"enviados para todos.\n{conta.assinatura}")
            if bloquear:
                aviso = (f"A previsão comum é para quem segue @{handle} 😉 (é de graça). "
                         "Alertas oficiais e orientações de segurança continuam liberados "
                         "para todos — e no momento não localizei aviso oficial vigente para "
                         f"{local.rotulo} nas fontes consultadas.")
                saidas.append(dict(canal="dm", destino={"id": pessoa}, texto=aviso))
            elif canal == "comentario":
                saidas.append(dict(canal="resposta_privada", destino={"comment_id": ev["id"]},
                                   texto=r["dm"]))
                saidas.append(dict(canal="comentario", destino={"comment_id": ev["id"]},
                                   texto=r["publico"], depende_de=0,
                                   sufixo_confirmacao=random.choice(AVISO_ENVIADO)))
            else:
                saidas.append(dict(canal="dm", destino={"id": pessoa}, texto=r["dm"]))
            self.banco.somar(handle, "pedidos_previsao")
            if tem_alerta:
                self.banco.somar(handle, "respostas_com_alerta")
        self.banco.enfileirar_saidas(ev, saidas)
        self.acordar.set()

    def _pode_social(self, handle) -> bool:
        dia = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 3600))
        with self.banco.conexao() as c:
            l = c.execute("SELECT valor FROM metricas WHERE dia=? AND perfil=? AND nome='social'",
                          (dia, handle)).fetchone()
        if l and l["valor"] >= self.aj.respostas_sociais_dia:
            return False
        # responde ~metade dos elogios para não parecer robô repetitivo
        if random.random() < 0.5:
            return False
        self.banco.somar(handle, "social")
        return True

    # ------------------------------------------------------------ envios
    def enviar_saida(self, s: dict) -> None:
        handle = s["perfil"]
        conta = self.contas.get(handle)
        cli = self.cliente(handle)
        destino = json.loads(s["destino"]) if s["destino"] else {}
        texto = s["texto"] or ""
        if s["depende_de"]:
            st_pai = self.banco.status_saida(s["depende_de"])
            if st_pai == "enviado" and s["sufixo_confirmacao"]:
                texto = f"{texto} {s['sufixo_confirmacao']}".strip()
        if not conta or not conta.ativo or not texto:
            self.banco.atualizar_saida(s["id"], status="cancelado", erro="perfil inativo/sem texto")
            return
        if not self.aj.envio_real:
            self.banco.atualizar_saida(s["id"], status="enviado", meta_id="simulado")
            return
        # reconciliação: resultado anterior desconhecido
        if s["status"] == "incerto" and s["canal"] == "comentario":
            try:
                minhas = [x for x in cli.respostas_do_comentario(destino["comment_id"])
                          if (x.get("username") or (x.get("from") or {}).get("username", "")).casefold()
                          == (conta.username_confirmado or handle).casefold()]
                if minhas:
                    self.banco.atualizar_saida(s["id"], status="enviado", meta_id=minhas[0].get("id"),
                                               erro="confirmado na reconciliação")
                    return
            except ErroMeta:
                pass
        if s["status"] == "incerto" and s["canal"] == "dm":
            # DM comum não tem como ser conferida: não repetir às cegas
            self.banco.atualizar_saida(s["id"], status="falhou", erro="resultado desconhecido; não reenviado")
            self.banco.falha("envio", handle, "incerto", "dm sem confirmação")
            return
        try:
            if s["canal"] in {"dm", "resposta_privada"}:
                mid = cli.enviar_dm(destino, texto)
            else:
                mid = cli.responder_comentario(destino["comment_id"], texto)
            self.banco.atualizar_saida(s["id"], status="enviado", meta_id=mid, http=200,
                                       tentativas=s["tentativas"] + 1)
            self.banco.somar(handle, "entregas_" + s["canal"])
        except ErroMeta as e:
            self._tratar_erro(s, e)

    def _tratar_erro(self, s, e: ErroMeta):
        handle = s["perfil"]
        self.banco.falha("envio", handle, e.codigo or e.http, e.mensagem)
        tent = s["tentativas"] + 1
        if s["canal"] == "resposta_privada" and e.ja_respondido:
            self.banco.atualizar_saida(s["id"], status="enviado", erro="já respondido antes",
                                       codigo_meta=e.codigo, tentativas=tent)
            return
        if e.token_invalido:
            self._marcar_token(handle, False, "OAuth 190")
            self.banco.atualizar_saida(s["id"], status="pendente", proxima=time.time() + 6 * 3600,
                                       http=e.http, codigo_meta=e.codigo, erro="token inválido",
                                       tentativas=tent)
            return
        if e.temporario and tent < MAX_TENTATIVAS:
            self.banco.atualizar_saida(s["id"], status="incerto" if e.incerto else "pendente",
                                       proxima=time.time() + ESPERAS[tent - 1], http=e.http,
                                       codigo_meta=e.codigo, erro=e.mensagem[:200], tentativas=tent)
            return
        self.banco.atualizar_saida(s["id"], status="falhou", http=e.http, codigo_meta=e.codigo,
                                   erro=e.mensagem[:200], tentativas=tent)
        self.banco.somar(handle, "falhas_envio")

    def _marcar_token(self, handle, ok, erro=None, username=None, ident=None):
        with self.banco.transacao() as c:
            c.execute("INSERT INTO perfis_saude VALUES (?,?,?,?,?,?) ON CONFLICT(perfil) DO UPDATE SET "
                      "token_ok=excluded.token_ok, verificado=excluded.verificado, erro=excluded.erro,"
                      " username=COALESCE(excluded.username, username),"
                      " instagram_id=COALESCE(excluded.instagram_id, instagram_id)",
                      (handle, int(ok), time.time(), erro, username, ident))

    # ------------------------------------------------------------ laço
    def laco(self):
        while not self.parar.is_set():
            trabalhou = False
            try:
                for ev in self.banco.proximos_eventos():
                    trabalhou = True
                    try:
                        self.processar_evento(ev)
                    except Exception as exc:  # noqa: BLE001
                        log.exception("erro ao processar evento")
                        tent = ev["tentativas"] + 1
                        if tent >= MAX_TENTATIVAS:
                            self.banco.finalizar_evento(ev, "falhou", type(exc).__name__)
                        else:
                            self.banco.adiar_evento(ev, type(exc).__name__, ESPERAS[tent - 1])
                for s in self.banco.proximas_saidas():
                    trabalhou = True
                    try:
                        self.enviar_saida(s)
                    except Exception:  # noqa: BLE001
                        log.exception("erro ao enviar")
                        self.banco.atualizar_saida(s["id"], status="pendente",
                                                   proxima=time.time() + 300,
                                                   tentativas=s["tentativas"] + 1)
            except Exception:  # noqa: BLE001
                log.exception("erro no laço")
            if not trabalhou:
                self.acordar.wait(5)
                self.acordar.clear()


def extrair_eventos(corpo: dict, ids_por_perfil: dict[str, str], handle_url: str, descartes=None):
    """Converte o JSON do webhook em eventos (perfil, tipo, id, remetente, texto, midia)."""
    saida = []
    descartes = descartes if descartes is not None else {}

    def desc(motivo):
        descartes[motivo] = descartes.get(motivo, 0) + 1
    for entrada in corpo.get("entry", []) or []:
        alvo = handle_url
        ident_conta = str(entrada.get("id", ""))
        for h, i in ids_por_perfil.items():
            if i and i == ident_conta:
                alvo = h
        conta_id = ids_por_perfil.get(alvo, "")
        valores = []
        if entrada.get("field") in {"comments", "live_comments"} and isinstance(entrada.get("value"), dict):
            valores.append(entrada["value"])
        for ch in entrada.get("changes", []) or []:
            if ch.get("field") in {"comments", "live_comments"} and isinstance(ch.get("value"), dict):
                valores.append(ch["value"])
        for v in valores:
            autor = v.get("from") or {}
            if conta_id and str(autor.get("id", "")) == conta_id:
                continue
            if (autor.get("username") or "").casefold() == alvo:
                continue
            cid = str(v.get("id", ""))
            if re.fullmatch(r"[\w.:-]{1,200}", cid):
                saida.append((alvo, "comentario", cid, str(autor.get("id") or "") or None,
                              str(v.get("text") or ""), str((v.get("media") or {}).get("id") or "")))
        if not valores and not entrada.get("messaging"):
            desc("entrada_sem_comentario_ou_mensagem:" + ",".join(sorted(k for k in entrada if k not in {"id", "time"}))[:60])
        for item in entrada.get("messaging", []) or []:
            msg = item.get("message") or {}
            rem = str((item.get("sender") or {}).get("id", ""))
            if not msg:
                desc("messaging_sem_message:" + ",".join(sorted(k for k in item if k not in {"sender", "recipient", "timestamp"}))[:60])
                continue
            if msg.get("is_echo") or msg.get("is_self"):
                desc("eco")
                continue
            if not rem or rem == conta_id:
                desc("remetente_e_a_conta")
                continue
            mid = str(msg.get("mid", ""))
            texto = msg.get("text") or ""
            if not texto and msg.get("attachments"):
                texto = ""  # áudio/imagem: responde pedindo texto
            if re.fullmatch(r"[\w.:\-=+/]{1,400}", mid):
                saida.append((alvo, "dm", mid, rem, texto or "__anexo__", None))
            else:
                desc("mid_invalido")
    return saida
