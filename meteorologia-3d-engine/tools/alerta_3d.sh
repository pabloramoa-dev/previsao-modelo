#!/usr/bin/env bash
# Versão 3D do Reel de ALERTA (qualquer canal). Roda DEPOIS do vídeo normal
# ficar pronto: se o 3D terminar dentro do limite e passar na conferência, ele
# substitui REEL.mp4, CAPA.jpg e capa_ms.txt na pasta do alerta; senão nada
# muda e sai o vídeo normal. Nunca derruba o workflow (sempre termina com 0).
#
# uso: alerta_3d.sh ROTEIRO.yaml PASTA_DO_REEL [CONSULTA.json]
# ambiente: EDU3D_CENARIO (padrão cidade-rio), ALERTA_3D_LIMITE_S (padrão 1800)
set -u
ROTEIRO="$1"; PASTA="$2"; CONSULTA="${3:-}"
LIMITE="${ALERTA_3D_LIMITE_S:-1800}"
OUT="$PASTA/edu3d"; rm -rf "$OUT"
EXTRA=(); [ -n "$CONSULTA" ] && [ -f "$CONSULTA" ] && EXTRA=(--consulta "$CONSULTA")
echo "[alerta-3d] limite ${LIMITE}s"
if ! timeout "$LIMITE" python meteorologia-3d-engine/tools/produzir.py --comunicado "$ROTEIRO" \
     --cenario "${EDU3D_CENARIO:-cidade-rio}" --saida "$OUT" --workers 4 --escala 0.67 --modelo "${ALERTA_3D_MODELO:-2}" "${EXTRA[@]}"; then
  echo "[alerta-3d] não ficou pronto ou falhou: fica o vídeo normal"; exit 0
fi
if python3 -c "import json,sys; sys.exit(0 if json.load(open('$OUT/conferencia.json')).get('ok') else 1)" \
   && python scripts/qa_video.py "$OUT/VIDEO.mp4" >/dev/null 2>&1; then
  for f in REEL.mp4 CAPA.jpg capa_ms.txt; do [ -f "$PASTA/$f" ] && mv "$PASTA/$f" "$PASTA/${f%.*}_normal.${f##*.}"; done
  cp "$OUT/VIDEO.mp4" "$PASTA/REEL.mp4"; cp "$OUT/CAPA.jpg" "$PASTA/CAPA.jpg"; cp "$OUT/capa_ms.txt" "$PASTA/capa_ms.txt"
  echo "usado=3d" > "$PASTA/versao_reel.txt"
  echo "[alerta-3d] OK: o alerta sai em 3D"
else
  echo "[alerta-3d] reprovado na conferência: fica o vídeo normal"
fi
exit 0
