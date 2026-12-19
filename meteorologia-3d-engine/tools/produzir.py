"""Produção completa de um vídeo educativo 3D (um comando).

  python meteorologia-3d-engine/tools/produzir.py --tema alagamento --saida output/edu3d
  python meteorologia-3d-engine/tools/produzir.py --tema alagamento --roteiro meu.yaml --personagem bira --workers 3

Etapas: narração Kokoro -> render 3D quadro a quadro -> mixagem -> MP4 final
(loudnorm -14 LUFS) -> capa -> legenda da publicação -> conferência (QA).
Nada é publicado: o resultado fica na pasta de saída.
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

import yaml

MOTOR = Path(__file__).resolve().parents[1]
RAIZ = MOTOR.parent


def rodar(cmd, **kw):
    print("$", " ".join(map(str, cmd)), file=sys.stderr, flush=True)
    subprocess.run(list(map(str, cmd)), check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tema", default="alagamento")
    ap.add_argument("--roteiro", help="YAML do roteiro (padrão: temas/<tema>/roteiro.yaml)")
    ap.add_argument("--personagem", help="bira | bia (sobrescreve o roteiro)")
    ap.add_argument("--cenario", help="cenário (sobrescreve o roteiro)")
    ap.add_argument("--saida", default=str(RAIZ / "output/edu3d"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--escala", type=float, default=1.0)
    a = ap.parse_args()

    out = Path(a.saida); out.mkdir(parents=True, exist_ok=True)
    rot_path = Path(a.roteiro or MOTOR / f"temas/{a.tema}/roteiro.yaml")
    rot = yaml.safe_load(open(rot_path, encoding="utf-8"))
    if a.personagem or a.cenario:
        rot["personagem"] = a.personagem or rot.get("personagem", "bira")
        rot["cenario"] = a.cenario or rot.get("cenario")
        rot_path = out / "roteiro_usado.yaml"
        yaml.safe_dump(rot, open(rot_path, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    else:
        shutil.copy(rot_path, out / "roteiro_usado.yaml")
    tempos = {}
    t0 = time.time()
    tool = lambda n: MOTOR / "tools" / n

    rodar([sys.executable, tool("narrar.py"), rot_path, "--saida", out, "--fps", a.fps]); tempos["narracao_s"] = round(time.time() - t0, 1)
    t1 = time.time()
    rodar([sys.executable, tool("renderizar.py"), "--tema", a.tema, "--tempos", out / "tempos.json", "--roteiro", rot_path,
           "--saida", out / "video_mudo.mp4", "--fps", a.fps, "--workers", a.workers, "--escala", a.escala]); tempos["render_s"] = round(time.time() - t1, 1)
    rodar([sys.executable, tool("mixar.py"), "--narracao", out / "narracao.wav", "--eventos", out / "eventos_som.json", "--saida", out / "mix.wav"])
    rodar(["ffmpeg", "-y", "-loglevel", "error", "-i", out / "video_mudo.mp4", "-i", out / "mix.wav",
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-shortest", "-movflags", "+faststart", out / "VIDEO.mp4"])
    rodar([sys.executable, tool("renderizar.py"), "--tema", a.tema, "--tempos", out / "tempos.json", "--roteiro", rot_path,
           "--capa", str(rot.get("tempo_capa", 10)), "--capa-saida", out / "CAPA.jpg", "--pasta", out / "capa_tmp"])
    leg = MOTOR / f"temas/{a.tema}/legenda.txt"
    if leg.exists():
        shutil.copy(leg, out / "LEGENDA.txt")
    rodar([sys.executable, tool("conferir.py"), "--video", out / "VIDEO.mp4", "--tempos", out / "tempos.json",
           "--narracao", out / "narracao.wav", "--saida", out])
    env = dict(os.environ, QA_DUR_MIN="20", QA_DUR_MAX="125")
    rodar([sys.executable, RAIZ / "scripts/qa_video.py", out / "VIDEO.mp4"], env=env)
    tempos["total_s"] = round(time.time() - t0, 1)
    qa = json.load(open(out / "video_mudo_qa.json")) if (out / "video_mudo_qa.json").exists() else {}
    json.dump({"tempos": tempos, "render": qa}, open(out / "RELATORIO.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(tempos), file=sys.stderr)


if __name__ == "__main__":
    main()
