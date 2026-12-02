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
        host = "graph.facebook.com" if self.conta.api == "facebook" else "graph.instagram.com"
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
        """Identifica a conta e, se preciso, detecta o tipo de token (Instagram x Facebook)."""
        if self.conta.api != "facebook":
            try:
                j = self._req("GET", "me", params={"fields": "user_id,username"})
                return {"id": str(j.get("user_id") or j.get("id")), "username": j.get("username")}
            except ErroMeta as e:
                if not e.token_invalido:
                    raise
                # token do Login do Facebook / usuário do sistema: tenta o outro host
                self.conta.api = "facebook"
                self._definir_host()
        if self.conta.instagram_id and self.conta.page_id:
            j = self._req("GET", self.conta.instagram_id, params={"fields": "id,username"})
            return {"id": str(j.get("id")), "username": j.get("username")}
        paginas = self._req("GET", "me/accounts", params={
            "fields": "id,name,access_token,instagram_business_account{id,username}", "limit": 100})
        for pg in paginas.get("data", []):
            ig = pg.get("instagram_business_account") or {}
            if (ig.get("username") or "").casefold() == self.conta.handle:
                self.conta.instagram_id = str(ig["id"])
                self.conta.page_id = str(pg["id"])
                if pg.get("access_token"):
                    self.conta.access_token = pg["access_token"]  # token da Página para mensagens
                return {"id": self.conta.instagram_id, "username": ig.get("username")}
        raise ErroMeta(404, mensagem="conta do Instagram não encontrada nas Páginas do token")

    def assinar_webhooks(self) -> dict:
        if self.conta.api == "facebook":
            if not self.conta.page_id:
                raise ErroMeta(400, mensagem="page_id ausente")
            return self._req("POST", f"{self.conta.page_id}/subscribed_apps",
                             params={"subscribed_fields": "messages,feed"})
        return self._req("POST", "me/subscribed_apps",
                         params={"subscribed_fields": "comments,messages"})

    def _remetente(self):
        return self.conta.page_id if self.conta.api == "facebook" else "me"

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
