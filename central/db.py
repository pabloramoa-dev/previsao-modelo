"""SQLite no disco permanente: eventos, fila de saída, contexto, cache e métricas.

Princípios:
- o webhook só responde 200 depois de gravar o evento (fila durável);
- um evento só fica "concluido" depois que a Meta confirmou cada envio;
- envio com resultado desconhecido fica "incerto" e passa por reconciliação;
- ids de pessoas são guardados só enquanto há envio pendente; contexto e
  limites usam hash com sal; textos são apagados após o processamento.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS eventos (
  perfil TEXT NOT NULL, tipo TEXT NOT NULL, id TEXT NOT NULL,
  remetente TEXT, texto TEXT, midia TEXT,
  status TEXT NOT NULL DEFAULT 'novo',   -- novo|processando|aguardando_envio|concluido|ignorado|falhou
  tentativas INTEGER NOT NULL DEFAULT 0, proxima REAL NOT NULL DEFAULT 0,
  erro TEXT, criado REAL NOT NULL, atualizado REAL NOT NULL,
  PRIMARY KEY (perfil, tipo, id));
CREATE INDEX IF NOT EXISTS eventos_fila ON eventos(status, proxima);
CREATE TABLE IF NOT EXISTS saidas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  perfil TEXT NOT NULL, evento_tipo TEXT NOT NULL, evento_id TEXT NOT NULL,
  ordem INTEGER NOT NULL, canal TEXT NOT NULL,   -- dm|resposta_privada|comentario
  destino TEXT, texto TEXT, depende_de INTEGER, sufixo_confirmacao TEXT,
  status TEXT NOT NULL DEFAULT 'pendente',       -- pendente|enviado|incerto|falhou|cancelado
  tentativas INTEGER NOT NULL DEFAULT 0, proxima REAL NOT NULL DEFAULT 0,
  meta_id TEXT, http INTEGER, codigo_meta INTEGER, erro TEXT,
  criado REAL NOT NULL, atualizado REAL NOT NULL);
CREATE INDEX IF NOT EXISTS saidas_fila ON saidas(status, proxima);
CREATE TABLE IF NOT EXISTS contexto (
  perfil TEXT, pessoa TEXT, ibge TEXT, bairro TEXT, atualizado REAL,
  PRIMARY KEY (perfil, pessoa));
CREATE TABLE IF NOT EXISTS cortesia (perfil TEXT, pessoa TEXT, usado REAL, PRIMARY KEY (perfil, pessoa));
CREATE TABLE IF NOT EXISTS limites (perfil TEXT, pessoa TEXT, instante REAL);
CREATE INDEX IF NOT EXISTS limites_idx ON limites(perfil, pessoa, instante);
CREATE TABLE IF NOT EXISTS cache (chave TEXT PRIMARY KEY, valor TEXT, gravado REAL, expira REAL);
CREATE TABLE IF NOT EXISTS alertas (
  chave TEXT PRIMARY KEY, fonte TEXT, orgao TEXT, evento TEXT, severidade TEXT,
  nivel TEXT, titulo TEXT, inicio TEXT, fim TEXT, municipios TEXT, descricao TEXT,
  instrucoes TEXT, url TEXT, visto REAL, novo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS fontes (nome TEXT PRIMARY KEY, ok INTEGER, ultima_ok REAL,
  ultima_tentativa REAL, erro TEXT);
CREATE TABLE IF NOT EXISTS perfis_saude (perfil TEXT PRIMARY KEY, token_ok INTEGER,
  verificado REAL, erro TEXT, username TEXT, instagram_id TEXT);
CREATE TABLE IF NOT EXISTS metricas (dia TEXT, perfil TEXT, nome TEXT, valor INTEGER,
  PRIMARY KEY (dia, perfil, nome));
CREATE TABLE IF NOT EXISTS falhas (instante REAL, origem TEXT, perfil TEXT, codigo TEXT, detalhe TEXT);
CREATE TABLE IF NOT EXISTS execucoes (chave TEXT PRIMARY KEY, valor TEXT, instante REAL);
"""


