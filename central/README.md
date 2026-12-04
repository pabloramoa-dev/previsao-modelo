# Central de Atendimento da Rede de Previsão do Tempo

Serviço único no Render (`pablo-guru-direct`, Starter 512 MB, disco 1 GB em `/var/data`)
que atende comentários e Direct de todos os perfis de previsão, com isolamento por perfil.

## Render

- Repositório: `pabloramoa-dev/previsao-modelo`, branch `central-atendimento`
- Build: `pip install -r central/requirements.txt`
- Start: `gunicorn 'central.app:create_app()' --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 60 --access-logfile /dev/null`
- Health check: `/health`
- Disco: `/var/data` (a central usa só `/var/data/rede/`; o banco antigo do Pablo Guru fica intocado)

### Variáveis
| Variável | Para quê |
|---|---|
| `DATA_DIR` | `/var/data/rede` |
| `PERFIS_ATIVOS` | perfis ligados, separados por vírgula (ex.: `previsaosulflu`) |
| `IG_<PERFIL>_TOKEN` | token do Instagram do perfil (secreto) |
| `IG_<PERFIL>_APP_SECRET` | chave secreta do app da Meta do perfil (secreto) |
| `IG_<PERFIL>_VERIFY_TOKEN` | verify token do webhook (secreto) |
| `IG_<PERFIL>_ID` / `IG_<PERFIL>_PAGE_ID` | só para perfis com login do Facebook (`api: facebook`) |
| `MET_USER_AGENT` | identificação exigida pela MET Norway |
| `ENVIO_REAL` | `false` = processa tudo mas não envia nada à Meta (modo ensaio) |
| `SIMULAR_ENABLED` | `/simular` para testar respostas sem enviar |

Webhook de cada perfil: `https://pablo-guru-direct.onrender.com/webhook/<perfil>`

## Endpoints
- `/ping` e `/health` — vida do serviço
- `/status` — fila, entregas, falhas, fontes, tokens, disco, RAM, GitHub Actions (sem dados pessoais)
- `/simular?perfil=previsaosulflu&texto=Resende` — mostra a resposta sem enviar

## Garantias
- Assinatura `X-Hub-Signature-256` obrigatória; sem `APP_SECRET` o webhook recusa (503).
- Evento gravado no disco antes do 200 → nada se perde em reinício.
- Deduplicação por (perfil, tipo, id). Perguntas feitas nos comentários recebem a previsão
  como resposta pública. Perguntas enviadas pelo Direct recebem a previsão no Direct.
  Envios com resultado desconhecido são reconciliados quando possível.
- Repetição progressiva: 30 s, 2 min, 10 min, 30 min, 1 h, 3 h. Token inválido (190) segura a
  fila por 6 h em vez de descartar.
- Previsão: Open-Meteo → MET Norway → cache de até 6 h (informando a hora real). Alertas:
  INMET + Defesa Civil (IDAP), por código IBGE. Sem alerta: "nenhum aviso localizado", nunca
  "sem risco".
- LGPD: texto apagado após processar; ids de pessoas só enquanto há envio pendente;
  contexto (24 h) e limites com hash e sal; eventos 30 dias; métricas agregadas 180 dias.

## Reversão
1. Variável `ENVIO_REAL=false` → para de responder na hora (sem deploy de código).
2. No Render, Settings → voltar Repository para `pabloramoa-dev/pablo-guru`, branch `main`,
   build `pip install -r direct_guru/requirements.txt`, start
   `gunicorn 'direct_guru.server:create_app()' --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 60 --access-logfile /dev/null`.
   As variáveis antigas do Pablo Guru foram mantidas e o banco `/var/data/direct.sqlite` não é tocado.
3. Webhook do Sul Fluminense na Meta: voltar a URL para `https://previsaosulflu-dm.onrender.com/webhook`.

## Testes
`python -m pytest central/tests` (16 testes) e `python central/tests/carga.py` (100/500/1000 pedidos).
