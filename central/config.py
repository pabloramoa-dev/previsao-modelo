"""Configuração: perfis públicos (perfis.json) + credenciais do ambiente."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

AQUI = Path(__file__).parent


@dataclass
class Conta:
    handle: str
    nome: str
    api: str
    uf: str
    regiao_ibge: set[str]
    assinatura: str
    trava_seguidor: bool
    ativo: bool
    bairros: str | None = None
    bairros_estado: str | None = None  # segunda camada: bairros do resto do estado
    access_token: str = ""
    # Token do usuário do sistema (não expira). Se a Meta o recusar, vale o access_token de reserva.
    token_reserva: str = ""
    app_secret: str = ""
    verify_token: str = ""
    instagram_id: str = ""
    page_id: str = ""
    username_confirmado: str = ""
    api_original: str = ""
    extras: dict = field(default_factory=dict)

    @property
    def credenciais_completas(self) -> bool:
        return all((self.access_token, self.app_secret, self.verify_token))


def _env(handle: str, nome: str) -> str:
    chave = f"IG_{re.sub(r'[^A-Z0-9]', '_', handle.upper())}_{nome}"
    return (os.getenv(chave) or "").strip()


def carregar_contas() -> dict[str, Conta]:
    dados = json.loads((AQUI / "perfis.json").read_text(encoding="utf-8"))
    extra = json.loads(os.getenv("INSTAGRAM_CONTAS") or "{}")
    ativos_env = {h.strip().lstrip("@").casefold() for h in (os.getenv("PERFIS_ATIVOS") or "").split(",")
                  if h.strip()}
    ativos_adicionais = {h.strip().lstrip("@").casefold() for h in (os.getenv("PERFIS_ATIVOS_ADICIONAIS") or "").split(",")
                         if h.strip()}
    contas = {}
    for handle, p in dados.items():
        if handle.startswith("_"):
            continue
        e = extra.get(handle, {})
        dono = p.get("app_compartilhado") or ""
        conta = Conta(
            handle=handle, nome=p["nome"], api=p.get("api", "instagram"), uf=p["uf"],
            regiao_ibge=set(p.get("regiao_ibge", [])), assinatura=p["assinatura"],
            trava_seguidor=bool(p.get("trava_seguidor")),
            ativo=((handle in ativos_env) if ativos_env else bool(p.get("ativo"))) or handle in ativos_adicionais,
            bairros=p.get("bairros"), bairros_estado=p.get("bairros_estado"),
            access_token=e.get("access_token") or _env(handle, "TOKEN"),
            # Perfis do mesmo app da Meta usam o mesmo segredo: não precisa repetir no Render.
            app_secret=(e.get("app_secret") or _env(handle, "APP_SECRET")
                        or (extra.get(dono, {}).get("app_secret") or _env(dono, "APP_SECRET") if dono else "")),
            verify_token=(e.get("verify_token") or _env(handle, "VERIFY_TOKEN")
                          or (os.getenv("REDE_VERIFY_TOKEN") or "").strip()),
            instagram_id=str(e.get("instagram_id") or _env(handle, "ID") or p.get("instagram_id") or ""),
            page_id=str(e.get("page_id") or _env(handle, "PAGE_ID")),
        )
        conta.api_original = conta.api
        sistema = _env(handle, "TOKEN_SISTEMA")
        if sistema:
            conta.token_reserva, conta.access_token = conta.access_token, sistema
        contas[handle] = conta
    return contas


@dataclass
class Ajustes:
    dados: Path = Path(os.getenv("DATA_DIR", "/var/data/rede"))
    sal: str = os.getenv("REDE_HASH_SALT", "")
    versao_graph: str = os.getenv("META_GRAPH_VERSION", "v23.0")
    limite_hora_pessoa: int = int(os.getenv("LIMITE_HORA_PESSOA", "8"))
    limite_dia_pessoa: int = int(os.getenv("LIMITE_DIA_PESSOA", "30"))
    limite_hora_perfil: int = int(os.getenv("LIMITE_HORA_PERFIL", "400"))
    limite_dia_perfil: int = int(os.getenv("LIMITE_DIA_PERFIL", "3000"))
    respostas_sociais_dia: int = int(os.getenv("RESPOSTAS_SOCIAIS_DIA", "40"))
    simular: bool = os.getenv("SIMULAR_ENABLED", "true").lower() == "true"
    envio_real: bool = os.getenv("ENVIO_REAL", "true").lower() == "true"
    monitor: bool = os.getenv("MONITOR_ENABLED", "true").lower() == "true"
