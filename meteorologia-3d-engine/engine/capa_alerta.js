// capa_alerta.js — capa EXCLUSIVA dos alertas (não é usada por previsão nem por
// vídeo educativo). Camadas: cidade 3D sob temporal tingida na cor do grau ->
// raio -> título gigante -> Bia e Bira recortados do 3D com contorno de adesivo
// -> selo do grau, número do aviso, onde e até quando.
// Tudo que importa fica entre y=240 e y=1680: é o recorte 3:4 da grade do perfil.
import * as THREE from 'three';
import { W, H } from './nucleo.js';

const TINTA = '#0B1826';
const PALETA = {
  vermelho:   { fundo: ['#2a0308', '#a80f1d', '#ff3b30'], forte: '#E3202B', texto: '#ffffff', titulo: '#FFE14A' },
  laranja:    { fundo: ['#2b1002', '#c24a05', '#ff9d1e'], forte: '#FF7A00', texto: TINTA, titulo: '#FFE14A' },
  amarelo:    { fundo: ['#2b2202', '#b98a04', '#ffd83a'], forte: '#FFD21F', texto: TINTA, titulo: '#FFE14A' },
  preventivo: { fundo: ['#04182b', '#0d5a8c', '#4fc3f7'], forte: '#A7D8EE', texto: TINTA, titulo: '#A7E8FF' },
};

function pil(ctx, x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }
/** maior corpo (px) em que o texto cabe na largura */
function caber(ctx, txt, larg, max, min, fonte = '900', fam = 'Poppins') {
  let f = max; ctx.font = `${fonte} ${f}px ${fam}`;
  while (f > min && ctx.measureText(txt).width > larg) { f -= 2; ctx.font = `${fonte} ${f}px ${fam}`; }
  return f;
}
/** título em até 3 linhas: escolhe a quebra que dá as letras maiores */
function quebrar(ctx, titulo, larg, altura) {
  const p = titulo.toUpperCase().split(/\s+/).filter(Boolean);
  let melhor = null;
  const testar = linhas => {
    const teto = Math.min(270, altura / linhas.length / .98);
    const f = linhas.map(l => caber(ctx, l, larg, teto, 60));
    // cada linha enche a largura, mas sem uma ficar mais que 1,7x a outra
    const m = Math.min(...f); const fs = f.map(v => Math.min(v, m * 1.7));
    const nota = fs.reduce((s, v, i) => s + v * linhas[i].length, 0) / p.join('').length;
    if (!melhor || nota > melhor.nota) melhor = { nota, linhas, fs };
  };
  testar([p.join(' ')]);
  for (let i = 1; i < p.length; i++) {
    testar([p.slice(0, i).join(' '), p.slice(i).join(' ')]);
    for (let j = i + 1; j < p.length; j++) testar([p.slice(0, i).join(' '), p.slice(i, j).join(' '), p.slice(j).join(' ')]);
  }
  return melhor;
}
function tela() { const c = document.createElement('canvas'); c.width = W; c.height = H; return c; }

function raio(ctx, x0, y0, x1, y1, semente, larg) {
  let s = semente; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const pts = [[x0, y0]]; const n = 8;
  for (let i = 1; i < n; i++) pts.push([x0 + (x1 - x0) * i / n + (r() - .5) * 150, y0 + (y1 - y0) * i / n + (r() - .5) * 30]);
  pts.push([x1, y1]);
  const traco = (ps, w) => { ctx.lineWidth = w; ctx.beginPath(); ps.forEach(([a, b], i) => i ? ctx.lineTo(a, b) : ctx.moveTo(a, b)); ctx.stroke(); };
  ctx.save(); ctx.lineJoin = 'miter'; ctx.lineCap = 'round';
  ctx.shadowColor = '#fff6c8'; ctx.shadowBlur = 60; ctx.strokeStyle = 'rgba(255,240,180,.75)'; traco(pts, larg * 2.4);
  ctx.shadowBlur = 24; ctx.strokeStyle = '#ffffff'; traco(pts, larg);
  ctx.restore();
}
function triangulo(ctx, x, y, s) {
  ctx.save(); ctx.translate(x, y); ctx.lineJoin = 'round';
  ctx.beginPath(); ctx.moveTo(0, -s * .56); ctx.lineTo(s * .62, s * .46); ctx.lineTo(-s * .62, s * .46); ctx.closePath();
  ctx.lineWidth = s * .2; ctx.strokeStyle = TINTA; ctx.stroke(); ctx.fillStyle = '#FFE14A'; ctx.fill();
  ctx.fillStyle = TINTA; ctx.font = `900 ${Math.round(s * .74)}px Poppins`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText('!', 0, s * .12);
  ctx.restore();
}
function zebra(ctx, y, h, cor) {
  ctx.save(); ctx.beginPath(); ctx.rect(0, y, W, h); ctx.clip();
  ctx.fillStyle = cor; ctx.fillRect(0, y, W, h); ctx.fillStyle = TINTA;
  for (let x = -h * 2; x < W + h; x += h * 1.7) { ctx.beginPath(); ctx.moveTo(x, y + h); ctx.lineTo(x + h, y); ctx.lineTo(x + h * 1.85, y); ctx.lineTo(x + h * .85, y + h); ctx.closePath(); ctx.fill(); }
  ctx.restore();
}

