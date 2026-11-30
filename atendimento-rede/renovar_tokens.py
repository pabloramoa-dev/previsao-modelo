"""Renovação opt-in de tokens Instagram Login. Nunca imprime credenciais.

Executar em ambiente seguro com RENDER_API_KEY; padrão somente validação.
Somente aplicar após confirmar persistência e a autorização de cada perfil.
"""
import argparse
import json
import os
import sys

import requests

BASE = "https://api.render.com/v1/services/srv-dc1skelg1s2s73e9fbb0"
GRAPH = "https://graph.instagram.com/" + os.getenv("META_GRAPH_VERSION", "v27.0")
ALLOWED = {"otemposp", "previsaomg", "previsaopr", "previsaors", "previsaovr"}


def safe_json(response):
    try:
        return response.json()
    except ValueError:
        return {}


def identity(token, expected):
    response = requests.get(GRAPH + "/me", params={"fields": "user_id,username"},
                            headers={"Authorization": "Bearer " + token}, timeout=12)
    data = safe_json(response)
    return response.ok and str(data.get("username", "")).casefold() == expected, (data.get("error") or {}).get("code")


def env_value(session, key):
    response = session.get(BASE + "/env-vars/" + key, timeout=15)
    if not response.ok:
        return None
    data = safe_json(response)
    return data.get("value") or (data.get("envVar") or {}).get("value")


def main(apply=False):
    key = os.getenv("RENDER_API_KEY")
    if not key:
        print("RENDER_API_KEY ausente; configuração necessária.")
        return 2
    session = requests.Session()
    session.headers["Authorization"] = "Bearer " + key
    raw = env_value(session, "INSTAGRAM_CONTAS")
    if not raw:
        print("Configuração da central indisponível.")
        return 2
    accounts = json.loads(raw)
    if not isinstance(accounts, dict):
        print("Configuração inválida.")
        return 2
    if apply and not env_value(session, "SENDER_DATABASE_URL"):
        print("Renovação suspensa: persistência ainda não configurada.")
        return 2
    changed, failed = False, False
    for handle, account in accounts.items():
        if handle not in ALLOWED:
            print(handle, "ignorado: pausa ou conta não habilitada para renovação")
            continue
        token = account.get("access_token")
        if not token:
            failed = True
            print(handle, "token ausente")
            continue
        valid, code = identity(token, handle)
        if not valid:
            failed = True
            print(handle, "requer reautorização ou verificação", code)
            continue
        print(handle, "identidade validada")
        if not apply:
            continue
        response = requests.get("https://graph.instagram.com/refresh_access_token",
            params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=15)
        data = safe_json(response)
        new_token = data.get("access_token")
        if not response.ok or not new_token or not identity(new_token, handle)[0]:
            failed = True
            print(handle, "renovação não confirmada; credencial anterior preservada")
            continue
        account["access_token"] = new_token
        changed = True
        print(handle, "renovação validada")
    if changed:
        # Evita sobrescrever uma alteração de configuração concorrente.
        if env_value(session, "INSTAGRAM_CONTAS") != raw:
            print("Configuração modificada em paralelo; não sobrescrever.")
            return 2
        response = session.put(BASE + "/env-vars/INSTAGRAM_CONTAS",
                               json={"value": json.dumps(accounts)}, timeout=15)
        if not response.ok:
            print("Atualização Render recusada:", response.status_code)
            return 2
        response = session.post(BASE + "/deploys", json={"clearCache": "do_not_clear"}, timeout=15)
        if not response.ok:
            print("Credenciais atualizadas; deploy não confirmado:", response.status_code)
            return 2
        print("Credenciais atualizadas; deploy solicitado, verificar conclusão.")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        sys.exit(main(args.apply))
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        print("Falha segura:", type(exc).__name__)
        sys.exit(2)
