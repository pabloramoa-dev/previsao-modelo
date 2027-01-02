"""Produção completa de um vídeo educativo 3D (um comando).

  python meteorologia-3d-engine/tools/produzir.py --tema alagamento --saida output/edu3d
  python meteorologia-3d-engine/tools/produzir.py --tema alagamento --roteiro meu.yaml --personagem bira --workers 3

Etapas: narração Kokoro -> render 3D quadro a quadro -> mixagem -> MP4 final
(loudnorm -14 LUFS) -> capa -> legenda da publicação -> conferência (QA).
Nada é publicado: o resultado fica na pasta de saída.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

import yaml

MOTOR = Path(__file__).resolve().parents[1]
RAIZ = MOTOR.parent


def rodar(cmd, **kw):
    print("$", " ".join(map(str, cmd)), file=sys.stderr, flush=True)
    subprocess.run(list(map(str, cmd)), check=True, **kw)


def volume_final(wav, alvo=-14.0):
    """Ganho medido + limitador: chega aos -14 LUFS de verdade (o loudnorm de uma passada parava em -15,8)."""
    def medir(f):
        t = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", f + "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
        return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", t)[-1])
    g, lim = alvo - medir(""), "alimiter=limit=0.80:attack=4:release=60:level=disabled"
    for _ in range(3):                       # o limitador tira um pouco: corrige e mede de novo
        g += alvo - medir(f"volume={g:.2f}dB,{lim},")
    return f"volume={g:.2f}dB,{lim}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tema", default="alagamento")
    ap.add_argument("--roteiro", help="YAML do roteiro (padrão: temas/<tema>/roteiro.yaml)")
    ap.add_argument("--comunicado", help="roteiro do Comunicado em dupla (alerta/radar/evento): vira o tema 'alerta' em 3D")
    ap.add_argument("--consulta", help="consulta.json do plantão (lista de cidades), opcional")
    ap.add_argument("--ignorar-validade", action="store_true")
    ap.add_argument("--personagem", help="bira | bia (sobrescreve o roteiro)")
    ap.add_argument("--cenario", help="cenário (sobrescreve o roteiro)")
    ap.add_argument("--saida", default=str(RAIZ / "output/edu3d"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--escala", type=float, default=1.0)
    ap.add_argument("--passo", type=int, default=None, help="2 = 3D em dois; padrão: 2 quando --escala < 1")
    ap.add_argument("--auto", action="store_true", help="roteiro longo: cenário mais leve para caber no tempo do Actions (textos seguem nítidos)")
    ap.add_argument("--modelo", type=int, default=1, help="alerta: 2 = cenas guiadas pela fala")
    a = ap.parse_args()

    out = Path(a.saida); out.mkdir(parents=True, exist_ok=True)
    # Modo rápido (Actions, sem GPU): com escala < 1 o 3D anda "em dois" e sem
    # antisserrilhado — ~3x mais rápido; legendas e placas seguem a 30 fps e nítidas.
    if a.passo is None:
        a.passo = 2 if a.escala < 1 else 1
    if a.escala < 1:
        os.environ.setdefault("EDU3D_SEM_AA", "1")
    if a.comunicado:     # alerta/comunicado em dupla da rede -> roteiro 3D
        cmd = [sys.executable, MOTOR / "tools/de_comunicado.py", a.comunicado, "--saida", out / "roteiro_3d.yaml",
               "--cenario", a.cenario or "cidade-rio"]
        if a.consulta: cmd += ["--consulta", a.consulta]
        if a.ignorar_validade: cmd += ["--ignorar-validade"]
        if a.modelo != 1: cmd += ["--modelo", a.modelo]
        rodar(cmd)
        a.tema, a.roteiro, a.cenario = "alerta", str(out / "roteiro_3d.yaml"), None
    rot_path = Path(a.roteiro or MOTOR / f"temas/{a.tema}/roteiro.yaml")
    rot = yaml.safe_load(open(rot_path, encoding="utf-8"))
    if a.personagem or a.cenario:
        rot["personagem"] = a.personagem or rot.get("personagem", "bira")
        rot["cenario"] = a.cenario or rot.get("cenario")
        rot_path = out / "roteiro_usado.yaml"
        yaml.safe_dump(rot, open(rot_path, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    elif Path(rot_path).resolve() != (out / "roteiro_usado.yaml").resolve():
        shutil.copy(rot_path, out / "roteiro_usado.yaml")
    tempos = {}
    t0 = time.time()
    tool = lambda n: MOTOR / "tools" / n

    rodar([sys.executable, tool("narrar.py"), rot_path, "--saida", out, "--fps", a.fps]
          + (["--inicio", "0.95", "--final", "1.5"] if rot.get("modelo") == 2 else ["--inicio", "1.0"] if a.tema == "alerta" else [])); tempos["narracao_s"] = round(time.time() - t0, 1)
    dur = json.load(open(out / "tempos.json"))["duracao"]
    if a.auto and a.escala < 1 and dur > (40 if rot.get("modelo") == 2 else 30):      # ~24 s de render por segundo de vídeo no Actions
        a.escala, a.passo = .5, (3 if dur > 45 else 2)
        print(f"[auto] {dur:.0f}s de vídeo: escala {a.escala}, passo {a.passo}", file=sys.stderr)
    t1 = time.time()
    if "tempo_capa" in rot:
        t_capa = rot["tempo_capa"]
    else:   # meio da penúltima fala (a apresentadora de frente, explicando)
        fl = [f for c in json.load(open(out / "tempos.json"))["cenas"] for f in c["falas"]]
        alvo = fl[-2] if len(fl) > 1 else fl[0]
        t_capa = round((alvo["t0"] + alvo["t1"]) / 2, 2)
    (out / "capa_ms.txt").write_text(str(int(t_capa * 1000)))
    rodar([sys.executable, tool("renderizar.py"), "--tema", a.tema, "--tempos", out / "tempos.json", "--roteiro", rot_path,
           "--capa", str(t_capa), "--capa-saida", out / "CAPA.jpg", "--pasta", out / "capa_tmp"])
    rodar([sys.executable, tool("renderizar.py"), "--tema", a.tema, "--tempos", out / "tempos.json", "--roteiro", rot_path,
           "--saida", out / "video_mudo.mp4", "--fps", a.fps, "--workers", a.workers, "--escala", a.escala, "--passo", a.passo]
          + (["--abertura", out / "CAPA.jpg"] if rot.get("capa_alerta") else [])); tempos["render_s"] = round(time.time() - t1, 1)
    sem_trilha = a.tema == "alerta" and not rot.get("trilha")     # alerta sem música, como no 2D
    rodar([sys.executable, tool("mixar.py"), "--narracao", out / "narracao.wav", "--eventos", out / "eventos_som.json", "--saida", out / "mix.wav"]
          + (["--trilha-db", "-120"] if sem_trilha else []))
    rodar(["ffmpeg", "-y", "-loglevel", "error", "-i", out / "video_mudo.mp4", "-i", out / "mix.wav",
           "-af", volume_final(out / "mix.wav") if rot.get("modelo") == 2 else "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-shortest", "-movflags", "+faststart", out / "VIDEO.mp4"])
    leg = MOTOR / f"temas/{a.tema}/legenda.txt"
    if leg.exists():
        shutil.copy(leg, out / "LEGENDA.txt")
    rodar([sys.executable, tool("conferir.py"), "--video", out / "VIDEO.mp4", "--tempos", out / "tempos.json",
           "--narracao", out / "narracao.wav", "--saida", out])
    env = dict(os.environ, QA_DUR_MIN=os.environ.get("QA_DUR_MIN", "10"), QA_DUR_MAX="125")
    rodar([sys.executable, RAIZ / "scripts/qa_video.py", out / "VIDEO.mp4"], env=env)
    tempos["total_s"] = round(time.time() - t0, 1)
    qa = json.load(open(out / "video_mudo_qa.json")) if (out / "video_mudo_qa.json").exists() else {}
    json.dump({"tempos": tempos, "render": qa}, open(out / "RELATORIO.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(tempos), file=sys.stderr)


if __name__ == "__main__":
    main()
