#!/usr/bin/env bash
# Alerta 3D para qualquer canal (chamado por .github/actions/alerta-3d).
# Nunca derruba o workflow do canal: qualquer problema vira usado=normal.
set -u
MOTOR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; REDE="$(dirname "$MOTOR")"
BASE="${GITHUB_WORKSPACE:-$PWD}"; SAIDA="${GITHUB_OUTPUT:-/dev/stdout}"; RESUMO="${GITHUB_STEP_SUMMARY:-/dev/null}"
abs() { case "$1" in /*|"") echo "$1";; *) echo "$BASE/$1";; esac; }
normal() { echo "::warning::Alerta 3D não usado ($1): sai o vídeo normal"; echo "usado=normal" >> "$SAIDA"; echo "### Versão do alerta: normal ($1)" >> "$RESUMO"; exit 0; }
ROTEIRO="$(abs "$ROTEIRO")"; VIDEO="$(abs "$VIDEO")"; CAPA="$(abs "$CAPA")"; CONSULTA="$(abs "${CONSULTA:-}")"
[ "${LIGADO:-sim}" = "nao" ] && normal "desligado"
[ -s "$ROTEIRO" ] || normal "sem roteiro"

preparar() {
  set -e
  command -v ffmpeg >/dev/null && command -v espeak-ng >/dev/null || for i in 1 2 3; do   # o apt do GitHub às vezes trava
    sudo timeout -k 10 240 bash -c "apt-get update -q && apt-get install -y -q ffmpeg espeak-ng" && break; done
  # ambiente isolado: não mexe nas bibliotecas do canal
  python3 -m venv "$AMB"; "$AMB/bin/pip" install -q -r "$REDE/requirements/edu3d.txt" -r "$REDE/requirements/test.txt" -r "$REDE/requirements/comunicado.txt"
  [ -x /usr/bin/google-chrome ] || "$AMB/bin/python" -m playwright install --with-deps chromium
  (cd "$MOTOR" && npm ci --no-audit --no-fund)
}
AMB="${ALERTA_3D_AMB:-$(mktemp -d)/venv}"
[ -x "$AMB/bin/python" ] && [ -d "$MOTOR/node_modules" ] || (export -f preparar 2>/dev/null; export AMB REDE MOTOR; timeout -k 10 1000 bash -c preparar) || normal "falha ao preparar o motor"
PY="$AMB/bin/python"; OUT="$(mktemp -d)"
unset PYTHONPATH

# identidade do canal: a do radar, a do próprio repositório ou a de scripts/rede/identidades.
# Campos que o vídeo não usa e o canal não tem (ex.: hashtags) recebem o padrão da rede.
if [ -n "${PREVISAO_CONFIG_DIR:-}" ]; then EST="$PREVISAO_CONFIG_DIR/estado.yaml"
elif [ -f "$BASE/config/estado.yaml" ]; then EST="$BASE/config/estado.yaml"
else EST="$REDE/scripts/rede/identidades/$CANAL/estado.yaml"; fi
[ -f "$EST" ] || normal "canal $CANAL sem identidade"
ID="$(mktemp -d)"; cp "$REDE"/config/*.y*ml "$ID/"
"$PY" - "$EST" "$REDE/config/estado.yaml" "$ID/estado.yaml" <<'PYID' || normal "identidade do canal incompleta"
import sys, yaml
canal, base = (yaml.safe_load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
faltam = [k for k in ("uf", "nome", "curto", "handle", "marca", "marca_falada") if not canal.get(k)]
if faltam: sys.exit(f"faltam na identidade: {faltam}")      # nunca herdar o nome ou o @ de outro canal
for k, v in base.items():
    if not canal.get(k): canal[k] = v
    elif isinstance(v, dict) and isinstance(canal[k], dict):
        for kk, vv in v.items(): canal[k].setdefault(kk, vv)
for k in ("titulos", "hashtags", "legenda"):
    for kk, vv in base.get(k, {}).items():
        if not canal[k].get(kk): canal[k][kk] = vv
yaml.safe_dump(canal, open(sys.argv[3], "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
PYID
export PREVISAO_CONFIG_DIR="$ID"
cd "$REDE"
case "$ROTEIRO" in *.json) "$PY" "$MOTOR/tools/de_beats.py" "$ROTEIRO" --saida "$OUT/roteiro.yaml" || normal "roteiro não convertido"; ROTEIRO="$OUT/roteiro.yaml";; esac
EXTRA=(--modelo "${MODELO:-2}"); [ -n "$CONSULTA" ] && [ -f "$CONSULTA" ] && EXTRA+=(--consulta "$CONSULTA")
[ "${IGNORAR_VALIDADE:-false}" = "true" ] && EXTRA+=(--ignorar-validade)
QA_DUR_MIN=10 QA_DUR_MAX=125 timeout "${LIMITE_S:-1500}" "$PY" "$MOTOR/tools/produzir.py" --comunicado "$ROTEIRO" --cenario "${CENARIO:-cidade-rio}" \
  --saida "$OUT/v" --workers "${ALERTA_3D_WORKERS:-4}" --escala 0.67 --auto "${EXTRA[@]}" || normal "render falhou ou passou de ${LIMITE_S:-1500}s"
"$PY" -c "import json,sys; sys.exit(0 if json.load(open('$OUT/v/conferencia.json')).get('ok') else 1)" || normal "reprovado na conferência"
[ -s "$OUT/v/VIDEO.mp4" ] && [ -s "$OUT/v/CAPA.jpg" ] && [ -s "$OUT/v/capa_ms.txt" ] || normal "arquivos incompletos"
mkdir -p "$(dirname "$VIDEO")" "$(dirname "$CAPA")"
cp "$OUT/v/VIDEO.mp4" "$VIDEO"; cp "$OUT/v/CAPA.jpg" "$CAPA"; cp "$OUT/v/capa_ms.txt" "$(dirname "$CAPA")/capa_ms.txt"
# a legenda do canal manda; esta só entra se ele ainda não gravou a dele
[ -s "$(dirname "$VIDEO")/LEGENDA.txt" ] || cp "$OUT/v/LEGENDA.txt" "$(dirname "$VIDEO")/LEGENDA.txt"
echo "usado=3d" >> "$SAIDA"; echo "### Versão do alerta: 3D com capa de alerta" >> "$RESUMO"
