// overlay.js — camada 2D por cima do 3D: legendas sincronizadas palavra a
// palavra, rótulos presos a pontos 3D, cartões de destaque, transições entre
// cenas, barra de progresso e marca do canal.
import * as THREE from 'three';
import { W, H, clamp, smooth, backOut, easeOut, lerp, ramp } from './nucleo.js';

const AMARELO = '#FFD166', INK = '#122E43', TEAL = '#007F87', BRANCO = '#ffffff';

export async function carregarFontes(base) {
  const fs = [['Poppins', `${base}/Poppins-Black.ttf`, '900'], ['Poppins', `${base}/Poppins-Bold.ttf`, '700'], ['Barlow', `${base}/BarlowCondensed-ExtraBold.woff2`, '800']];
  for (const [f, u, w] of fs) { try { const ff = new FontFace(f, `url(${u})`, { weight: w }); await ff.load(); document.fonts.add(ff); } catch (e) { console.warn('fonte', u, e); } }
}

function pilula(ctx, x, y, w, h, r) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

// ----------------------------------------------------------- legendas
/** Agrupa as palavras em blocos de até 2 linhas curtas (estilo Reels). */
export function montarLegendas(tempos, maxBloco = 30, maxLinha = 17) {
  // Cada fala vira blocos equilibrados (sem palavra órfã) de até 2 linhas.
  const blocos = [];
  const tam = ps => ps.reduce((s, p) => s + p.w.length + 1, 0);
  for (const c of tempos.cenas) for (const f of c.falas) {
    // quebra natural na pontuação forte, depois equilibra por caracteres
    const frases = [[]];
    f.palavras.forEach((p, i) => { frases[frases.length - 1].push(p); if (/[.!?:]$/.test(p.w) && i < f.palavras.length - 1) frases.push([]); });
    for (const fr of frases) {
      const n = Math.max(1, Math.ceil(tam(fr) / maxBloco));
      const alvo = tam(fr) / n;
      let atual = [];
      for (const p of fr) {
        atual.push(p);
        const restantes = fr.length - fr.indexOf(p) - 1;
        if (tam(atual) >= alvo - 2 && restantes >= 2 && blocos.length < 999) { blocos.push(atual); atual = []; }
      }
      if (atual.length) { if (atual.length <= 1 && blocos.length && tam(blocos[blocos.length - 1]) < maxBloco + 6 && blocos[blocos.length - 1].fala === f) blocos[blocos.length - 1].push(...atual); else blocos.push(atual); }
      blocos.forEach(b => { if (!b.fala) b.fala = f; });
    }
  }
  const out = blocos.map(pal => {
    // quebra de linha no ponto mais equilibrado
    pal.forEach(p => { p.quebra = false; });
    if (tam(pal) > maxLinha) {
      let melhor = 1, dif = 1e9, acc = 0;
      for (let i = 0; i < pal.length - 1; i++) { acc += pal[i].w.length + 1; const d = Math.abs(acc - (tam(pal) - acc)); if (d < dif) { dif = d; melhor = i + 1; } }
      pal[melhor].quebra = true;
    }
    return { pal, t0: pal[0].t0, t1: pal[pal.length - 1].t1 };
  });
  for (let i = 0; i < out.length; i++) {
    const prox = out[i + 1];
    out[i].fim = prox && prox.t0 - out[i].t1 < .6 ? prox.t0 : out[i].t1 + .35;
  }
  return out;
}

export function desenharLegenda(ctx, blocos, t, y = 1330) {
  const b = blocos.find(b => t >= b.t0 - .05 && t < b.fim);
  if (!b) return null;
  const linhas = [[]];
  for (const p of b.pal) { if (p.quebra) linhas.push([]); linhas[linhas.length - 1].push(p); }
  const fs = 78;
  ctx.font = `900 ${fs}px Poppins`;
  ctx.textBaseline = 'middle';
  const entra = backOut(clamp((t - b.t0 + .05) / .18));
  linhas.forEach((ln, li) => {
    const esp = ctx.measureText(' ').width * 1.35;
    const larg = ln.reduce((s, p) => s + ctx.measureText(p.w.toUpperCase()).width + esp, 0) - esp;
    let x = W / 2 - larg / 2;
    const yy = y + li * (fs * 1.12) + (1 - entra) * 24;
    for (const p of ln) {
      const txt = p.w.toUpperCase();
      const ativa = t >= p.t0 - .03 && t < p.t1 + .12;
      const ja = t >= p.t0;
      const w = ctx.measureText(txt).width;
      const esc = ativa ? 1 + .06 * Math.sin(clamp((t - p.t0) / .16) * Math.PI) : 1;
      ctx.save();
      ctx.translate(x + w / 2, yy); ctx.scale(esc, esc);
      ctx.lineJoin = 'round'; ctx.lineWidth = 16; ctx.strokeStyle = INK;
      ctx.globalAlpha = clamp(entra * 1.4);
      ctx.strokeText(txt, -w / 2, 0);
      ctx.fillStyle = ativa ? AMARELO : (ja ? BRANCO : '#e8eef2');
      ctx.fillText(txt, -w / 2, 0);
      ctx.restore();
      x += w + esp;
    }
  });
  return b;
}

