"""Narração Kokoro do roteiro 3D + mapa de tempos (falas, palavras e boca).

Reaproveita o Kokoro do pipeline (src/previsao/render/characters/kokoro.py):
mesmo modelo, mesma mistura de voz e velocidade do Bira/Bia
(src/previsao/render/characters/pipeline.py: PRESETS).

Saídas em --saida:
  narracao.wav   44,1 kHz mono
  tempos.json    falas (início/fim), palavras (tempo estimado dentro da fala),
                 envelope de boca por quadro (amplitude + "chiado" para visemas)
"""
import argparse, json, re, sys, wave
from pathlib import Path

import numpy as np
import yaml

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))
try:                                                          # repositório-modelo
    from previsao.render.characters import kokoro as kk
    from previsao.render.characters.pipeline import PRESETS
except ImportError:                                           # repositórios dos estados (ex.: previsao_rj)
    import importlib, pkgutil
    pac = next(m.name for m in pkgutil.iter_modules([str(RAIZ / "src")]) if m.name.startswith("previsao"))
    kk = importlib.import_module(f"{pac}.render.characters.kokoro")
    PRESETS = importlib.import_module(f"{pac}.render.characters.pipeline").PRESETS

SR = kk.SR


def aparar(s, limiar=0.012):
    """Tira o silêncio do começo/fim do trecho (tempo exato da fala)."""
    a = np.abs(s)
    idx = np.where(a > limiar * (a.max() or 1))[0]
    if not len(idx):
        return s
    ini = max(0, idx[0] - int(0.02 * SR))
    fim = min(len(s), idx[-1] + int(0.06 * SR))
    return s[ini:fim]


def peso_palavra(p):
    base = len(re.sub(r"[^\wÀ-ú]", "", p)) + 1.2
    if re.search(r"[,:;]$", p):
        base += 3.0          # pausa curta depois da vírgula
    if re.search(r"[.!?]$", p):
        base += 4.0
    return base


# Correções de pronúncia (só na voz; a legenda fica com a grafia normal).
import re as _re
_PRONUNCIA = [(r"\bseca\b", "sêca"), (r"\bSeca\b", "Sêca")]


def pronuncia(txt):
    for a, b in _PRONUNCIA:
        txt = _re.sub(a, b, txt)
    return txt


def palavras_da_fala(legenda, t0, t1):
    ps = legenda.split()
    pesos = np.array([peso_palavra(p) for p in ps], float)
    acum = np.concatenate([[0], np.cumsum(pesos)]) / pesos.sum()
    dur = t1 - t0
    out = []
    for i, p in enumerate(ps):
        a = t0 + acum[i] * dur
        b = t0 + acum[i + 1] * dur
        # a pontuação "rouba" o fim da palavra para a pausa
        if re.search(r"[,.:;!?]$", p):
            b = a + (b - a) * 0.62
        out.append({"w": p, "t0": round(a, 3), "t1": round(b, 3)})
    return out