export function capaAlerta(M3D, gl, saida, ctx, t, s) {
  const { E, mundo, tema } = M3D, { scene, camera, renderer } = mundo;
  const P = PALETA[s.grau] || PALETA.laranja;
  const nomes = Object.keys(E.elenco), raizes = nomes.map(n => E.elenco[n].raiz);
  const cam = (p, a, fov) => { camera.position.set(...p); camera.fov = fov; camera.updateProjectionMatrix(); camera.lookAt(...a); };
  const render = () => { renderer.render(scene, camera); };

  // 1) fundo: a cidade 3D do canal, sem os personagens, em contra-plongée
  tema.atualizar(t);
  raizes.forEach(r => { r.visible = false; }); E.raio.visible = false;
  cam([-1.2, 1.5, 13.5], [-1.5, 7.2, -14], 58); render();
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1;
  ctx.filter = 'contrast(1.25) blur(1.5px)'; ctx.drawImage(gl, 0, 0, W, H); ctx.filter = 'none';
  // cor do grau por cima da cidade (o que o olho vê primeiro na grade)
  let g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, P.fundo[0]); g.addColorStop(.42, P.fundo[1]); g.addColorStop(.72, P.fundo[2]); g.addColorStop(1, P.fundo[1]);
  ctx.globalCompositeOperation = 'color'; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  ctx.globalCompositeOperation = 'hard-light'; ctx.globalAlpha = .78; ctx.fillRect(0, 0, W, H);
  ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1;
  // clarão atrás da dupla
  g = ctx.createRadialGradient(W / 2, 1180, 60, W / 2, 1180, 760);
  g.addColorStop(0, 'rgba(255,248,214,.85)'); g.addColorStop(.45, 'rgba(255,226,150,.28)'); g.addColorStop(1, 'rgba(255,226,150,0)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  g = ctx.createLinearGradient(0, 0, 0, 900); g.addColorStop(0, 'rgba(6,14,24,.86)'); g.addColorStop(.6, 'rgba(6,14,24,.42)'); g.addColorStop(1, 'rgba(6,14,24,0)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, 900);
  if (s.raio) { raio(ctx, 90, -20, 210, 1120, 77, 13); raio(ctx, 1010, -20, 905, 1050, 4242, 13); }

  // 2) título gigante
  const q = quebrar(ctx, s.titulo, W - 100, 420);
  // letras mais altas quando sobra espaço (título curto numa linha só)
  const AREA = 400, alt = q.fs.reduce((a, v) => a + v * .94, 0), est = Math.min(1.45, Math.max(1, AREA / alt));
  let y = 478 + Math.max(0, (AREA - alt * est) / 2);
  ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic'; ctx.lineJoin = 'round';
  q.linhas.forEach((ln, i) => {
    const f = q.fs[i]; y += f * .79 * est; ctx.font = `900 ${f}px Poppins`;
    ctx.save(); ctx.translate(W / 2, y); ctx.scale(1, est);
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = 26; ctx.shadowOffsetY = 16;
    ctx.lineWidth = f * .2; ctx.strokeStyle = TINTA; ctx.strokeText(ln, 0, 0); ctx.restore();
    ctx.fillStyle = (q.linhas.length === 1 || i === q.linhas.length - 1) ? P.titulo : '#ffffff'; ctx.fillText(ln, 0, 0); ctx.restore();
    y += f * .15 * est;
  });

  // 3) dupla recortada do 3D: cor e máscara em renders separados
  const [A, B] = nomes, px = { [A]: -5.4, [B]: -4.52 };
  const visiveis = scene.children.filter(o => o.visible);
  const olho = new THREE.Vector3(-4.96, 1.75, 13.2);
  const tp = 2.6;   // instante sem piscada
  nomes.forEach((n, i) => E.posarP(n, tp, {
    pos: [px[n], 8.8], rumo: i ? -.16 : .16, andar: 0, fase: 0, olhar: olho,
    gestos: {},
    boca: i ? .15 : .75, chiado: 0, humor: { ergue: .75, angulo: -.7, sorriso: -.35 }, inclinar: 0, aceno: 0, y: .15 }));
  E.clima(.12, 0); renderer.shadowMap.needsUpdate = true;
  cam([-4.96, 1.72, 13.2], [-4.96, 1.72, 8.8], 47);
  raizes.forEach(r => { r.visible = true; });
  const cor = tela(), masc = tela(), cc = cor.getContext('2d'), mc = masc.getContext('2d', { willReadFrequently: true });
  render(); cc.drawImage(gl, 0, 0, W, H);
  const luzes = new Set([mundo.hemi, mundo.sol, mundo.sol.target, mundo.raio]);
  visiveis.forEach(o => { if (!raizes.includes(o) && !luzes.has(o)) o.visible = false; });
  const fog = scene.fog, fundo = scene.background; scene.fog = null; scene.background = new THREE.Color('#000000');
  scene.overrideMaterial = new THREE.MeshBasicMaterial({ color: '#ffffff', side: THREE.DoubleSide, toneMapped: false, fog: false });
  render(); mc.drawImage(gl, 0, 0, W, H);
  scene.overrideMaterial = null; scene.fog = fog; scene.background = fundo;
  visiveis.forEach(o => { o.visible = true; }); raizes.forEach(r => { r.visible = true; });
  const id = mc.getImageData(0, 0, W, H), d = id.data;
  for (let i = 0; i < d.length; i += 4) { d[i + 3] = d[i]; d[i] = d[i + 1] = d[i + 2] = 255; }
  mc.putImageData(id, 0, 0);
  cc.globalCompositeOperation = 'destination-in'; cc.drawImage(masc, 0, 0);
  // contorno branco de adesivo + sombra
  const dy = 235, dx = s.numero ? -128 : 0, YB = 1440;   // abre espaço para o número à direita
  const borda = tela(), bc = borda.getContext('2d');
  for (let k = 0; k < 32; k++) { const an = k / 32 * Math.PI * 2; bc.drawImage(masc, Math.cos(an) * 13, Math.sin(an) * 13); }
  ctx.save(); ctx.beginPath(); ctx.rect(0, 0, W, YB); ctx.clip();
  ctx.save(); ctx.shadowColor = 'rgba(4,10,18,.7)'; ctx.shadowBlur = 46; ctx.shadowOffsetY = 18; ctx.drawImage(borda, dx, dy); ctx.restore();
  ctx.save(); ctx.filter = 'saturate(1.22) contrast(1.06) brightness(1.04)'; ctx.drawImage(cor, dx, dy); ctx.restore();
  ctx.restore();

  // 4) selo do grau
  const selo = s.selo.toUpperCase();
  ctx.save(); ctx.translate(W / 2, 385); ctx.rotate(-.035);
  const fs = caber(ctx, selo, 700, 92, 48), sw = ctx.measureText(selo).width + 230;
  ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = 28; ctx.shadowOffsetY = 12;
  pil(ctx, -sw / 2, -72, sw, 144, 30); ctx.fillStyle = P.forte; ctx.fill(); ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0;
  ctx.lineWidth = 10; ctx.strokeStyle = '#ffffff'; ctx.stroke();
  triangulo(ctx, -sw / 2 + 92, 4, 104);
  ctx.font = `900 ${fs}px Poppins`; ctx.fillStyle = P.texto; ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillText(selo, -sw / 2 + 176, 6);
  ctx.restore();

  // 5) número do próprio aviso (só quando existe)
  if (s.numero) {
    ctx.save(); ctx.translate(893, 1262); ctx.rotate(.06);
    ctx.shadowColor = 'rgba(0,0,0,.5)'; ctx.shadowBlur = 26; ctx.shadowOffsetY = 12;
    pil(ctx, -160, -122, 320, 244, 40); ctx.fillStyle = TINTA; ctx.fill(); ctx.shadowColor = 'transparent'; ctx.shadowOffsetY = 0;
    ctx.lineWidth = 9; ctx.strokeStyle = P.titulo; ctx.stroke(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    const fr = caber(ctx, s.numero.rotulo, 278, 46, 28, '800', 'Barlow'); ctx.font = `800 ${fr}px Barlow`; ctx.fillStyle = '#ffffff'; ctx.fillText(s.numero.rotulo, 0, -82);
    const fn = caber(ctx, s.numero.valor, 280, 136, 70); ctx.fillStyle = P.titulo; ctx.font = `900 ${fn}px Poppins`; ctx.fillText(s.numero.valor, 0, 6);
    ctx.font = '800 54px Barlow'; ctx.fillStyle = '#ffffff'; ctx.fillText(s.numero.unidade, 0, 86); ctx.restore();
  }

  // 6) onde e até quando, na faixa de baixo (dentro do recorte da grade)
  const onde = s.onde.toUpperCase(); let lo = [onde], fo = caber(ctx, onde, W - 90, 92, 40);
  if (fo < 62) {   // nomes longos: duas linhas grandes em vez de uma miúda
    const p = onde.split(' '); let k = 1, m = 1e9;
    for (let i = 1; i < p.length; i++) { const v = Math.max(ctx.measureText(p.slice(0, i).join(' ')).width, ctx.measureText(p.slice(i).join(' ')).width); if (v < m) { m = v; k = i; } }
    lo = [p.slice(0, k).join(' '), p.slice(k).join(' ')]; fo = Math.min(...lo.map(l => caber(ctx, l, W - 90, 70, 36)));
  }
  const alto = lo.length > 1 ? 66 : 0, yb = YB, hb = (s.ate ? 236 : 160) + alto;
  ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = 30; ctx.fillStyle = TINTA; ctx.fillRect(0, yb, W, hb); ctx.restore();
  zebra(ctx, yb - 26, 30, P.forte === '#A7D8EE' ? '#A7D8EE' : '#FFE14A'); zebra(ctx, yb + hb - 4, 30, P.forte === '#A7D8EE' ? '#A7D8EE' : '#FFE14A');
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.font = `900 ${fo}px Poppins`; ctx.fillStyle = '#ffffff';
  lo.forEach((l, i) => ctx.fillText(l, W / 2, yb + (lo.length > 1 ? 70 + i * 74 : 83)));
  if (s.ate) { const fa = caber(ctx, s.ate, W - 120, 72, 40, '800', 'Barlow'); ctx.font = `800 ${fa}px Barlow`; ctx.fillStyle = P.titulo; ctx.fillText(s.ate, W / 2, yb + 176 + alto); }
  ctx.font = '800 52px Barlow'; ctx.fillStyle = '#ffffff'; ctx.lineWidth = 12; ctx.strokeStyle = TINTA;
  ctx.strokeText('@' + E.handle, W / 2, 1788); ctx.fillText('@' + E.handle, W / 2, 1788);
  if (s.simulacao) { ctx.save(); ctx.translate(W / 2, 1120); ctx.rotate(-.35); ctx.font = '900 150px Poppins'; ctx.lineWidth = 18; ctx.strokeStyle = TINTA; ctx.strokeText('SIMULAÇÃO', 0, 0); ctx.fillStyle = '#ffffff'; ctx.fillText('SIMULAÇÃO', 0, 0); ctx.restore(); }
  ctx.restore();
  M3D._ja = false;
  return saida.toDataURL('image/jpeg', .93);
}