// -------------------------------------------- rótulos presos ao mundo 3D
const _v = new THREE.Vector3();
export function projetar(camera, p) {
  _v.set(...p).project(camera);
  return { x: (_v.x * .5 + .5) * W, y: (-_v.y * .5 + .5) * H, frente: _v.z < 1 };
}
export function rotulo(ctx, camera, ponto, texto, alpha, { cor = TEAL, dy = -150, tam = 52, sub = null, corTexto = BRANCO } = {}) {
  if (alpha <= .01) return;
  const p = projetar(camera, ponto);
  if (!p.frente) return;
  const a = clamp(alpha), e = backOut(a);
  ctx.save();
  ctx.globalAlpha = clamp(a * 1.5);
  ctx.font = `900 ${tam}px Poppins`;
  let tw = ctx.measureText(texto).width;
  if (sub) { ctx.font = `700 ${Math.round(tam * .58)}px Poppins`; tw = Math.max(tw, ctx.measureText(sub).width); ctx.font = `900 ${tam}px Poppins`; }
  const w = tw + 56, h = tam + (sub ? tam * .78 : 0) + 34;
  const bx = clamp(p.x - w / 2, 30, W - 30 - w);
  // a caixa nunca invade a faixa das legendas (1230–1560 px)
  let by = p.y + dy - h;
  if (by + h > 1210 && by < 1580) by = 1210 - h;
  by = Math.max(260, by);
  // haste
  ctx.strokeStyle = cor; ctx.lineWidth = 7; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x, lerp(p.y, by + h, e)); ctx.stroke();
  ctx.fillStyle = cor; ctx.beginPath(); ctx.arc(p.x, p.y, 12, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = BRANCO; ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, Math.PI * 2); ctx.fill();
  ctx.translate(bx + w / 2, by + h / 2); ctx.scale(e, e);
  ctx.shadowColor = 'rgba(0,0,0,.35)'; ctx.shadowBlur = 24; ctx.shadowOffsetY = 8;
  pilula(ctx, -w / 2, -h / 2, w, h, 28); ctx.fillStyle = cor; ctx.fill();
  ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0;
  ctx.lineWidth = 5; ctx.strokeStyle = INK; ctx.stroke();
  ctx.fillStyle = corTexto; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(texto, 0, sub ? -tam * .38 : 2);
  if (sub) { ctx.font = `700 ${Math.round(tam * .58)}px Poppins`; ctx.globalAlpha *= .92; ctx.fillText(sub, 0, tam * .5); }
  ctx.restore();
}

// ---------------------------------------------------- cartão de destaque
export function destaque(ctx, linhas, t0, t1, t, { y = 410, cor = AMARELO, icone = null } = {}) {
  if (t < t0 - .1 || t > t1 + .4) return;
  const a = clamp((t - t0) / .35) * (1 - clamp((t - t1) / .35));
  if (a <= 0) return;
  const e = backOut(clamp((t - t0) / .45));
  ctx.save();
  ctx.translate(W / 2, y); ctx.scale(e, e); ctx.globalAlpha = clamp(a * 1.4);
  let fs1 = 176; ctx.font = `900 ${fs1}px Poppins`;
  while (ctx.measureText(linhas[0]).width > W - 190 - (icone ? 150 : 0) && fs1 > 70) { fs1 -= 4; ctx.font = `900 ${fs1}px Poppins`; }
  const w1 = ctx.measureText(linhas[0]).width;
  let fs2 = 54; ctx.font = `700 ${fs2}px Poppins`;
  const maxW = W - 100 - 120 - (icone ? 150 : 0);
  while (linhas[1] && ctx.measureText(linhas[1]).width > maxW && fs2 > 30) { fs2 -= 2; ctx.font = `700 ${fs2}px Poppins`; }
  const w2 = linhas[1] ? ctx.measureText(linhas[1]).width : 0;
  const w = Math.min(W - 100, Math.max(w1, w2) + 120 + (icone ? 150 : 0)), h = linhas[1] ? 300 : 230;
  ctx.shadowColor = 'rgba(0,0,0,.4)'; ctx.shadowBlur = 40; ctx.shadowOffsetY = 14;
  pilula(ctx, -w / 2, -h / 2, w, h, 48); ctx.fillStyle = INK; ctx.fill();
  ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 9; ctx.strokeStyle = cor; ctx.stroke();
  const ox = icone ? 70 : 0;
  if (icone) icone(ctx, -w / 2 + 110, 0, t);
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillStyle = cor; ctx.font = `900 ${fs1}px Poppins`;
  // brilho "respirando"
  // brilho só no número, centrado (sem deslocamento) e desligado logo depois
  ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0;
  ctx.shadowColor = cor; ctx.shadowBlur = 18 + 10 * Math.sin(t * 6);
  ctx.fillText(linhas[0], ox, linhas[1] ? -40 : 6);
  ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.shadowBlur = 0;
  if (linhas[1]) { ctx.fillStyle = BRANCO; ctx.font = `700 ${fs2}px Poppins`; ctx.fillText(linhas[1], ox, 92); }
  ctx.restore();
}

export function iconeTelefone(ctx, x, y, t) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(Math.sin(t * 22) * .12 * (Math.sin(t * 3) > .3 ? 1 : 0));
  ctx.fillStyle = '#e94f37'; pilula(ctx, -46, -70, 92, 140, 18); ctx.fill();
  ctx.fillStyle = '#ffd9d2'; pilula(ctx, -34, -52, 68, 92, 8); ctx.fill();
  ctx.fillStyle = '#ffffff'; ctx.beginPath(); ctx.arc(0, 56, 7, 0, Math.PI * 2); ctx.fill();
  ctx.restore();
}

