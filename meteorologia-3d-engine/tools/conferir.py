"""Conferência automática do vídeo final (sincronia e integridade).

- duração do vídeo x duração do áudio (diferença < 1 quadro);
- cada fala do roteiro começa onde a voz realmente começa (energia do áudio);
- folha de contato com um quadro do meio de cada fala, para revisão visual.

  python tools/conferir.py --video out/VIDEO.mp4 --tempos out/tempos.json --narracao out/narracao.wav --saida out/
"""
import argparse, json, subprocess
from pathlib import Path

import numpy as np
import soundfile as sf


def probe(p):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)],
                                  capture_output=True, text=True, check=True).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next(s for s in j["streams"] if s["codec_type"] == "audio")
    return float(v["duration"]), float(a["duration"]), v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--tempos", required=True)
    ap.add_argument("--narracao", required=True)
    ap.add_argument("--saida", required=True)
    a = ap.parse_args()
    out = Path(a.saida)
    tempos = json.load(open(a.tempos, encoding="utf-8"))
    fps = tempos["fps"]
    dv, da, v = probe(a.video)
    rel = {"video_s": round(dv, 3), "audio_s": round(da, 3), "dif_av_ms": round(abs(dv - da) * 1000, 1),
           "resolucao": f'{v["width"]}x{v["height"]}', "fps": v["r_frame_rate"]}

    voz, sr = sf.read(a.narracao, dtype="float32")
    hop = int(sr * .01)
    env = np.array([np.sqrt(np.mean(voz[i:i + hop] ** 2)) for i in range(0, len(voz) - hop, hop)])
    lim = env.max() * .05
    erros = []
    for c in tempos["cenas"]:
        for f in c["falas"]:
            i = int(f["t0"] * 100)
            jan = env[max(0, i - 15): i + 15]
            on = np.argmax(jan > lim) if (jan > lim).any() else None
            desvio = None if on is None else (on - min(15, i)) * 10
            if desvio is None or abs(desvio) > 80:
                erros.append({"fala": f["texto"][:40], "desvio_ms": desvio})
    rel["falas"] = sum(len(c["falas"]) for c in tempos["cenas"])
    rel["falas_fora_de_sincronia"] = erros

    # quadros do meio de cada fala -> folha de contato
    pasta = out / "conferencia"; pasta.mkdir(parents=True, exist_ok=True)
    ts = [(f["t0"] + f["t1"]) / 2 for c in tempos["cenas"] for f in c["falas"]]
    for k, t in enumerate(ts):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", a.video, "-frames:v", "1",
                        "-vf", "scale=270:480", str(pasta / f"f{k:02d}.jpg")], check=True)
    cols = 7
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-pattern_type", "glob", "-i", str(pasta / "f*.jpg"),
                    "-vf", f"tile={cols}x{int(np.ceil(len(ts) / cols))}", "-frames:v", "1", str(out / "FOLHA_CONTATO.jpg")], check=True)
    rel["ok"] = rel["dif_av_ms"] <= 1000 / fps + 1 and not erros and rel["resolucao"] == "1080x1920"
    json.dump(rel, open(out / "conferencia.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(rel, ensure_ascii=False))
    if not rel["ok"]:
        raise SystemExit("conferência reprovada")


if __name__ == "__main__":
    main()
