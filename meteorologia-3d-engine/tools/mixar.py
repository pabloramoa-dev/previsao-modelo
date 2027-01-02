"""Mixagem do áudio: narração + chuva + água + trovões + efeitos + trilha.

Tudo gratuito: chuva, correnteza e trovões são sintetizados aqui (ruído
filtrado, determinístico); os efeitos curtos vêm do kit CC0 que o repositório
já usa (hyperframes/assets/dupla/sfx) e a trilha é a mesma dos comunicados.
A trilha "abaixa" sozinha quando o Bira fala (ducking).

  python tools/mixar.py --narracao out/narracao.wav --eventos out/eventos_som.json --saida out/mix.wav
"""
import argparse, json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

RAIZ = Path(__file__).resolve().parents[2]
SFX = RAIZ / "hyperframes/assets/dupla/sfx"
TRILHA = RAIZ / "hyperframes/assets/dupla/trilha_komiku_sunset_on_the_beach.ogg"
SR = 44100


def ler(p):
    try:
        a, sr = sf.read(str(p), dtype="float32", always_2d=True)
    except Exception:   # ogg/opus etc.: decodifica com o FFmpeg
        import subprocess, io
        wav = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(p), "-ac", "1", "-ar", str(SR), "-f", "wav", "-"],
                             capture_output=True, check=True).stdout
        a, sr = sf.read(io.BytesIO(wav), dtype="float32", always_2d=True)
    a = a.mean(axis=1)
    if sr != SR:
        a = signal.resample_poly(a, SR, sr).astype(np.float32)
    return a


def banda(x, lo, hi, ordem=2):
    sos = signal.butter(ordem, [lo, hi], btype="band", fs=SR, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def passa_baixa(x, f, ordem=2):
    return signal.sosfilt(signal.butter(ordem, f, btype="low", fs=SR, output="sos"), x).astype(np.float32)


def curva(valores, fps, n):
    t = np.arange(n) / SR
    tv = np.arange(len(valores)) / fps
    return np.interp(t, tv, valores).astype(np.float32)


def chuva(n, rng):
    base = banda(rng.standard_normal(n).astype(np.float32), 500, 9000) * .5
    # gotas: estalos curtos aleatórios
    gotas = np.zeros(n, np.float32)
    idx = rng.integers(0, n, n // 900)
    gotas[idx] = rng.uniform(.3, 1, len(idx))
    gotas = banda(gotas, 1500, 7000) * 1.4
    corpo = passa_baixa(rng.standard_normal(n).astype(np.float32), 400) * .35
    return base + gotas + corpo


def correnteza(n, rng):
    x = banda(rng.standard_normal(n).astype(np.float32), 120, 900, 3)
    t = np.arange(n) / SR
    mod = .6 + .4 * np.sin(2 * np.pi * .7 * t) * np.sin(2 * np.pi * 1.9 * t + 1)
    return x * mod.astype(np.float32) * 2.2


def trovao(rng, dur=4.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ronco = passa_baixa(np.cumsum(rng.standard_normal(n)).astype(np.float32), 180)
    ronco /= np.abs(ronco).max() + 1e-6
    env = (1 - np.exp(-t * 18)) * np.exp(-t * 1.1) * (1 + .5 * np.sin(2 * np.pi * 1.3 * t) ** 2)
    estalo = banda(rng.standard_normal(n).astype(np.float32), 800, 6000) * np.exp(-t * 14).astype(np.float32) * .35
    return (ronco * env.astype(np.float32) + estalo) * .9


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--narracao", required=True)
    ap.add_argument("--eventos", required=True)
    ap.add_argument("--saida", required=True)
    ap.add_argument("--trilha-db", type=float, default=-11)
    a = ap.parse_args()

    rng = np.random.default_rng(42)
    voz = ler(a.narracao)
    n = len(voz)
    ev = json.load(open(a.eventos, encoding="utf-8"))
    mix = np.zeros(n, np.float32)

    # ambiências contínuas guiadas pela animação (amostradas a 10 Hz)
    ch = curva(ev["trilhos"]["chuva"], 10, n)
    ag = curva(ev["trilhos"]["agua"], 10, n)
    mix += chuva(n, rng) * (ch ** 1.3) * .03
    mix += correnteza(n, rng) * ag * .03

    if ev["trilhos"].get("vento"):         # só o alerta modelo 2 manda estas duas
        tt = np.arange(n) / SR
        mix += banda(rng.standard_normal(n).astype(np.float32), 180, 900, 2) * (.7 + .3 * np.sin(2 * np.pi * .8 * tt)).astype(np.float32) * curva(ev["trilhos"]["vento"], 10, n) * .11
    if ev["trilhos"].get("granizo"):
        bat = np.zeros(n, np.float32); ii = rng.integers(0, n, n // 1500); bat[ii] = rng.uniform(.3, 1, len(ii))
        lata = signal.lfilter([1], [1, -1.86, .9], banda(bat, 900, 5000)).astype(np.float32)
        mix += lata / (np.abs(lata).max() + 1e-6) * curva(ev["trilhos"]["granizo"], 10, n) * .22

    # efeitos pontuais
    cache = {}
    for e in ev["sons"]:
        nome = e["som"]
        if nome == "trovao":
            s = trovao(rng) * .3
        else:
            if nome not in cache:
                arq = SFX / f"{nome}.flac"
                cache[nome] = ler(arq) if arq.exists() else np.zeros(1, np.float32)
            s = cache[nome]
        i = max(0, int(e["t"] * SR))
        j = min(n, i + len(s))
        if j > i:
            mix[i:j] += s[: j - i] * float(e.get("vol", .5))

    # trilha com ducking pela voz
    if TRILHA.exists():
        tr = ler(TRILHA)
        tr = np.tile(tr, int(np.ceil(n / len(tr))) + 1)[:n]
        env = np.abs(voz)
        env = signal.sosfilt(signal.butter(1, 4, btype="low", fs=SR, output="sos"), env)
        env = env / (env.max() + 1e-6)
        duck = 1 - np.clip(env * 3.2, 0, 1) * .55
        g = 10 ** (a.trilha_db / 20)
        fade = np.clip(np.arange(n) / (1.2 * SR), 0, 1) * np.clip((n - np.arange(n)) / (2.0 * SR), 0, 1)
        mix += tr * g * duck.astype(np.float32) * fade.astype(np.float32)

    out = voz * 1.0 + mix
    out /= max(1.0, np.abs(out).max() / .97)
    sf.write(a.saida, out, SR, subtype="PCM_16")
    print(f"[mix] ok: {n / SR:.1f}s -> {a.saida}")


if __name__ == "__main__":
    main()