class Banco:
    def __init__(self, caminho: str | os.PathLike, sal: str):
        self.caminho = str(caminho)
        Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        self.sal = sal.encode()
        self._local = threading.local()
        self._trava_escrita = threading.Lock()
        with self.conexao() as c:
            c.executescript(ESQUEMA)

    def reabrir(self) -> None:
        """Após fork: travas e conexões novas (as herdadas podem estar presas)."""
        self._local = threading.local()
        self._trava_escrita = threading.Lock()

    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.caminho, timeout=30, isolation_level=None,
                                  check_same_thread=False)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA busy_timeout=30000")
            con.execute("PRAGMA synchronous=NORMAL")
            self._local.con = con
        return con

    @contextmanager
    def conexao(self):
        yield self._con()

    @contextmanager
    def transacao(self):
        with self._trava_escrita:
            con = self._con()
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise

    def hash_pessoa(self, perfil: str, pessoa: str) -> str:
        return hashlib.sha256(self.sal + f"{perfil}:{pessoa}".encode()).hexdigest()[:32]

    # ------------------------------------------------------------ eventos
    def registrar_evento(self, perfil, tipo, ident, remetente, texto, midia=None) -> bool:
        agora = time.time()
        with self.transacao() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO eventos (perfil,tipo,id,remetente,texto,midia,criado,atualizado)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (perfil, tipo, ident, remetente, (texto or "")[:600], midia, agora, agora))
            return cur.rowcount == 1

    def proximos_eventos(self, limite=10):
        agora = time.time()
        with self.transacao() as c:
            linhas = c.execute(
                "SELECT * FROM eventos WHERE status IN ('novo','processando') AND proxima<=? "
                "ORDER BY criado LIMIT ?", (agora, limite)).fetchall()
            for l in linhas:
                c.execute("UPDATE eventos SET status='processando', atualizado=? "
                          "WHERE perfil=? AND tipo=? AND id=?", (agora, l["perfil"], l["tipo"], l["id"]))
            return [dict(l) for l in linhas]

    def adiar_evento(self, ev, erro, espera):
        with self.transacao() as c:
            c.execute("UPDATE eventos SET status='novo', tentativas=tentativas+1, proxima=?, erro=?,"
                      " atualizado=? WHERE perfil=? AND tipo=? AND id=?",
                      (time.time() + espera, erro[:200], time.time(), ev["perfil"], ev["tipo"], ev["id"]))

    def finalizar_evento(self, ev, status, erro=None):
        with self.transacao() as c:
            c.execute("UPDATE eventos SET status=?, erro=?, texto=NULL, atualizado=?"
                      " WHERE perfil=? AND tipo=? AND id=?",
                      (status, erro, time.time(), ev["perfil"], ev["tipo"], ev["id"]))

    def enfileirar_saidas(self, ev, saidas: list[dict]):
        """Grava as respostas e marca o evento como aguardando envio, atomicamente."""
        agora = time.time()
        with self.transacao() as c:
            ids = []
            for ordem, s in enumerate(saidas):
                dep = ids[s["depende_de"]] if s.get("depende_de") is not None else None
                cur = c.execute(
                    "INSERT INTO saidas (perfil,evento_tipo,evento_id,ordem,canal,destino,texto,"
                    "depende_de,sufixo_confirmacao,criado,atualizado) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (ev["perfil"], ev["tipo"], ev["id"], ordem, s["canal"],
                     json.dumps(s["destino"]), s["texto"], dep, s.get("sufixo_confirmacao"),
                     agora, agora))
                ids.append(cur.lastrowid)
            c.execute("UPDATE eventos SET status='aguardando_envio', texto=NULL, atualizado=?"
                      " WHERE perfil=? AND tipo=? AND id=?", (agora, ev["perfil"], ev["tipo"], ev["id"]))

    # ------------------------------------------------------------ saídas
    def proximas_saidas(self, limite=10):
        agora = time.time()
        with self.conexao() as c:
            return [dict(l) for l in c.execute(
                "SELECT s.* FROM saidas s WHERE s.status IN ('pendente','incerto') AND s.proxima<=? "
                "AND (s.depende_de IS NULL OR EXISTS (SELECT 1 FROM saidas d WHERE d.id=s.depende_de "
                "AND d.status IN ('enviado','falhou','cancelado'))) ORDER BY s.id LIMIT ?",
                (agora, limite)).fetchall()]

    def status_saida(self, sid) -> str | None:
        with self.conexao() as c:
            l = c.execute("SELECT status FROM saidas WHERE id=?", (sid,)).fetchone()
            return l["status"] if l else None

    def atualizar_saida(self, sid, **campos):
        campos["atualizado"] = time.time()
        sets = ", ".join(f"{k}=?" for k in campos)
        with self.transacao() as c:
            c.execute(f"UPDATE saidas SET {sets} WHERE id=?", (*campos.values(), sid))
            linha = c.execute("SELECT perfil,evento_tipo,evento_id FROM saidas WHERE id=?", (sid,)).fetchone()
            if linha and campos.get("status") in {"enviado", "falhou", "cancelado"}:
                abertas = c.execute(
                    "SELECT COUNT(*) FROM saidas WHERE perfil=? AND evento_tipo=? AND evento_id=?"
                    " AND status IN ('pendente','incerto')", tuple(linha)).fetchone()[0]
                if not abertas:
                    falhas = c.execute(
                        "SELECT COUNT(*) FROM saidas WHERE perfil=? AND evento_tipo=? AND evento_id=?"
                        " AND status='enviado'", tuple(linha)).fetchone()[0]
                    c.execute("UPDATE eventos SET status=?, remetente=NULL, atualizado=? WHERE perfil=?"
                              " AND tipo=? AND id=?",
                              ("concluido" if falhas else "falhou", time.time(), *linha))
                    # minimização: apaga destino e texto das saídas encerradas
                    c.execute("UPDATE saidas SET destino=NULL, texto=NULL WHERE perfil=? AND "
                              "evento_tipo=? AND evento_id=?", tuple(linha))

    # ------------------------------------------------------------ contexto / limites
    def salvar_contexto(self, perfil, pessoa, ibge, bairro):
        with self.transacao() as c:
            c.execute("INSERT OR REPLACE INTO contexto VALUES (?,?,?,?,?)",
                      (perfil, self.hash_pessoa(perfil, pessoa), ibge, bairro, time.time()))

    def contexto(self, perfil, pessoa, validade=6 * 3600):
        with self.conexao() as c:
            l = c.execute("SELECT ibge,bairro,atualizado FROM contexto WHERE perfil=? AND pessoa=?",
                          (perfil, self.hash_pessoa(perfil, pessoa))).fetchone()
        if l and time.time() - l["atualizado"] < validade:
            return l["ibge"], l["bairro"]
        return None

    def usar_cortesia(self, perfil, pessoa) -> bool:
        """True se a cortesia ainda não tinha sido usada (e a consome)."""
        with self.transacao() as c:
            cur = c.execute("INSERT OR IGNORE INTO cortesia VALUES (?,?,?)",
                            (perfil, self.hash_pessoa(perfil, pessoa), time.time()))
            return cur.rowcount == 1

    def cortesia_usada(self, perfil, pessoa) -> bool:
        with self.conexao() as c:
            return c.execute("SELECT 1 FROM cortesia WHERE perfil=? AND pessoa=?",
                             (perfil, self.hash_pessoa(perfil, pessoa))).fetchone() is not None

    def dentro_do_limite(self, perfil, pessoa, por_hora, por_dia) -> bool:
        h = self.hash_pessoa(perfil, pessoa) if pessoa else "*"
        agora = time.time()
        with self.transacao() as c:
            hora = c.execute("SELECT COUNT(*) FROM limites WHERE perfil=? AND pessoa=? AND instante>?",
                             (perfil, h, agora - 3600)).fetchone()[0]
            dia = c.execute("SELECT COUNT(*) FROM limites WHERE perfil=? AND pessoa=? AND instante>?",
                            (perfil, h, agora - 86400)).fetchone()[0]
            if hora >= por_hora or dia >= por_dia:
                return False
            c.execute("INSERT INTO limites VALUES (?,?,?)", (perfil, h, agora))
            return True

    # ------------------------------------------------------------ cache / registros
    def cache_ler(self, chave, aceitar_vencido=False):
        with self.conexao() as c:
            l = c.execute("SELECT valor,gravado,expira FROM cache WHERE chave=?", (chave,)).fetchone()
        if not l or (l["expira"] < time.time() and not aceitar_vencido):
            return None
        return json.loads(l["valor"]), l["gravado"]

    def cache_gravar(self, chave, valor, ttl):
        agora = time.time()
        with self.transacao() as c:
            c.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?)",
                      (chave, json.dumps(valor, ensure_ascii=False), agora, agora + ttl))

    def fonte(self, nome, ok, erro=None):
        agora = time.time()
        with self.transacao() as c:
            if ok:
                c.execute("INSERT INTO fontes VALUES (?,1,?,?,NULL) ON CONFLICT(nome) DO UPDATE SET "
                          "ok=1, ultima_ok=excluded.ultima_ok, ultima_tentativa=excluded.ultima_tentativa,"
                          " erro=NULL", (nome, agora, agora))
            else:
                c.execute("INSERT INTO fontes VALUES (?,0,NULL,?,?) ON CONFLICT(nome) DO UPDATE SET "
                          "ok=0, ultima_tentativa=excluded.ultima_tentativa, erro=excluded.erro",
                          (nome, agora, (erro or "")[:200]))

    def fontes(self):
        with self.conexao() as c:
            return {l["nome"]: dict(l) for l in c.execute("SELECT * FROM fontes")}

    def somar(self, perfil, nome, valor=1):
        dia = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 3600))
        with self.transacao() as c:
            c.execute("INSERT INTO metricas VALUES (?,?,?,?) ON CONFLICT(dia,perfil,nome) DO UPDATE "
                      "SET valor=valor+excluded.valor", (dia, perfil, nome, valor))

    def falha(self, origem, perfil, codigo, detalhe=""):
        with self.transacao() as c:
            c.execute("INSERT INTO falhas VALUES (?,?,?,?,?)",
                      (time.time(), origem, perfil, str(codigo), str(detalhe)[:300]))

    def limpar(self):
        """Retenção (LGPD): mantém só o necessário para operar e auditar."""
        agora = time.time()
        with self.transacao() as c:
            c.execute("DELETE FROM eventos WHERE criado<? AND status IN "
                      "('concluido','ignorado','falhou')", (agora - 30 * 86400,))
            c.execute("UPDATE eventos SET texto=NULL, remetente=NULL WHERE criado<? AND status IN "
                      "('novo','processando')", (agora - 7 * 86400,))
            c.execute("UPDATE eventos SET status='falhou', erro='expirado' WHERE criado<? AND status"
                      " IN ('novo','processando')", (agora - 7 * 86400,))
            c.execute("DELETE FROM saidas WHERE criado<?", (agora - 30 * 86400,))
            c.execute("DELETE FROM contexto WHERE atualizado<?", (agora - 86400,))
            c.execute("DELETE FROM cortesia WHERE usado<?", (agora - 90 * 86400,))
            c.execute("DELETE FROM limites WHERE instante<?", (agora - 2 * 86400,))
            c.execute("DELETE FROM cache WHERE expira<?", (agora - 2 * 86400,))
            c.execute("DELETE FROM alertas WHERE fim<?",
                      (time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(agora - 7 * 86400)),))
            c.execute("DELETE FROM falhas WHERE instante<?", (agora - 60 * 86400,))
            c.execute("DELETE FROM metricas WHERE dia<?",
                      (time.strftime("%Y-%m-%d", time.gmtime(agora - 180 * 86400)),))
        with self.conexao() as c:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
