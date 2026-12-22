"""Renderiza um tema do meteorologia-3d-engine quadro a quadro.

Chrome headless (WebGL por SwiftShader, sem GPU) desenha cada quadro a partir
do tempo t; os JPEGs vão direto para o FFmpeg por pipe (sem PNG em disco).

  python tools/renderizar.py --tema alagamento --tempos out/tempos.json \
      --roteiro temas/alagamento/roteiro.yaml --saida out/video_mudo.mp4
  python tools/renderizar.py ... --amostras 3,12.5,40 --pasta out/quadros   # só stills
"""
import os, argparse, base64, functools, http.server, json, socketserver, subprocess, sys, threading, time
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[2]


def servidor():
    class Quieto(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass
    h = functools.partial(Quieto, directory=str(RAIZ))
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def chrome():
    for c in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if Path(c).exists():
            return c
    return None


def abrir(pw, porta, args):
    nav = pw.chromium.launch(executable_path=chrome(), headless=True, args=[
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist", "--disable-gpu-vsync", "--enable-webgl", "--no-sandbox",
        "--disable-dev-shm-usage"])
    pg = nav.new_page(viewport={"width": 540, "height": 960})
    pg.on("console", lambda m: m.type in ("error", "warning") and print("[js]", m.text, file=sys.stderr))
    pg.on("pageerror", lambda e: print("[js-erro]", e, file=sys.stderr))
    pg.goto(f"http://127.0.0.1:{porta}/meteorologia-3d-engine/engine/index.html" + ("?semaa" if os.environ.get("EDU3D_SEM_AA") else ""))
    pg.wait_for_function("window.M3D_PRONTO === true", timeout=60000)
    ep = RAIZ / "config/estado.yaml"
    est = yaml.safe_load(open(ep, encoding="utf-8")) if ep.exists() else {}
    rot0 = yaml.safe_load(open(args.roteiro, encoding="utf-8"))
    if args.tema == "alerta":       # o roteiro já traz a identidade certa do canal (motor compartilhado pela rede)
        est.update({k: rot0[k] for k in ("handle", "uf") if rot0.get(k)})
    est.setdefault("handle", rot0.get("handle", "previsaorj")); est.setdefault("uf", rot0.get("uf", "RJ"))
    cfg = {"tempos": json.load(open(args.tempos, encoding="utf-8")),
           "roteiro": yaml.safe_load(open(args.roteiro, encoding="utf-8")),
           "tema": args.tema, "escala": args.escala, "handle": args.handle or est.get("handle", "previsaorj"), "uf": est.get("uf", "RJ")}
    info = pg.evaluate("cfg => M3D.preparar(cfg)", cfg)
    return nav, pg, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tema", required=True)
    ap.add_argument("--tempos", required=True)
    ap.add_argument("--roteiro", required=True)
    ap.add_argument("--saida")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--handle")
    ap.add_argument("--amostras", help="tempos (s) separados por vírgula: só salva esses quadros")
    ap.add_argument("--pasta", default="quadros")
    ap.add_argument("--ini", type=float, default=0)
    ap.add_argument("--fim", type=float)
    ap.add_argument("--crf", type=int, default=19)
    ap.add_argument("--passo", type=int, default=1, help="2 = 3D \"em dois\" (texto continua a 30 fps), ~2x mais rápido")
    ap.add_argument("--escala", type=float, default=1.0, help="resolução interna do 3D (0.67 = 720x1280, ~2x mais rápido)")
    ap.add_argument("--workers", type=int, default=1, help="navegadores em paralelo (1 por núcleo livre)")
    ap.add_argument("--abertura", help="JPEG (capa) usado como imagem dos primeiros --abertura-s segundos")
    ap.add_argument("--abertura-s", type=float, default=.8)
    ap.add_argument("--capa", type=float, help="tempo (s) do quadro usado na capa")
    ap.add_argument("--capa-saida", default="CAPA.jpg")
    a = ap.parse_args()

    if a.workers > 1 and a.saida and not a.amostras and a.capa is None:
        return paralelo(a)
    srv, porta = servidor()
    t_ini = time.time()
    with sync_playwright() as pw:
        nav, pg, info = abrir(pw, porta, a)
        dur = info["duracao"]
        sons_path = Path(a.saida or a.pasta).with_name("eventos_som.json") if a.saida else Path(a.pasta) / "eventos_som.json"
        sons_path.parent.mkdir(parents=True, exist_ok=True)
        json.dump({"sons": info["sons"], "trilhos": pg.evaluate("M3D.trilhos(10)")}, open(sons_path, "w"), ensure_ascii=False)
        if a.capa is not None:
            linhas = cfg_linhas = yaml.safe_load(open(a.roteiro, encoding="utf-8")).get("titulo_capa")
            rot = yaml.safe_load(open(a.roteiro, encoding="utf-8"))
            if rot.get("capa_alerta"):      # capa própria dos alertas
                url = pg.evaluate("([t, s]) => M3D.capaAlerta(t, s)", [a.capa, rot["capa_alerta"]])
            else:
                url = pg.evaluate("([t, l, c, s]) => M3D.capa(t, l, c, s || undefined)", [a.capa, linhas, rot.get("camera_capa"), rot.get("selo_capa")])
            Path(a.capa_saida).write_bytes(base64.b64decode(url.split(",", 1)[1]))
            print(f"[capa] {a.capa_saida}", file=sys.stderr)
        elif a.amostras:
            pasta = Path(a.pasta); pasta.mkdir(parents=True, exist_ok=True)
            for s in a.amostras.split(","):
                t = float(s)
                url = pg.evaluate("t => M3D.quadro(t, .92)", t)
                (pasta / f"q_{t:06.2f}.jpg").write_bytes(base64.b64decode(url.split(",", 1)[1]))
                print(f"[still] t={t:.2f}", file=sys.stderr)
        else:
            fim = a.fim or dur
            n0, n1 = int(round(a.ini * a.fps)), int(round(fim * a.fps))
            ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(a.fps),
                                   "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(a.crf),
                                   "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.saida], stdin=subprocess.PIPE)
            capa = Path(a.abertura).read_bytes() if a.abertura else None
            for i in range(n0, n1):
                if capa and i / a.fps < a.abertura_s - 1e-6:
                    ff.stdin.write(capa); continue
                url = pg.evaluate("([t, r]) => M3D.quadro(t, .9, r)", [i / a.fps, (i % a.passo) == 0 or i == n0])
                ff.stdin.write(base64.b64decode(url.split(",", 1)[1]))
                if i % 60 == 0:
                    el = time.time() - t_ini
                    feitos = i - n0 + 1
                    print(f"[render] {i}/{n1} ({el:.0f}s, {el / feitos:.2f}s/quadro, falta ~{(n1 - i) * el / feitos / 60:.1f} min)", file=sys.stderr, flush=True)
            ff.stdin.close(); ff.wait()
            if ff.returncode:
                raise SystemExit("ffmpeg falhou")
        qa = pg.evaluate("M3D.qa()")
        qa["segundos_render"] = round(time.time() - t_ini, 1)
        print(json.dumps(qa, ensure_ascii=False), file=sys.stderr)
        destino = Path(a.saida).with_name(Path(a.saida).stem + "_qa.json") if a.saida else Path(a.pasta) / "qa_render.json"
        json.dump(qa, open(destino, "w"), ensure_ascii=False, indent=1)
        nav.close()
    srv.shutdown()


def paralelo(a):
    """Divide os quadros em partes, renderiza cada parte num navegador e junta sem recodificar."""
    tempos = json.load(open(a.tempos, encoding="utf-8"))
    dur = a.fim or tempos["duracao"]
    n = int(round(dur * a.fps))
    saida = Path(a.saida)
    cortes = [round(n * i / a.workers) / a.fps for i in range(a.workers + 1)]
    procs, partes = [], []
    t0 = time.time()
    for i in range(a.workers):
        parte = saida.with_name(f"{saida.stem}_parte{i}.mp4"); partes.append(parte)
        cmd = [sys.executable, __file__, "--tema", a.tema, "--tempos", a.tempos, "--roteiro", a.roteiro,
               "--saida", str(parte), "--fps", str(a.fps), "--ini", str(cortes[i]), "--fim", str(cortes[i + 1]), "--crf", str(a.crf), "--escala", str(a.escala), "--passo", str(a.passo)]
        if a.abertura:
            cmd += ["--abertura", a.abertura, "--abertura-s", str(a.abertura_s)]
        if a.handle:
            cmd += ["--handle", a.handle]
        procs.append(subprocess.Popen(cmd))
    if any(p.wait() for p in procs):
        raise SystemExit("uma das partes falhou")
    lista = saida.with_name("partes.txt")
    lista.write_text("".join(f"file '{p.resolve()}'\n" for p in partes))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy",
                    "-movflags", "+faststart", str(saida)], check=True)
    qs = [json.load(open(p.with_name(p.stem + "_qa.json"))) for p in partes]
    qa = {"quadros": sum(q["quadros"] for q in qs), "folga_min_m": min(q["folga_min_m"] for q in qs),
          "correcoes_anticolisao": sum(q["correcoes_anticolisao"] for q in qs),
          "quadros_com_contato": sum(q["quadros_com_contato"] for q in qs),
          "piores": sum((q["piores"] for q in qs), [])[:20], "ms_mediana": qs[0]["ms_mediana"],
          "workers": a.workers, "segundos_render": round(time.time() - t0, 1)}
    json.dump(qa, open(saida.with_name(saida.stem + "_qa.json"), "w"), ensure_ascii=False, indent=1)
    print(f"[render] {a.workers} partes em {time.time() - t0:.0f}s -> {saida}", file=sys.stderr)
    for p in partes:
        p.unlink(missing_ok=True); p.with_name(p.stem + "_qa.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