// --------------------------------------------------- etiqueta da cena
export function etiquetaCena(ctx, n, titulo, t0, t, total) {
  const a = clamp((t - t0) / .4) * (1 - clamp((t - t0 - 3.2) / .5));
  if (a <= 0) return;
  ctx.save(); ctx.globalAlpha = a;
  const x = 60 - (1 - easeOut(clamp((t - t0) / .4))) * 80, y = 250;
  ctx.font = '800 46px Barlow';
  const txt = titulo.toUpperCase();
  const w = ctx.measureText(txt).width + 130;
  pilula(ctx, x, y - 36, w, 72, 36); ctx.fillStyle = 'rgba(18,46,67,.88)'; ctx.fill();
  ctx.fillStyle = AMARELO; ctx.beginPath(); ctx.arc(x + 36, y, 26, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = INK; ctx.font = '800 40px Barlow'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(String(n), x + 36, y + 2);
  ctx.fillStyle = BRANCO; ctx.textAlign = 'left'; ctx.font = '800 46px Barlow'; ctx.fillText(txt, x + 78, y + 2);
  ctx.restore();
}

export function marca(ctx, handle, t, dur) {
  // barra de progresso + @ do canal (topo, fora da área de interface do app)
  ctx.save();
  ctx.fillStyle = 'rgba(255,255,255,.25)'; ctx.fillRect(60, 150, W - 120, 8);
  ctx.fillStyle = AMARELO; ctx.fillRect(60, 150, (W - 120) * clamp(t / dur), 8);
  ctx.font = '800 40px Barlow'; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
  ctx.lineWidth = 8; ctx.strokeStyle = 'rgba(18,46,67,.7)'; ctx.strokeText('@' + handle, W - 60, 200);
  ctx.fillStyle = BRANCO; ctx.fillText('@' + handle, W - 60, 200);
  ctx.restore();
}

// ------------------------------------------------------------ transição
/** faixa diagonal teal/amarela que varre a tela; o corte acontece no meio */
export function transicao(ctx, tc, t, dur = .5) {
  const k = (t - (tc - dur / 2)) / dur;
  if (k <= 0 || k >= 1) return;
  const e = smooth(k);
  ctx.save();
  const x = lerp(-W * 1.6, W * 1.6, e);
  ctx.translate(W / 2 + x, H / 2); ctx.rotate(-.35);
  ctx.fillStyle = TEAL; ctx.fillRect(-W * .75, -H, W * 1.5, H * 2);
  ctx.fillStyle = AMARELO; ctx.fillRect(W * .75, -H, 70, H * 2); ctx.fillRect(-W * .75 - 70, -H, 70, H * 2);
  ctx.restore();
}

export function vinheta(ctx, forca = .45) {
  const g = ctx.createRadialGradient(W / 2, H * .45, H * .25, W / 2, H * .5, H * .75);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(5,15,25,${forca})`);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
}

export function cta(ctx, handle, t0, t) {
  const a = clamp((t - t0) / .4);
  if (a <= 0) return;
  ctx.save();
  const itens = [['COMPARTILHE', '#e94f37'], ['SIGA @' + handle.toUpperCase(), TEAL]];
  itens.forEach(([txt, cor], i) => {
    const e = backOut(clamp((t - t0 - i * .25) / .45));
    if (e <= 0) return;
    ctx.save();
    ctx.translate(W / 2, 470 + i * 150); ctx.scale(e, e);
    ctx.font = '900 64px Poppins';
    const w = ctx.measureText(txt).width + 110;
    ctx.shadowColor = 'rgba(0,0,0,.35)'; ctx.shadowBlur = 30; ctx.shadowOffsetY = 10;
    pilula(ctx, -w / 2, -58, w, 116, 58); ctx.fillStyle = cor; ctx.fill();
    ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 7; ctx.strokeStyle = INK; ctx.stroke();
    ctx.fillStyle = BRANCO; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(txt, 0, 4);
    ctx.restore();
  });
  ctx.restore();
}

// =================================================== previsão do tempo
/** ícone de tempo desenhado (sol, nuvem, chuva, noite) */
export function iconeTempo(ctx, x, y, s, { nuvens = 0, chuva = 0, noite = false } = {}) {
  ctx.save(); ctx.translate(x, y); ctx.scale(s, s);
  if (nuvens < .8) {
    if (noite) { ctx.fillStyle = '#f3e9b5'; ctx.beginPath(); ctx.arc(-6, -8, 22, 0, Math.PI * 2); ctx.fill(); ctx.fillStyle = 'rgba(18,46,67,1)'; ctx.beginPath(); ctx.arc(4, -14, 18, 0, Math.PI * 2); ctx.fill(); }
    else {
      ctx.fillStyle = AMARELO; ctx.beginPath(); ctx.arc(-6, -8, 20, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = AMARELO; ctx.lineWidth = 5; ctx.lineCap = 'round';
      for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4; ctx.beginPath(); ctx.moveTo(-6 + Math.cos(a) * 27, -8 + Math.sin(a) * 27); ctx.lineTo(-6 + Math.cos(a) * 35, -8 + Math.sin(a) * 35); ctx.stroke(); }
    }
  }
  if (nuvens > .25) {
    ctx.fillStyle = chuva > .2 ? '#aab6c2' : '#ffffff';
    for (const [cx, cy, r] of [[0, 8, 18], [18, 2, 22], [36, 10, 16], [16, 14, 18]]) { ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill(); }
  }
  if (chuva > .2) { ctx.strokeStyle = '#58c4ff'; ctx.lineWidth = 5; ctx.lineCap = 'round'; for (const dx of [4, 18, 32]) { ctx.beginPath(); ctx.moveTo(dx, 34); ctx.lineTo(dx - 6, 48); ctx.stroke(); } }
  ctx.restore();
}

/** relógio da previsão: "SÁB 19/12 · 15h · 35°" + ícone */
export function relogio(ctx, dia, hora, temp, tempo, alpha = 1) {
  if (alpha <= .01) return;
  ctx.save(); ctx.globalAlpha = clamp(alpha);
  const x = 60, y = 250;
  ctx.font = '800 50px Barlow';
  const hh = String(Math.floor(hora) % 24).padStart(2, '0') + 'h';
  const txt = `${dia} · ${hh}`;
  const wt = ctx.measureText(txt).width;
  ctx.font = '900 58px Poppins';
  const tt = `${Math.round(temp)}°`;
  const w = wt + ctx.measureText(tt).width + 190;
  pilula(ctx, x, y - 46, w, 92, 46); ctx.fillStyle = 'rgba(18,46,67,.9)'; ctx.fill();
  iconeTempo(ctx, x + 52, y - 4, .9, tempo);
  ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
  ctx.font = '800 50px Barlow'; ctx.fillStyle = BRANCO; ctx.fillText(txt, x + 108, y + 2);
  ctx.font = '900 58px Poppins'; ctx.fillStyle = AMARELO; ctx.fillText(tt, x + 128 + wt, y + 4);
  ctx.restore();
}

/** quadro "AMANHÃ NA REGIÃO" com as cidades (mín/máx/chuva) */
export function quadro(ctx, dados, t0, t1, t) {
  const a = clamp((t - t0) / .35) * (1 - clamp((t - t1) / .35));
  if (a <= 0) return;
  const cs = (dados.cidades || []).slice(0, 7);
  const x = 60, y = 330, w = W - 120, lh = 112, h = 130 + cs.length * lh;
  ctx.save(); ctx.globalAlpha = clamp(a * 1.3);
  const e = backOut(clamp((t - t0) / .45));
  ctx.translate(W / 2, y + h / 2); ctx.scale(e, e); ctx.translate(-W / 2, -(y + h / 2));
  ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 40; ctx.shadowOffsetY = 14;
  pilula(ctx, x, y, w, h, 44); ctx.fillStyle = 'rgba(18,46,67,.94)'; ctx.fill();
  ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 7; ctx.strokeStyle = AMARELO; ctx.stroke();
  ctx.fillStyle = AMARELO; ctx.font = '800 58px Barlow'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(dados.titulo || 'AMANHÃ NA REGIÃO', x + 48, y + 70);
  ctx.font = '800 34px Barlow'; ctx.fillStyle = 'rgba(255,255,255,.7)'; ctx.textAlign = 'right';
  ctx.fillText('MÍN · MÁX · CHUVA', x + w - 48, y + 72);
  cs.forEach((c, i) => {
    const k = easeOut(clamp((t - t0 - .25 - i * .12) / .35));
    if (k <= 0) return;
    const yy = y + 130 + i * lh + lh / 2 - 6;
    ctx.save(); ctx.globalAlpha = clamp(a * 1.3) * k; ctx.translate((1 - k) * 60, 0);
    if (i % 2 === 0) { ctx.fillStyle = 'rgba(255,255,255,.06)'; ctx.fillRect(x + 20, yy - lh / 2 + 8, w - 40, lh - 8); }
    const temProb = c.prob_chuva != null, mm = c.chuva_mm ?? 0;
    const chove = temProb ? c.prob_chuva >= 45 : mm >= 5;
    iconeTempo(ctx, x + 70, yy - 6, .8, { nuvens: (temProb ? c.prob_chuva > 30 : mm >= 1) ? 1 : .5, chuva: chove ? 1 : 0 });
    ctx.textAlign = 'left'; ctx.fillStyle = BRANCO;
    let fs = 46; ctx.font = `700 ${fs}px Poppins`;
    while (ctx.measureText(c.nome).width > w - 560 && fs > 30) { fs -= 2; ctx.font = `700 ${fs}px Poppins`; }
    ctx.fillText(c.nome, x + 130, yy);
    ctx.textAlign = 'right';
    ctx.font = '700 44px Poppins'; ctx.fillStyle = '#8fd3ff'; ctx.fillText(`${c.min}°`, x + w - 360, yy);
    ctx.font = '900 54px Poppins'; ctx.fillStyle = '#ff8a5b'; ctx.fillText(`${c.max}°`, x + w - 225, yy);
    const txtChuva = temProb ? `${c.prob_chuva}%` : `${String(Math.round(mm * 10) / 10).replace('.', ',')} mm`;
    ctx.font = '800 44px Barlow'; ctx.fillStyle = chove ? '#58c4ff' : 'rgba(255,255,255,.75)'; ctx.fillText(txtChuva, x + w - 48, yy + 2);
    ctx.restore();
  });
  ctx.restore();
}

/** dica do dia: ícones que aparecem conforme a palavra é falada */
export function dicas(ctx, itens, t) {
  itens.forEach((it, i) => {
    const e = backOut(clamp((t - it.t0) / .4));
    const a = clamp((t - it.t0) / .25) * (1 - clamp((t - it.fim) / .3));
    if (a <= 0) return;
    const x = W / 2 + (i - (itens.length - 1) / 2) * 300, y = 460;
    ctx.save(); ctx.globalAlpha = a; ctx.translate(x, y); ctx.scale(e, e);
    ctx.shadowColor = 'rgba(0,0,0,.4)'; ctx.shadowBlur = 30; ctx.shadowOffsetY = 10;
    ctx.fillStyle = 'rgba(18,46,67,.92)'; ctx.beginPath(); ctx.arc(0, 0, 118, 0, Math.PI * 2); ctx.fill();
    ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 7; ctx.strokeStyle = AMARELO; ctx.stroke();
    if (it.tipo === 'agua') {
      ctx.fillStyle = '#58c4ff'; pilula(ctx, -34, -50, 68, 110, 18); ctx.fill();
      ctx.fillStyle = '#d9f2ff'; ctx.fillRect(-14, -74, 28, 26); ctx.fillStyle = BRANCO; ctx.fillRect(-26, -12, 52, 26);
    } else if (it.tipo === 'protetor') {
      ctx.fillStyle = '#ffb347'; pilula(ctx, -30, -40, 60, 100, 16); ctx.fill();
      ctx.fillStyle = BRANCO; ctx.fillRect(-14, -70, 28, 32); ctx.fillStyle = INK; ctx.font = '900 30px Poppins'; ctx.textAlign = 'center'; ctx.fillText('FPS', 0, 14);
    } else {
      ctx.fillStyle = '#e94f37'; ctx.beginPath(); ctx.arc(0, -6, 66, Math.PI, 0); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = BRANCO; ctx.lineWidth = 8; ctx.beginPath(); ctx.moveTo(0, -6); ctx.lineTo(0, 54); ctx.arc(-14, 54, 14, 0, Math.PI); ctx.stroke();
    }
    ctx.font = `800 ${it.rotulo.length > 9 ? 27 : 34}px Barlow`; ctx.fillStyle = BRANCO; ctx.textAlign = 'center'; ctx.fillText(it.rotulo, 0, 92);
    ctx.restore();
  });
}

/** calor: degradê quente + brilho do sol */
export function calor(ctx, forca, t) {
  if (forca <= .01) return;
  ctx.save();
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, `rgba(255,140,40,${.32 * forca})`); g.addColorStop(.5, `rgba(255,170,60,${.12 * forca})`); g.addColorStop(1, `rgba(255,110,40,${.22 * forca})`);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const r = 220 + 20 * Math.sin(t * 3);
  const s = ctx.createRadialGradient(W * .82, 330, 10, W * .82, 330, r * 2.2);
  s.addColorStop(0, `rgba(255,250,220,${.85 * forca})`); s.addColorStop(.25, `rgba(255,220,120,${.45 * forca})`); s.addColorStop(1, 'rgba(255,200,80,0)');
  ctx.fillStyle = s; ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

export function chipComparacao(ctx, texto, t0, t1, t, cor = '#e94f37') {
  const a = clamp((t - t0) / .3) * (1 - clamp((t - t1) / .3));
  if (a <= 0) return;
  const e = backOut(clamp((t - t0) / .4));
  ctx.save(); ctx.globalAlpha = a; ctx.translate(W / 2, 1120); ctx.scale(e, e);
  ctx.font = '900 64px Poppins';
  const w = ctx.measureText(texto).width + 90;
  pilula(ctx, -w / 2, -54, w, 108, 54); ctx.fillStyle = cor; ctx.fill();
  ctx.lineWidth = 7; ctx.strokeStyle = INK; ctx.stroke();
  ctx.fillStyle = BRANCO; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(texto, 0, 4);
  ctx.restore();
}

export function kicker(ctx, texto) {
  ctx.save(); ctx.font = '800 40px Barlow'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.lineWidth = 8; ctx.strokeStyle = 'rgba(18,46,67,.7)'; ctx.strokeText(texto, 60, 200);
  ctx.fillStyle = AMARELO; ctx.fillText(texto, 60, 200); ctx.restore();
}

// ============================================================ alertas
export const COR_GRAU = { amarelo: '#F2C230', laranja: '#F07D1A', vermelho: '#D92B2B', preventivo: '#A7D8EE' };

export function bordaAlerta(ctx, cor, t, forca = 1) {
  if (forca <= .01) return;
  const p = .55 + .45 * Math.sin(t * 5.5);
  ctx.save(); ctx.globalAlpha = forca * (.55 + .45 * p);
  ctx.lineWidth = 26; ctx.strokeStyle = cor; ctx.strokeRect(13, 13, W - 26, H - 26);
  const g = ctx.createLinearGradient(0, 0, 0, 260); g.addColorStop(0, cor); g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.globalAlpha = forca * .35 * p; ctx.fillStyle = g; ctx.fillRect(0, 0, W, 260);
  ctx.restore();
}

function triangulo(ctx, x, y, s, cor) {
  ctx.save(); ctx.translate(x, y);
  ctx.fillStyle = cor; ctx.beginPath(); ctx.moveTo(0, -s * .62); ctx.lineTo(s * .58, s * .42); ctx.lineTo(-s * .58, s * .42); ctx.closePath(); ctx.fill();
  ctx.lineJoin = 'round'; ctx.lineWidth = s * .08; ctx.strokeStyle = INK; ctx.stroke();
  ctx.fillStyle = INK; ctx.font = `900 ${Math.round(s * .62)}px Poppins`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText('!', 0, s * .08);
  ctx.restore();
}

/** faixa principal: ⚠ ALERTA LARANJA + título + etiquetas + fonte */
export function bannerAlerta(ctx, m, t0, t1, t, y = 300) {
  const a = clamp((t - t0) / .3) * (1 - clamp((t - t1) / .3));
  if (a <= 0) return;
  const cor = COR_GRAU[m.grau] || COR_GRAU.laranja, e = backOut(clamp((t - t0) / .45));
  ctx.save(); ctx.globalAlpha = clamp(a * 1.3);
  ctx.translate(W / 2, y); ctx.scale(e, e); ctx.translate(-W / 2, -y);
  const x = 60, w = W - 120;
  // tarja do grau
  pilula(ctx, x, y, w, 120, 30); ctx.fillStyle = cor; ctx.fill(); ctx.lineWidth = 7; ctx.strokeStyle = INK; ctx.stroke();
  triangulo(ctx, x + 80, y + 62, 84, '#ffffff');
  ctx.fillStyle = m.grau === 'vermelho' ? BRANCO : INK; ctx.font = '900 70px Poppins'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(m.selo_risco || (m.tipo === 'alerta' ? `ALERTA ${String(m.grau || '').toUpperCase()}` : (m.selo || 'AVISO')), x + 150, y + 64, w - 180);
  // título
  ctx.font = '900 66px Poppins';
  let fs = 66; while (ctx.measureText(m.titulo).width > w - 40 && fs > 40) { fs -= 2; ctx.font = `900 ${fs}px Poppins`; }
  const yt = y + 200;
  ctx.textAlign = 'center'; ctx.lineJoin = 'round'; ctx.lineWidth = 16; ctx.strokeStyle = INK;
  ctx.strokeText(m.titulo, W / 2, yt); ctx.fillStyle = BRANCO; ctx.fillText(m.titulo, W / 2, yt);
  // etiquetas
  const et = (m.etiquetas || []).slice(0, 2);
  ctx.font = '800 40px Barlow';
  const ws = et.map(s => ctx.measureText(s.toUpperCase()).width + 50);
  let xx = W / 2 - (ws.reduce((p, v) => p + v, 0) + (ws.length - 1) * 20) / 2;
  et.forEach((s, i) => {
    pilula(ctx, xx, yt + 60, ws[i], 64, 32); ctx.fillStyle = i ? 'rgba(18,46,67,.92)' : BRANCO; ctx.fill();
    ctx.fillStyle = i ? BRANCO : INK; ctx.textAlign = 'center'; ctx.fillText(s.toUpperCase(), xx + ws[i] / 2, yt + 94);
    xx += ws[i] + 20;
  });
  ctx.restore();
}

/** texto da placa: diminui até 34 px; se ainda não couber, quebra em duas linhas (nunca passa da borda) */
function encaixar(ctx, texto, larg) {
  const medir = (s, f) => { ctx.font = `700 ${f}px Poppins`; return ctx.measureText(s).width; };
  for (let f = 46; f >= 34; f -= 2) if (medir(texto, f) <= larg) return { f, partes: [texto] };
  const p = texto.split(' ');
  for (let f = 40; f >= 20; f -= 2) {
    let i = p.length;
    while (i > 1 && medir(p.slice(0, i).join(' '), f) > larg) i--;
    if (i === p.length) return { f, partes: [texto] };
    const resto = p.slice(i).join(' ');
    if (medir(p.slice(0, i).join(' '), f) <= larg && medir(resto, f) <= larg) return { f, partes: [p.slice(0, i).join(' '), resto] };
  }
  return { f: 20, partes: [texto] };
}

/** placa com os dados do aviso (cenas "cartaz" e "alerta") */
export function placaAviso(ctx, d, grau, t0, t1, t, y = 330) {
  const a = clamp((t - t0) / .3) * (1 - clamp((t - t1) / .3));
  if (a <= 0) return;
  const cor = COR_GRAU[grau] || COR_GRAU.laranja, e = backOut(clamp((t - t0) / .45));
  // na placa "alerta" o detalhe é a linha das cidades; no "cartaz" é o risco
  const linhas = (d._cena === 'alerta'
    ? [['QUANDO', d.quando], ['ONDE', d.onde || d.detalhe]]
    : [['QUANDO', d.quando], ['ONDE', d.onde], ['RISCO', String(d.detalhe || '').replace(/^risco:\s*/i, '')]]).filter(l => l[1]);
  const x = 60, w = W - 120;
  ctx.save();
  let desce = 0;
  const caixas = linhas.map(([, v]) => { const c = encaixar(ctx, String(v), w - 80); c.y = desce; desce += 112 + (c.partes.length - 1) * (c.f + 8); return c; });
  const h = 120 + desce; ctx.globalAlpha = clamp(a * 1.3);
  ctx.translate(W / 2, y + h / 2); ctx.scale(e, e); ctx.translate(-W / 2, -(y + h / 2));
  ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 40; ctx.shadowOffsetY = 14;
  pilula(ctx, x, y, w, h, 40); ctx.fillStyle = 'rgba(18,46,67,.95)'; ctx.fill();
  ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 8; ctx.strokeStyle = cor; ctx.stroke();
  pilula(ctx, x, y, w, 96, 40); ctx.fillStyle = cor; ctx.fill();
  const titulo = (d.titulo || d.risco || d.nome || '').toUpperCase();
  ctx.fillStyle = grau === 'vermelho' ? BRANCO : INK; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  let fs = 50; ctx.font = `900 ${fs}px Poppins`; while (ctx.measureText(titulo).width > w - 80 && fs > 30) { fs -= 2; ctx.font = `900 ${fs}px Poppins`; }
  ctx.fillText(titulo, x + 40, y + 50);
  linhas.forEach(([k], i) => {
    const yy = y + 160 + caixas[i].y, kk = easeOut(clamp((t - t0 - .3 - i * .15) / .35));
    ctx.save(); ctx.globalAlpha *= kk; ctx.translate((1 - kk) * 40, 0);
    ctx.font = '800 34px Barlow'; ctx.fillStyle = grau === 'vermelho' ? '#FF7A6B' : cor; ctx.fillText(k, x + 40, yy - 24);
    const { f, partes } = caixas[i];
    ctx.font = `700 ${f}px Poppins`; ctx.fillStyle = BRANCO;
    partes.forEach((s, j) => ctx.fillText(s, x + 40, yy + 22 + j * (f + 8)));
    ctx.restore();
  });
  ctx.restore();
}

/** chips com as cidades sob aviso (até 12 + "e mais N") */
export function cidadesAviso(ctx, cidades, t0, t1, t, y = 800, max = 12, total = 0) {
  const a = clamp((t - t0) / .3) * (1 - clamp((t - t1) / .3));
  if (a <= 0 || !cidades.length) return;
  const mostra = cidades.slice(0, max), resto = Math.max(total, cidades.length) - mostra.length;
  if (resto > 0) mostra.push(`+ ${resto} cidades`);
  ctx.save(); ctx.globalAlpha = clamp(a * 1.3); ctx.font = '700 38px Poppins'; ctx.textBaseline = 'middle';
  let x = 60, yy = y, linha = [];
  const linhas = [];
  for (const c of mostra) { const w = ctx.measureText(c).width + 44; if (x + w > W - 60) { linhas.push(linha); linha = []; x = 60; } linha.push([c, w]); x += w + 14; }
  linhas.push(linha);
  linhas.forEach((ln, li) => {
    const tot = ln.reduce((s, [, w]) => s + w + 14, -14); let xx = W / 2 - tot / 2;
    ln.forEach(([c, w], ci) => {
      const k = backOut(clamp((t - t0 - (li * 4 + ci) * .06) / .35));
      ctx.save(); ctx.translate(xx + w / 2, yy + li * 74); ctx.scale(k, k);
      pilula(ctx, -w / 2, -30, w, 60, 30); ctx.fillStyle = c.startsWith('+') ? AMARELO : 'rgba(255,255,255,.95)'; ctx.fill();
      ctx.fillStyle = INK; ctx.textAlign = 'center'; ctx.fillText(c, 0, 2); ctx.restore();
      xx += w + 14;
    });
  });
  ctx.restore();
}

/** contatos de emergência + chamada final */
export function ctaEmergencia(ctx, d, t0, t) {
  const a = clamp((t - t0) / .35);
  if (a <= 0) return;
  const cards = [['199', 'DEFESA CIVIL', '#F07D1A'], ['193', 'BOMBEIROS', '#D92B2B']];
  cards.forEach(([n, r, cor], i) => {
    const e = backOut(clamp((t - t0 - i * .2) / .45)); if (e <= 0) return;
    const cx = W / 2 + (i ? 230 : -230), cy = 420;
    ctx.save(); ctx.translate(cx, cy); ctx.scale(e, e);
    ctx.shadowColor = 'rgba(0,0,0,.4)'; ctx.shadowBlur = 30; ctx.shadowOffsetY = 10;
    pilula(ctx, -200, -120, 400, 240, 40); ctx.fillStyle = INK; ctx.fill();
    ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 8; ctx.strokeStyle = cor; ctx.stroke();
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = cor; ctx.font = '900 120px Poppins'; ctx.fillText(n, 0, -18);
    ctx.fillStyle = BRANCO; ctx.font = '800 44px Barlow'; ctx.fillText(r, 0, 78);
    ctx.restore();
  });
  const ch = (d.chamada || 'COMPARTILHE').toUpperCase(), e = backOut(clamp((t - t0 - .5) / .45));
  if (e > 0) {
    ctx.save(); ctx.translate(W / 2, 640); ctx.scale(e, e); ctx.font = '900 64px Poppins';
    const w = ctx.measureText(ch).width + 100;
    pilula(ctx, -w / 2, -56, w, 112, 56); ctx.fillStyle = TEAL; ctx.fill(); ctx.lineWidth = 7; ctx.strokeStyle = INK; ctx.stroke();
    ctx.fillStyle = BRANCO; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(ch, 0, 4);
    if (d.sub) { ctx.font = '800 44px Barlow'; ctx.lineWidth = 10; ctx.strokeStyle = INK; ctx.strokeText(d.sub, 0, 112); ctx.fillText(d.sub, 0, 112); }
    ctx.restore();
  }
}

/** faixa de rodapé com as informações que correm (ticker) */
export function ticker(ctx, itens, t, cor, y = 1180) {
  if (!itens || !itens.length) return;
  ctx.save();
  ctx.fillStyle = 'rgba(18,46,67,.9)'; ctx.fillRect(0, y, W, 64);
  ctx.fillStyle = cor; ctx.fillRect(0, y, 14, 64); ctx.fillRect(W - 14, y, 14, 64);
  ctx.font = '800 40px Barlow'; ctx.textBaseline = 'middle'; ctx.fillStyle = BRANCO; ctx.textAlign = 'left';
  const txt = itens.map(s => s.toUpperCase()).join('   ▲   ') + '   ▲   ';
  const lw = ctx.measureText(txt).width;
  let x = -((t * 140) % lw);
  ctx.beginPath(); ctx.rect(14, y, W - 28, 64); ctx.clip();
  while (x < W) { ctx.fillText(txt, x + 20, y + 34); x += lw; }
  ctx.restore();
}

export function marcaSimulacao(ctx) {
  ctx.save(); ctx.translate(W / 2, H * .52); ctx.rotate(-.42);
  ctx.font = '900 92px Poppins'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.globalAlpha = .22; ctx.fillStyle = '#ffffff'; ctx.fillText('SIMULAÇÃO', 0, -60);
  ctx.font = '800 54px Barlow'; ctx.fillText('NÃO É AVISO REAL', 0, 30);
  ctx.restore();
}

/** cartão "O QUE FAZER": a orientação falada, grande e com pictograma */
export function orientacao(ctx, texto, t0, t1, t, y = 300, rot = 'O QUE FAZER') {
  const a = clamp((t - t0) / .3) * (1 - clamp((t - t1) / .25)); if (a <= 0) return;
  const e = backOut(clamp((t - t0) / .45)), n = texto.toLowerCase();
  const tipo = /alagad|água|rio/.test(n) ? 'agua' : /encosta|rachadura/.test(n) ? 'encosta' : /abrigo|coberto|casa/.test(n) ? 'casa' : /árvore|placa|fio/.test(n) ? 'arvore' : 'aviso';
  const x = 60, w = W - 120, tx = x + 270, tw = w - 310;
  let fs = 60, ls;
  const quebra = () => { ctx.font = `900 ${fs}px Poppins`; ls = ['']; for (const p of texto.replace(/[.!]$/, '').split(' ')) { const c = (ls[ls.length - 1] + ' ' + p).trim(); if (ctx.measureText(c).width > tw && ls[ls.length - 1]) ls.push(p); else ls[ls.length - 1] = c; } };
  ctx.save(); quebra(); while (ls.length * fs * 1.12 > 250 && fs > 32) { fs -= 2; quebra(); }
  const h = Math.max(300, ls.length * fs * 1.12 + 130);
  ctx.globalAlpha = clamp(a * 1.4); ctx.translate(W / 2, y + h / 2); ctx.scale(e, e); ctx.translate(-W / 2, -(y + h / 2));
  ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 40; ctx.shadowOffsetY = 14;
  pilula(ctx, x, y, w, h, 44); ctx.fillStyle = BRANCO; ctx.fill(); ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 8; ctx.strokeStyle = INK; ctx.stroke();
  pilula(ctx, x + 36, y - 34, 380, 74, 37); ctx.fillStyle = TEAL; ctx.fill(); ctx.stroke();
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillStyle = BRANCO; ctx.font = '800 48px Barlow'; ctx.fillText(rot, x + 88, y + 5);
  pictograma(ctx, x + 145, y + h / 2 + 16, tipo);
  ctx.fillStyle = INK; ctx.font = `900 ${fs}px Poppins`; ctx.textAlign = 'left';
  const y0 = y + h / 2 + 18 - (ls.length - 1) * fs * .56; ls.forEach((l, i) => ctx.fillText(l, tx, y0 + i * fs * 1.12));
  ctx.restore();
}
function pictograma(ctx, x, y, tipo) {
  ctx.save(); ctx.translate(x, y); ctx.lineCap = ctx.lineJoin = 'round';
  const proib = tipo === 'agua' || tipo === 'arvore';
  ctx.beginPath(); ctx.arc(0, 0, 92, 0, Math.PI * 2); ctx.fillStyle = proib ? '#ffffff' : '#FFD166'; ctx.fill(); ctx.lineWidth = 16; ctx.strokeStyle = proib ? '#D92B2B' : INK; ctx.stroke();
  ctx.fillStyle = INK;
  if (tipo === 'agua') {   // carro na água
    ctx.beginPath(); ctx.roundRect(-52, -22, 104, 34, 10); ctx.fill(); ctx.beginPath(); ctx.moveTo(-34, -20); ctx.lineTo(-20, -48); ctx.lineTo(22, -48); ctx.lineTo(38, -20); ctx.fill();
    ctx.strokeStyle = '#2f8fd0'; ctx.lineWidth = 10;
    for (const yy of [20, 42]) { ctx.beginPath(); for (let i = -56; i <= 56; i += 4) { const v = yy + Math.sin(i * .17) * 6; i === -56 ? ctx.moveTo(i, v) : ctx.lineTo(i, v); } ctx.stroke(); }
  } else if (tipo === 'arvore') {
    ctx.fillRect(-8, 0, 16, 52); ctx.fillStyle = '#3f8f4f'; for (const [a, b, r] of [[0, -28, 32], [-22, -8, 24], [22, -8, 24]]) { ctx.beginPath(); ctx.arc(a, b, r, 0, 7); ctx.fill(); }
  } else if (tipo === 'casa') {
    ctx.beginPath(); ctx.moveTo(-58, -4); ctx.lineTo(0, -54); ctx.lineTo(58, -4); ctx.closePath(); ctx.fill(); ctx.fillRect(-40, -6, 80, 54); ctx.fillStyle = '#FFD166'; ctx.fillRect(-13, 12, 26, 36);
  } else if (tipo === 'encosta') {
    ctx.beginPath(); ctx.moveTo(-60, 46); ctx.lineTo(-60, -44); ctx.lineTo(56, 46); ctx.closePath(); ctx.fill(); for (const [a, b, r] of [[6, -22, 11], [34, 2, 14], [54, 28, 9]]) { ctx.beginPath(); ctx.arc(a, b, r, 0, 7); ctx.fill(); }
  } else { ctx.font = '900 130px Poppins'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText('!', 0, 8); }
  if (proib) { ctx.strokeStyle = '#D92B2B'; ctx.lineWidth = 14; ctx.beginPath(); ctx.moveTo(-64, -64); ctx.lineTo(64, 64); ctx.stroke(); }
  ctx.restore();
}
/** clarão que liga a capa (primeiros 0,8 s) à cena */
export function clarao(ctx, t, t0) {
  const a = 1 - clamp((t - t0) / .35); if (a <= 0 || t < t0) return;
  ctx.save(); ctx.globalAlpha = a; ctx.fillStyle = '#fffbe6'; ctx.fillRect(0, 0, W, H); ctx.restore();
}

/** "Previsto x Aconteceu": o que o canal avisou e, logo abaixo, o que se confirmou */
export function confronto(ctx, d, t0, t1, tReal, t, y = 270) {
  const some = 1 - clamp((t - t1) / .3); if (t < t0 || some <= 0) return;
  const x = 60, w = W - 120, h = 262;
  const cartao = (yy, ini, cor, tinta, rot, quando, texto) => {
    const a = clamp((t - ini) / .3) * some; if (a <= 0) return;
    const e = backOut(clamp((t - ini) / .45));
    ctx.save(); ctx.globalAlpha = clamp(a * 1.3); ctx.translate(W / 2, yy + h / 2); ctx.scale(e, e); ctx.translate(-W / 2, -(yy + h / 2));
    ctx.shadowColor = 'rgba(0,0,0,.45)'; ctx.shadowBlur = 36; ctx.shadowOffsetY = 12;
    pilula(ctx, x, yy, w, h, 40); ctx.fillStyle = 'rgba(18,46,67,.96)'; ctx.fill();
    ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0; ctx.lineWidth = 8; ctx.strokeStyle = cor; ctx.stroke();
    pilula(ctx, x, yy, w, 88, 40); ctx.fillStyle = cor; ctx.fill();
    ctx.textBaseline = 'middle'; ctx.fillStyle = tinta; ctx.textAlign = 'left'; ctx.font = '900 50px Poppins'; ctx.fillText(rot, x + 40, yy + 47);
    ctx.textAlign = 'right'; ctx.font = '800 44px Barlow'; ctx.fillText(quando, x + w - 40, yy + 47);
    let f = 62, partes;                 // até 2 linhas, na maior letra que couber
    do { f -= 2; ctx.font = `700 ${f}px Poppins`; partes = ['']; for (const p of String(texto).split(' ')) { const c = (partes[partes.length - 1] + ' ' + p).trim(); if (ctx.measureText(c).width > w - 80 && partes[partes.length - 1]) partes.push(p); else partes[partes.length - 1] = c; } } while (partes.length > 2 && f > 34);
    ctx.textAlign = 'left'; ctx.fillStyle = BRANCO;
    partes.forEach((l, i) => ctx.fillText(l, x + 40, yy + 176 + (i - (partes.length - 1) / 2) * (f + 12)));
    ctx.restore();
  };
  cartao(y, t0, AMARELO, INK, 'AVISAMOS', d.avisamos_quando || '', d.avisamos);
  cartao(y + h + 34, tReal, '#D92B2B', BRANCO, 'ACONTECEU', d.aconteceu_quando || '', d.aconteceu);
}
