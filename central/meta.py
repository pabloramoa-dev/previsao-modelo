"""Cliente da Meta para os dois tipos de conexão usados na rede.

- api="instagram": token do "Login do Instagram" (graph.instagram.com);
- api="facebook": token do "Login do Facebook"/usuário do sistema
  (graph.facebook.com, mensagens via Página vinculada).

Usar o host errado para o tipo de token gera OAuth 190 — foi a causa do erro
do @previsaors no serviço antigo.
"""
from __future__ import annotations

import requests


class ErroMeta(Exception):
    def __init__(self, http, codigo=None, subcodigo=None, mensagem="", incerto=False):
        super().__init__(f"HTTP {http} codigo={codigo} sub={subcodigo}")
        self.http, self.codigo, self.subcodigo = http, codigo, subcodigo
        self.mensagem = mensagem[:200]
        self.incerto = incerto  # resultado desconhecido (timeout após envio)

    @property
    def token_invalido(self):
        return self.codigo == 190

    @property
    def temporario(self):
        return (self.incerto or self.http in {429, 500, 502, 503, 504} or self.http is None
                or self.codigo in {1, 2, 4, 17, 32, 341, 613})

    @property
    def ja_respondido(self):
        # Meta recusa segunda resposta privada ao mesmo comentário
        return self.codigo == 10 and "already" in self.mensagem.casefold() or self.subcodigo == 2534023


