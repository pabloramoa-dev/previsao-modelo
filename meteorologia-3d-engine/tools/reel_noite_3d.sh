#!/usr/bin/env bash
# Versão 3D do Reel das 18h (teste). Roda DEPOIS do vídeo normal ficar pronto:
# se o 3D terminar e passar na conferência antes do horário, ele substitui
# output/REEL.mp4 e a capa; se falhar ou não der tempo, nada muda e sai o
# vídeo normal. Este script nunca derruba o turno (sempre termina com 0).
#
# uso: reel_noite_3d.sh FORMATO PERSONAGEM ALVO(HH:MM)
# ambiente: EDU3D_LOCAL, EDU3D_CENARIO, EDU3D_HANDLE, EDU3D_TITULO, TZ_CANAL
set -u
FORMATO="$1"; PERSONAGEM="$2"; ALVO="$3"
TZ_CANAL="${TZ_CANAL:-America/Sao_Paulo}"
LIMITE=$(python3 - "$ALVO" "$TZ_CANAL" <<'PY'
import sys, datetime as dt, zoneinfo
h, m = map(int, sys.argv[1].split(":")); tz = zoneinfo.ZoneInfo(sys.argv[2])
agora = dt.datetime.now(tz); alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
print(max(0, int((alvo - agora).total_seconds()) - 90))   # 1,5 min de folga para publicar
PY
)
echo "[3d] tempo disponível: ${LIMITE}s"
if [ "${LIMITE}" -lt 600 ]; then echo "[3d] sem tempo para o 3D hoje: fica o vídeo normal"; exit 0; fi
rm -rf output/edu3d && mkdir -p output/edu3d
if ! timeout "${LIMITE}" bash -c '
  set -e
  python meteorologia-3d-engine/temas/previsao-amanha/gerar_roteiro.py \
    --snapshot output/snapshot.json --saida output/edu3d/roteiro.yaml \
    --formato "'"$FORMATO"'" --personagem "'"$PERSONAGEM"'" \
    --local "${EDU3D_LOCAL}" --cenario "${EDU3D_CENARIO}" --handle "${EDU3D_HANDLE}" --titulo "${EDU3D_TITULO}"
  python meteorologia-3d-engine/tools/produzir.py --tema previsao-amanha \
    --roteiro output/edu3d/roteiro.yaml --saida output/edu3d --workers 4 --escala 0.67
'; then
  echo "[3d] não ficou pronto ou falhou: fica o vídeo normal"; exit 0
fi
if python3 -c "import json,sys; sys.exit(0 if json.load(open('output/edu3d/conferencia.json')).get('ok') else 1)" \
   && python scripts/qa_video.py output/edu3d/VIDEO.mp4 >/dev/null 2>&1; then
  mv output/REEL.mp4 output/REEL_normal.mp4
  [ -f output/CAPA.jpg ] && mv output/CAPA.jpg output/CAPA_normal.jpg
  [ -f output/capa_ms.txt ] && mv output/capa_ms.txt output/capa_ms_normal.txt
  cp output/edu3d/VIDEO.mp4 output/REEL.mp4
  cp output/edu3d/CAPA.jpg output/CAPA.jpg
  cp output/edu3d/capa_ms.txt output/capa_ms.txt
  echo "usado=3d" > output/versao_reel.txt
  echo "[3d] OK: o Reel das 18h sai em 3D"
else
  echo "[3d] reprovado na conferência: fica o vídeo normal"
fi
exit 0