def envelope(voz, fps):
    n = int(np.ceil(len(voz) / SR * fps))
    hop = SR / fps
    amp, zcr = [], []
    for i in range(n):
        a = int(i * hop); b = int(min(len(voz), (i + 1) * hop + hop * .5))
        seg = voz[a:b]
        if len(seg) < 8:
            amp.append(0.0); zcr.append(0.0); continue
        amp.append(float(np.sqrt(np.mean(seg ** 2))))
        zcr.append(float(np.mean(np.abs(np.diff(np.sign(seg))) > 0)))
    amp = np.array(amp)
    ref = np.percentile(amp[amp > 1e-4], 95) if (amp > 1e-4).any() else 1
    amp = np.clip(amp / ref, 0, 1.2)
    # suaviza 2 quadros (boca não "treme")
    k = np.array([.25, .5, .25])
    amp = np.convolve(amp, k, mode="same")
    return [round(float(x), 3) for x in amp], [round(float(x), 3) for x in zcr]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roteiro")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--inicio", type=float, default=0.9, help="respiro antes da 1ª fala (s)")
    ap.add_argument("--final", type=float, default=2.2, help="respiro depois da última fala (s)")
    a = ap.parse_args()

    rot = yaml.safe_load(open(a.roteiro, encoding="utf-8"))
    padrao = rot.get("personagem") or (rot.get("personagens") or ["bira"])[0]
    from kokoro_onnx import Kokoro
    onnx, vozes = kk.garantir_modelo()
    k = Kokoro(onnx, vozes)
    estilos = {}
    def voz_de(quem):          # cada personagem com a sua voz do pipeline
        if quem not in estilos:
            estilos[quem] = (kk.estilo(k, PRESETS[quem]["voice"]), PRESETS[quem]["speed"])
        return estilos[quem]
    trilhas = {}               # trechos de cada personagem (boca separada na dupla)

    saida = Path(a.saida); saida.mkdir(parents=True, exist_ok=True)
    buf = [np.zeros(int(a.inicio * SR), np.float32)]
    t = a.inicio
    cenas = []
    for ci, cena in enumerate(rot["cenas"]):
        c = {"id": cena["id"], "t0": round(t, 3), "falas": []}
        for fi, fala in enumerate(cena["falas"]):
            quem = fala.get("quem") or padrao
            estilo, vel = voz_de(quem)
            s, sr = k.create(pronuncia(kk.normalizar_horario_para_voz(fala["texto"])), voice=estilo,
                             speed=vel, lang="pt-br")
            s = aparar(kk.resample_44100(np.asarray(s, np.float32), sr))
            t0, t1 = t, t + len(s) / SR
            leg = fala.get("legenda", fala["texto"])
            trilhas.setdefault(quem, []).append((t0, s))
            c["falas"].append({"texto": fala["texto"], "legenda": leg, "quem": quem, "cena": fala.get("cena"),
                               "destaque": fala.get("destaque"), "tipo": fala.get("tipo"), "dados": fala.get("dados"),
                               "t0": round(t0, 3), "t1": round(t1, 3),
                               "palavras": palavras_da_fala(leg, t0, t1)})
            buf.append(s)
            ultima = fi == len(cena["falas"]) - 1
            pausa = rot.get("pausa_cenas", .55) if ultima else rot.get("pausa_falas", .28)
            buf.append(np.zeros(int(pausa * SR), np.float32))
            t = t1 + pausa
            print(f"[voz] {cena['id']}.{fi}: {t0:6.2f}–{t1:6.2f}s  {fala['texto'][:60]}", file=sys.stderr)
        c["t1"] = round(t, 3)
        cenas.append(c)
    buf.append(np.zeros(int(a.final * SR), np.float32))
    voz = np.concatenate(buf)
    voz = voz / (np.abs(voz).max() or 1) * 0.95
    with wave.open(str(saida / "narracao.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(voz, -1, 1) * 32767).astype(np.int16).tobytes())
    dur = len(voz) / SR
    cenas[-1]["t1"] = round(dur, 3)
    amp, zcr = envelope(voz, a.fps)
    bocas = {}
    for quem, partes in trilhas.items():
        so = np.zeros_like(voz)
        for t0, s in partes:
            i = int(round(t0 * SR)); so[i:i + len(s)] = s[: len(so) - i]
        bocas[quem] = envelope(so / (np.abs(voz).max() or 1) * .95, a.fps)[0]
    json.dump({"duracao": round(dur, 3), "fps": a.fps, "titulo": rot.get("titulo"),
               "personagem": rot.get("personagem"), "cenario": rot.get("cenario"),
               "cenas": cenas, "boca": amp, "chiado": zcr, "bocas": bocas},
              open(saida / "tempos.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"[voz] ok: {dur:.1f}s, {sum(len(c['falas']) for c in cenas)} falas", file=sys.stderr)


if __name__ == "__main__":
    main()