class ClienteMeta:
    def __init__(self, conta, versao="v23.0", sessao=None):
        self.conta = conta
        self.http = sessao or requests.Session()
        self.versao = versao
        self._definir_host()

    def _definir_host(self):
        host = "graph.facebook.com" if self.conta.api in {"facebook", "facebook_ig"} else "graph.instagram.com"
        self.base = f"https://{host}/{self.versao}"

    def _req(self, metodo, caminho, **kw):
        kw.setdefault("timeout", 15)
        params = kw.pop("params", {}) or {}
        params["access_token"] = self.conta.access_token
        try:
            r = self.http.request(metodo, f"{self.base}/{caminho}", params=params, **kw)
        except requests.Timeout as exc:
            raise ErroMeta(None, mensagem="timeout", incerto=(metodo == "POST")) from exc
        except requests.RequestException as exc:
            raise ErroMeta(None, mensagem=type(exc).__name__) from exc
        if r.status_code >= 400:
            try:
                e = r.json().get("error") or {}
            except ValueError:
                e = {}
            raise ErroMeta(r.status_code, e.get("code"), e.get("error_subcode"), str(e.get("message", "")))
        try:
            return r.json()
        except ValueError:
            return {}

    # ------------------------------------------------------------ identidade
    def quem_sou(self) -> dict:
        """Identifica a conta; se o token do sistema for recusado, volta ao de reserva."""
        try:
            return self._identificar()
        except ErroMeta as erro:
            reserva = getattr(self.conta, "token_reserva", "")
            # Só troca quando a Meta recusou o token: queda de rede ou erro 5xx não conta.
            if not reserva or not getattr(self, "recusado", False):
                raise
            principal = self.conta.access_token
            self.conta.access_token = reserva
            try:
                eu = self._identificar()
            except ErroMeta:
                self.conta.access_token = principal
                raise erro from None
            self.conta.token_reserva = principal
            return eu

    def _identificar(self) -> dict:
        """Identifica a conta testando os formatos de token possíveis.

        Ordem: (1) Login do Instagram em graph.instagram.com; (2) token de usuário do
        Instagram aceito em graph.facebook.com; (3) usuário do Facebook/sistema com
        Páginas. Guarda em self.diagnostico só os códigos de cada tentativa.
        """
        self.diagnostico = []
        self.recusado = True
        original = self.conta.api_original or self.conta.api
        tentativas = []
        if original in {"instagram", "auto"}:
            tentativas.append("ig_host")
        if self.conta.instagram_id:
            tentativas.append("fb_igid")
        tentativas += ["fb_me", "fb_paginas"]
        for t in tentativas:
            try:
                if t == "ig_host":
                    self.conta.api = "instagram"; self._definir_host()
                    j = self._req("GET", "me", params={"fields": "user_id,username"})
                    return {"id": str(j.get("user_id") or j.get("id")), "username": j.get("username")}
                self.conta.api = "facebook"; self._definir_host()
                if t == "fb_igid":
                    j = self._req("GET", self.conta.instagram_id, params={"fields": "id,username"})
                    if (j.get("username") or "").casefold() == self.conta.handle:
                        self.conta.api = "facebook_ig"
                        self._definir_host()
                        return {"id": str(j["id"]), "username": j.get("username")}
                    self.diagnostico.append(f"{t}: id pertence a {j.get('username')}")
                    continue
                if t == "fb_me":
                    j = self._req("GET", "me", params={"fields": "id,name"})
                    if (j.get("username") or "").casefold() == self.conta.handle:
                        self.conta.instagram_id = str(j["id"])
                        self.conta.api = "facebook_ig"  # token do Instagram via graph.facebook.com
                        self._definir_host()
                        return {"id": self.conta.instagram_id, "username": j.get("username")}
                    self.diagnostico.append(f"{t}: conta nao e Instagram ({'username' in j})")
                    continue
                paginas = self._req("GET", "me/accounts", params={
                    "fields": "id,name,access_token,instagram_business_account{id,username}", "limit": 100})
                nomes = []
                for pg in paginas.get("data", []):
                    ig = pg.get("instagram_business_account") or {}
                    nomes.append(ig.get("username") or "-")
                    if (ig.get("username") or "").casefold() == self.conta.handle:
                        self.conta.instagram_id = str(ig["id"])
                        self.conta.page_id = str(pg["id"])
                        if pg.get("access_token"):
                            self.conta.access_token = pg["access_token"]
                        return {"id": self.conta.instagram_id, "username": ig.get("username")}
                self.diagnostico.append(f"{t}: {len(nomes)} paginas sem a conta")
            except ErroMeta as e:
                if e.http is None or e.http >= 500 or e.codigo in {1, 2, 4, 17, 32, 613}:
                    self.recusado = False
                self.diagnostico.append(f"{t}: HTTP {e.http} cod {e.codigo} sub {e.subcodigo} {e.mensagem[:60]}")
        raise ErroMeta(404, mensagem=" ; ".join(self.diagnostico)[:300])

    def assinar_webhooks(self) -> dict:
        if self.conta.api == "facebook_ig":
            return self._req("POST", f"{self.conta.instagram_id}/subscribed_apps",
                             params={"subscribed_fields": "comments,messages"})
        if self.conta.api == "facebook":
            if not self.conta.page_id:
                raise ErroMeta(400, mensagem="page_id ausente")
            return self._req("POST", f"{self.conta.page_id}/subscribed_apps",
                             params={"subscribed_fields": "messages,feed"})
        return self._req("POST", "me/subscribed_apps",
                         params={"subscribed_fields": "comments,messages"})

    def _remetente(self):
        if self.conta.api == "facebook":
            return self.conta.page_id
        if self.conta.api == "facebook_ig":
            return self.conta.instagram_id
        return "me"

    # ------------------------------------------------------------ envios
    def enviar_dm(self, destino: dict, texto: str) -> str:
        j = self._req("POST", f"{self._remetente()}/messages",
                      json={"recipient": destino, "message": {"text": texto[:1000]}})
        return str(j.get("message_id") or j.get("id") or "ok")

    def responder_comentario(self, comentario_id: str, texto: str) -> str:
        j = self._req("POST", f"{comentario_id}/replies", data={"message": texto[:2200]})
        return str(j.get("id") or "ok")

    def respostas_do_comentario(self, comentario_id: str) -> list[dict]:
        j = self._req("GET", f"{comentario_id}/replies", params={"fields": "id,username,from"})
        return j.get("data", [])

    def segue_perfil(self, usuario_id: str):
        if self.conta.api == "facebook":
            return None
        try:
            j = self._req("GET", usuario_id, params={"fields": "is_user_follow_business"})
            return bool(j.get("is_user_follow_business"))
        except ErroMeta:
            return None
