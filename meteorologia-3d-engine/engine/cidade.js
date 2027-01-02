// cidade.js — cidade low poly em forma de maquete (diorama) com corte frontal.
// A face da frente (z = FRENTE) é um corte do terreno: mostra as camadas do
// solo, o bueiro, a galeria pluvial e o lençol freático.
import * as THREE from 'three';
import { Lote, matriz, rng, clamp, lerp } from './nucleo.js';

export const L = {
  X0: -34, X1: 34, ZT: -64, FRENTE: 14, FUNDO: -5.5,
  rua: [-4, 4], calcE: [-6, -4], calcD: [4, 6],
  cruz: [-6.5, -1], rioZ: [-35, -27], ribeirinha: [-48, -35], margem: [-27, -22],
  baixada: -0.8, rioFundo: -2.6, rioNormal: -1.55,
  galeria: { x: -1.6, y: -2.35, r: .85 },
  bueiro: { x: -3.72, z: 13.1, w: .5, d: .95 },
  shaft: { x0: -4.05, x1: -3.39, yTopo: -.52, yBase: -2.65 },
};

const COR = {
  asfalto: '#3d4247', faixa: '#f2efe6', calcada: '#c9c3b6', meioFio: '#a9a499', grama: '#6fae5a',
  grama2: '#5d9a4b', terra: '#7a4f33', subsolo: '#9a6b45', rocha: '#6e6a66', brita: '#8f8c86',
  concreto: '#bdb8ad', tronco: '#6b4a32', copa: ['#4f9a4a', '#5fae52', '#3f8743', '#77b85d'],
  predio: ['#f2d7b6', '#e9b8a0', '#cfe0e8', '#f5e6c8', '#d9c7e6', '#bfe0cf', '#f0c9c0', '#e8e2d4'],
  telhado: ['#c4553c', '#b8473a', '#9e4a3a', '#d06a45'], janela: '#2f4a5e', montanha: ['#5f8a5a', '#6e9862', '#577f55', '#7aa16a'],
};

function arvore(lote, x, z, s, r, y = 0) {
  const h = 1.2 * s;
  lote.add(new THREE.CylinderGeometry(.12 * s, .16 * s, h, 6), COR.tronco, matriz(x, y + h / 2, z));
  const cor = COR.copa[Math.floor(r() * COR.copa.length)];
  lote.add(new THREE.IcosahedronGeometry(.95 * s, 0), cor, matriz(x, y + h + .55 * s, z, r(), r(), 0, 1, 1.15, 1));
  lote.add(new THREE.IcosahedronGeometry(.62 * s, 0), cor, matriz(x + .35 * s, y + h + 1.15 * s, z - .2 * s, r(), r(), 0));
}

let JAN = null;   // janelas acesas/apagadas ficam num lote próprio (brilham à noite)
function predio(lote, x, z, w, d, h, r, y = 0) {
  const cor = COR.predio[Math.floor(r() * COR.predio.length)];
  lote.caixa(w, h, d, x, y + h / 2, z, cor);
  lote.caixa(w + .3, .35, d + .3, x, y + h + .17, z, '#e9e4da');
  // janelas (faixas escuras nas quatro faces)
  const andares = Math.max(1, Math.floor((h - 1) / 3));
  for (let a = 0; a < andares; a++) {
    const yy = y + 2 + a * 3;
    if (yy > y + h - .8) break;
    const nW = Math.max(1, Math.floor(w / 2.2)), nD = Math.max(1, Math.floor(d / 2.2));
    const jl = () => (JAN ? (r() < .45 ? JAN.acesas : JAN.apagadas) : lote);
    for (let i = 0; i < nW; i++) {
      const xx = x - w / 2 + (i + .5) * w / nW;
      jl().caixa(1.0, 1.25, .1, xx, yy, z + d / 2 + .02, COR.janela);
      jl().caixa(1.0, 1.25, .1, xx, yy, z - d / 2 - .02, COR.janela);
    }
    for (let i = 0; i < nD; i++) {
      const zz = z - d / 2 + (i + .5) * d / nD;
      jl().caixa(.1, 1.25, 1.0, x + w / 2 + .02, yy, zz, COR.janela);
      jl().caixa(.1, 1.25, 1.0, x - w / 2 - .02, yy, zz, COR.janela);
    }
  }
  if (r() < .35) lote.caixa(1.4, 1.2, 1.4, x + w * .2, y + h + .9, z - d * .2, '#d8d2c6');
}

function casa(lote, x, z, r, y = 0, ry = 0) {
  const w = 3.2 + r() * 1.4, d = 3.4 + r() * 1.2, h = 2.6 + r() * .8;
  const cor = COR.predio[Math.floor(r() * COR.predio.length)];
  const m = (dx, dy, dz) => new THREE.Vector3(dx, dy, dz).applyAxisAngle(new THREE.Vector3(0, 1, 0), ry);
  let v = m(0, 0, 0);
  lote.caixa(w, h, d, x + v.x, y + h / 2, z + v.z, cor, ry);
  // telhado de duas águas: prisma triangular
  const tri = new THREE.CylinderGeometry(1, 1, d + .5, 3, 1);
  const tc = COR.telhado[Math.floor(r() * COR.telhado.length)];
  lote.add(tri, tc, matriz(x, y + h + .55, z, Math.PI / 2, ry, Math.PI / 2, 1.05, 1, w / 1.7));
  v = m(0, 0, d / 2 + .02);
  lote.caixa(.8, 1.6, .08, x + v.x, y + .8, z + v.z, '#6b4a32', ry);
  v = m(w * .28, 0, d / 2 + .03);
  lote.caixa(.8, .8, .08, x + v.x, y + 1.6, z + v.z, COR.janela, ry);
}

function montanha(lote, x, z, raio, alt, r) {
  const g = new THREE.ConeGeometry(raio, alt, 7, 3);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const y = p.getY(i);
    if (y < alt / 2 - .01) { p.setX(i, p.getX(i) * (1 + (r() - .5) * .35)); p.setZ(i, p.getZ(i) * (1 + (r() - .5) * .35)); p.setY(i, y + (r() - .5) * alt * .08); }
  }
  lote.add(g, COR.montanha[Math.floor(r() * COR.montanha.length)], matriz(x, alt / 2 - 1.5, z, 0, r() * 3, 0));
}

export function carro(cor) {
  const g = new THREE.Group();
  const lote = new Lote();
  lote.caixa(1.9, .62, 4.0, 0, .62, 0, cor);
  lote.caixa(1.7, .55, 2.1, 0, 1.2, -.2, cor);
  lote.caixa(1.72, .42, 1.9, 0, 1.21, -.2, '#2c4256');       // vidros
  lote.caixa(1.92, .18, .12, 0, .55, 2.0, '#e8e8e8');
  lote.caixa(.4, .16, .06, -.62, .78, 2.02, '#fff7c4'); lote.caixa(.4, .16, .06, .62, .78, 2.02, '#fff7c4');
  lote.caixa(.4, .16, .06, -.62, .78, -2.02, '#d8473c'); lote.caixa(.4, .16, .06, .62, .78, -2.02, '#d8473c');
  for (const [x, z] of [[-.9, 1.25], [.9, 1.25], [-.9, -1.3], [.9, -1.3]])
    lote.add(new THREE.CylinderGeometry(.36, .36, .3, 10), '#222', matriz(x, .36, z, 0, 0, Math.PI / 2));
  const mesh = lote.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .45, metalness: .15 }));
  g.add(mesh);
  return g;
}

/** veículo de emergência genérico (sem marca de órgão) com giroflex */
export function viatura() {
  const g = carro('#f4f4f0'), lz = [];
  g.add(new THREE.Mesh(new THREE.BoxGeometry(1.94, .2, 4.02).translate(0, .66, 0), new THREE.MeshStandardMaterial({ color: '#F07D1A', roughness: .5 })));
  g.add(new THREE.Mesh(new THREE.BoxGeometry(1.3, .08, .36).translate(0, 1.52, -.1), new THREE.MeshStandardMaterial({ color: '#22303c' })));
  for (const s of [-1, 1]) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(.5, .2, .32).translate(s * .36, 1.64, -.1), new THREE.MeshBasicMaterial({ color: s < 0 ? '#ff2a1f' : '#ffb020', fog: false }));
    const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: brilho(), color: s < 0 ? '#ff3b2a' : '#ffb84a', blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, fog: false }));
    halo.position.set(s * .36, 1.66, .1); g.add(m, halo); lz.push([m, halo]);
  }
  const luz = new THREE.PointLight('#ff6a2a', 0, 16, 1.4); luz.position.set(0, 2.4, 1.2); g.add(luz);
  g.userData.piscar = (t) => {
    lz.forEach(([m, h], i) => {
      const f = Math.max(0, Math.sin(t * 9 + i * Math.PI)) ** .6;
      m.material.color.set(i ? '#ffb020' : '#ff2a1f').multiplyScalar(.35 + .9 * f); h.scale.setScalar(.6 + 2.6 * f); h.material.opacity = .9 * f;
    });
    luz.color.set(Math.sin(t * 9) > 0 ? '#ff3b2a' : '#ffb84a'); luz.intensity = 26 * Math.abs(Math.sin(t * 9));
  };
  return g;
}
let _brilho = null;
export function brilho() {
  if (_brilho) return _brilho;
  const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(.3, 'rgba(255,255,255,.45)'); g.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return (_brilho = new THREE.CanvasTexture(c));
}

function agua(cor, w, d, seg, opacidade = .82) {
  const geo = new THREE.PlaneGeometry(w, d, seg, Math.max(2, Math.round(seg * d / w)));
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshPhysicalMaterial({ color: cor, transparent: true, opacity: opacidade, roughness: .12, metalness: 0, envMapIntensity: .9, flatShading: true, clearcoat: .6, clearcoatRoughness: .1 });
  const m = new THREE.Mesh(geo, mat);
  m.receiveShadow = true;
  m.userData.base = Float32Array.from(geo.attributes.position.array);
  return m;
}
/** ondulação determinística da superfície (vértices na CPU, barato) */
export function ondular(m, t, amp = .05, vel = 1) {
  const p = m.geometry.attributes.position, b = m.userData.base;
  for (let i = 0; i < p.count; i++) {
    const x = b[i * 3], z = b[i * 3 + 2];
    p.array[i * 3 + 1] = amp * (Math.sin(x * .9 + t * 2.1 * vel) * .6 + Math.sin(z * 1.3 - t * 1.7 * vel) * .4 + Math.sin((x + z) * 2.7 + t * 3.1 * vel) * .2);
  }
  p.needsUpdate = true;
  m.geometry.computeVertexNormals();
}

// ----------------------------------------------------- face do corte
function faceCorte(grupo) {
  const F = L.FRENTE + .005, x0 = L.X0, x1 = L.X1, yb = L.FUNDO;
  const furos = (shape) => {
    const g = L.galeria, s = L.shaft;
    const h1 = new THREE.Path(); h1.absarc(g.x, g.y, g.r, 0, Math.PI * 2, true); shape.holes.push(h1);
    const h2 = new THREE.Path();
    const xc = g.x - g.r - .04;   // a ligação para antes do anel: furos não podem se sobrepor
    h2.moveTo(s.x0, s.yTopo); h2.lineTo(s.x0, s.yBase); h2.lineTo(xc, s.yBase); h2.lineTo(xc, s.yBase + .5);
    h2.lineTo(s.x1, s.yBase + .5); h2.lineTo(s.x1, s.yTopo); h2.lineTo(s.x0, s.yTopo);
    shape.holes.push(h2);
  };
  const faixa = (ya, yb2, xa, xb, cor, comFuros) => {
    const sh = new THREE.Shape();
    sh.moveTo(xa, yb2); sh.lineTo(xb, yb2); sh.lineTo(xb, ya); sh.lineTo(xa, ya); sh.lineTo(xa, yb2);
    if (comFuros) furos(sh);
    const m = new THREE.Mesh(new THREE.ShapeGeometry(sh, 24), new THREE.MeshStandardMaterial({ color: cor, roughness: .95, flatShading: true }));
    m.position.z = F; m.receiveShadow = true;
    grupo.add(m); return m;
  };
  // Tudo que cruza o bueiro/galeria (x entre -6 e 1) leva os furos.
  faixa(-.6, -3.4, x0, -6, COR.terra, false);        // solo natural (permeável)
  faixa(-.6, -3.4, -6, 34, COR.subsolo, true);       // sob o asfalto: compactado
  faixa(0, -.6, x0, -6, '#5b3a22', false);           // horizonte orgânico do parque
  faixa(-.25, -.6, -6, 34, COR.brita, true);         // base de brita da pavimentação
  faixa(-3.4, yb, x0, x1, COR.rocha, false);
  // garganta do bueiro: da grade (superfície) até o poço
  const gar = new THREE.Mesh(new THREE.PlaneGeometry(L.shaft.x1 - L.shaft.x0, -L.shaft.yTopo + .01), new THREE.MeshBasicMaterial({ color: '#2a2d30' }));
  gar.position.set((L.shaft.x0 + L.shaft.x1) / 2, L.shaft.yTopo / 2, F + .012); grupo.add(gar);
  // lençol freático (faixa azulada, translúcida)
  const lf = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, 1.0), new THREE.MeshBasicMaterial({ color: '#3d7fb0', transparent: true, opacity: .32, depthWrite: false }));
  lf.position.set(0, -3.9, F + .01); grupo.add(lf);
  // pedrinhas e raízes no corte (detalhe)
  const r = rng(7), lote = new Lote();
  for (let i = 0; i < 260; i++) {
    const x = x0 + r() * (x1 - x0), y = -.7 - r() * 4.6;
    const perto = (Math.abs(x - L.galeria.x) < 1.2 && Math.abs(y - L.galeria.y) < 1.2) || (x > L.shaft.x0 - .2 && x < L.shaft.x1 + .2 && y > L.shaft.yBase - .2);
    if (perto) continue;
    lote.add(new THREE.IcosahedronGeometry(.07 + r() * .12, 0), r() < .5 ? '#7d6a5a' : '#5a4a40', matriz(x, y, F + .02, 0, 0, 0, 1, .7, .3));
  }
  for (let i = 0; i < 40; i++) {
    const x = x0 + 1 + r() * (-7 - x0), y = -.15 - r() * .9;
    lote.add(new THREE.BoxGeometry(.03, .35 + r() * .5, .02), '#d9c3a0', matriz(x, y, F + .02, 0, 0, (r() - .5) * 1.4));
  }
  grupo.add(lote.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true }), false));

  // laterais e fundo da maquete (sem tampa frontal: o corte é a face acima)
  const lado = new THREE.MeshStandardMaterial({ color: COR.subsolo, roughness: .95, side: THREE.DoubleSide });
  const ld = L.FRENTE - L.ZT, alt = -yb;
  for (const x of [x0, x1]) { const p = new THREE.Mesh(new THREE.PlaneGeometry(ld, alt), lado); p.rotation.y = Math.PI / 2; p.position.set(x, yb / 2, (L.FRENTE + L.ZT) / 2); grupo.add(p); }
  const fundo = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, alt), lado); fundo.position.set(0, yb / 2, L.ZT); grupo.add(fundo);
  const base = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, ld), lado); base.rotation.x = Math.PI / 2; base.position.set(0, yb, (L.FRENTE + L.ZT) / 2); grupo.add(base);
}

// ----------------------------------------------------------- drenagem
function drenagem(grupo) {
  const g = L.galeria, s = L.shaft, F = L.FRENTE;
  const conc = new THREE.MeshStandardMaterial({ color: '#9c9a95', roughness: .8, side: THREE.DoubleSide, flatShading: true });
  const escuro = new THREE.MeshStandardMaterial({ color: '#3c3f42', roughness: .9, side: THREE.BackSide });
  // galeria: tubo de concreto que vai do corte até o rio
  const comp = F - L.margem[0] + 2;
  const tubo = new THREE.Mesh(new THREE.CylinderGeometry(g.r, g.r, comp, 28, 1, true), escuro);
  tubo.rotation.x = Math.PI / 2; tubo.position.set(g.x, g.y, F - comp / 2); grupo.add(tubo);
  const anel = new THREE.Mesh(new THREE.RingGeometry(g.r - .02, g.r + .16, 32), conc);
  anel.position.set(g.x, g.y, F + .02); grupo.add(anel);
  // poço do bueiro (caixa aberta) + ligação até a galeria
  const caixaInt = (w, h, d, x, y, z) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), escuro); m.position.set(x, y, z); grupo.add(m); return m; };
  const sw = s.x1 - s.x0, sh = s.yTopo - s.yBase;
  caixaInt(sw, sh, 1.2, (s.x0 + s.x1) / 2, (s.yTopo + s.yBase) / 2, F - .6);
  caixaInt(s.x1 - (g.x - g.r * .6) + .02, .5, 1.2, (s.x1 + g.x - g.r * .6) / 2, s.yBase + .25, F - .6);
  // emenda escura entre a ligação e o anel da galeria (na face)
  const em = new THREE.Mesh(new THREE.PlaneGeometry(.5, .5), new THREE.MeshBasicMaterial({ color: '#3c3f42' }));
  em.position.set(g.x - g.r - .04 + .2, s.yBase + .25, F + .004); grupo.add(em);
  // moldura de concreto do poço na face
  const mold = new Lote();
  mold.caixa(.12, sh + .1, .06, s.x0 - .06, (s.yTopo + s.yBase) / 2, F + .03, '#a8a59e');
  mold.caixa(.12, sh - .5, .06, s.x1 + .06, (s.yTopo + s.yBase + .5) / 2, F + .03, '#a8a59e');
  mold.caixa(s.x1 - (g.x - g.r * .6) + .1, .1, .06, (s.x1 + g.x - g.r * .6) / 2 + .05, s.yBase - .05, F + .03, '#a8a59e');
  grupo.add(mold.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true }), false));

  // grades dos bueiros (sarjeta dos dois lados, várias ao longo da rua)
  const grade = new Lote();
  for (const z of [L.bueiro.z, 3, -9.5, -17]) for (const x of [L.bueiro.x, -L.bueiro.x]) {
    grade.caixa(L.bueiro.w + .1, .06, L.bueiro.d + .1, x, .01, z, '#2a2c2e');
    for (let i = 0; i < 6; i++) grade.caixa(L.bueiro.w, .07, .05, x, .03, z - L.bueiro.d / 2 + .08 + i * .16, '#55595d');
  }
  grupo.add(grade.malha(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .5, metalness: .6 }), false));

  // água dentro da galeria: plano horizontal ao longo do tubo
  const aguaTubo = new THREE.Mesh(new THREE.PlaneGeometry(1, comp), new THREE.MeshStandardMaterial({ color: '#3c87b5', transparent: true, opacity: .9, roughness: .1, side: THREE.DoubleSide }));
  aguaTubo.rotation.x = -Math.PI / 2; aguaTubo.position.set(g.x, g.y, F - comp / 2); grupo.add(aguaTubo);
  // seção da água na face (segmento de círculo, refeito a cada quadro)
  const secao = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: '#4a9fd0', transparent: true, opacity: .92 }));
  secao.position.z = F + .03; grupo.add(secao);
  // coluna d'água caindo no poço
  const queda = new THREE.Mesh(new THREE.BoxGeometry(.34, 1, .5), new THREE.MeshBasicMaterial({ color: '#58aee0', transparent: true, opacity: .75 }));
  queda.position.set((s.x0 + s.x1) / 2, 0, F - .3); grupo.add(queda);
  const fundoPoco = new THREE.Mesh(new THREE.BoxGeometry(sw - .04, 1, 1.1), new THREE.MeshBasicMaterial({ color: '#3c87b5', transparent: true, opacity: .85 }));
  fundoPoco.position.set((s.x0 + s.x1) / 2, 0, F - .6); grupo.add(fundoPoco);

  // lixo que entope a grade (aparece na cena dos bueiros)
  const lixo = new THREE.Group();
  const lr = rng(31), cores = ['#e94f37', '#f6c445', '#3a86c8', '#7ac74f', '#f3f3f3', '#8e6c4a', '#c45ab3'];
  for (let i = 0; i < 22; i++) {
    const tipo = lr();
    const geo = tipo < .35 ? new THREE.CylinderGeometry(.05, .05, .24, 7) : tipo < .7 ? new THREE.BoxGeometry(.2, .05, .16) : new THREE.IcosahedronGeometry(.1, 0);
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: cores[i % cores.length], roughness: .6, flatShading: true }));
    m.position.set(L.bueiro.x + (lr() - .5) * .7, .06 + lr() * .14, L.bueiro.z + (lr() - .5) * 1.1);
    m.rotation.set(lr() * 3, lr() * 3, lr() * 3);
    m.castShadow = true;
    m.userData.alvo = m.position.clone();
    m.userData.de = new THREE.Vector3(m.position.x + 1.5 + lr() * 2, .06, m.position.z - 3 - lr() * 4);
    lixo.add(m);
  }
  grupo.add(lixo);

  return { aguaTubo, secao, queda, fundoPoco, lixo };
}

// --------------------------------------------------------------- cidade
function coqueiro(lote, x, z, r, y = 0) {
  const h = 4 + r() * 1.5, inc = (r() - .5) * .3;
  lote.add(new THREE.CylinderGeometry(.1, .16, h, 6), '#8a6a45', matriz(x, y + h / 2, z, 0, 0, inc));
  const tx = x - Math.sin(inc) * h, ty = y + h;
  for (let i = 0; i < 6; i++) lote.add(new THREE.BoxGeometry(.35, .06, 2.0), i % 2 ? '#3f8743' : '#5fae52', matriz(tx + Math.sin(i) * .6, ty - .2, z + Math.cos(i) * .6, -.35, i * 1.05, 0));
}

// Ponte Hercílio Luz (Florianópolis) em low poly: duas torres, as correntes
// em curva entre elas, os pendurais e o tabuleiro ligando a ilha ao continente.
function ponteHercilioLuz(lote, r) {
  const x = 8, z0 = -22.5, z1 = -50, zA = -30, zB = -42, yD = 3.2, hT = 17;
  const cinza = '#c9ced4', escuro = '#7d858e';
  lote.caixa(3.4, .45, z0 - z1, x, yD, (z0 + z1) / 2, escuro);
  lote.caixa(3.0, .47, z0 - z1, x, yD + .02, (z0 + z1) / 2, '#4a4f55');
  for (const zt of [zA, zB]) {
    for (const dx of [-1.5, 1.5]) lote.add(new THREE.BoxGeometry(.5, hT, .7), cinza, matriz(x + dx, hT / 2 - 1.5, zt, 0, 0, -dx * .02));
    for (const h of [yD + 1.2, hT * .55, hT - 2.2]) lote.caixa(3.4, .35, .5, x, h, zt, cinza);
    lote.caixa(2.2, 1.6, 2.2, x, -1.0, zt, '#9a958b');
  }
  // correntes (catenária) e pendurais
  const yCabo = zz => {
    if (zz > zA) return lerp(yD + 1, hT - 1.6, (z0 - zz) / (z0 - zA));
    if (zz < zB) return lerp(hT - 1.6, yD + 1, (zB - zz) / (zB - z1));
    const u = (zz - zA) / (zB - zA);
    return yD + 1.1 + (hT - 1.6 - yD - 1.1) * Math.pow(2 * u - 1, 2);
  };
  for (const dx of [-1.55, 1.55]) {
    let prev = null;
    for (let zz = z0; zz >= z1 - .01; zz -= .9) {
      const p = new THREE.Vector3(x + dx, yCabo(zz), zz);
      if (prev) {
        const len = p.distanceTo(prev), c = p.clone().add(prev).multiplyScalar(.5);
        const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), p.clone().sub(prev).normalize());
        lote.add(new THREE.CylinderGeometry(.13, .13, len, 5), cinza, new THREE.Matrix4().compose(c, q, new THREE.Vector3(1, 1, 1)));
      }
      const hp = yCabo(zz) - yD;
      if (hp > .8) lote.add(new THREE.CylinderGeometry(.03, .03, hp, 4), cinza, matriz(x + dx, yD + hp / 2, zz));
      prev = p;
    }
  }
  // casario na ilha, atrás da ponte
  for (let xx = -30; xx < 31; xx += 4.5) if (Math.abs(xx - x) > 4) {
    const h = 2.5 + r() * 6;
    lote.caixa(3.2, h, 3.2, xx + r(), h / 2 - .3, -52.5 - r() * 2, COR.predio[Math.floor(r() * COR.predio.length)]);
  }
}

export function criarCidade(scene, opts = {}) {
  const floripa = opts.cenario === 'floripa';
  const pao = opts.cenario === 'rio-orla';
  const orla = pao || floripa || opts.cenario === 'litoral';   // litoral: praia e coqueiros, sem cartão-postal
  JAN = { acesas: new Lote(), apagadas: new Lote() };
  const grupo = new THREE.Group();
  scene.add(grupo);
  const r = rng(2026);
  const chao = new Lote();      // superfícies de chão
  const obj = new Lote();       // prédios, casas, árvores
  const F = L.FRENTE, X0 = L.X0, X1 = L.X1;

  // --- terreno da cidade (y=0) entre a margem e a frente
  const zc0 = L.margem[1], zc1 = F;
  const lenC = zc1 - zc0, midC = (zc0 + zc1) / 2;
  chao.caixa(X1 - X0, .5, lenC, 0, -.25, midC, COR.concreto);            // base urbana
  // parque (permeável) na frente à esquerda
  chao.caixa(-6 - X0, .52, F - 0, (X0 - 6) / 2, -.24, F / 2, COR.grama);
  for (let i = 0; i < 18; i++) chao.caixa(1.6 + r() * 2, .53, 1.4 + r() * 2, X0 + 2 + r() * (-10 - X0), -.24, 1.5 + r() * 11, COR.grama2);
  // caminho de terra no parque
  chao.caixa(1.2, .535, F - 1, -14, -.24, F / 2, '#c9a77a');
  // rua principal e cruzamento
  chao.caixa(8, .5, F - L.margem[0], 0, -.24, (F + L.margem[0]) / 2, COR.asfalto);
  chao.caixa(X1 - X0, .5, L.cruz[1] - L.cruz[0], 0, -.239, (L.cruz[0] + L.cruz[1]) / 2, COR.asfalto);
  for (let z = F - 2; z > L.margem[0]; z -= 4) if (z > L.cruz[1] + 1 || z < L.cruz[0] - 1) chao.caixa(.18, .51, 2, 0, -.235, z, COR.faixa);
  for (let x = X0 + 2; x < X1; x += 4) if (Math.abs(x) > 5) chao.caixa(2, .51, .18, x, -.235, (L.cruz[0] + L.cruz[1]) / 2, COR.faixa);
  for (let i = 0; i < 6; i++) chao.caixa(.5, .512, 4.2, -2.5 + i, -.234, L.cruz[1] + 2.4, COR.faixa);   // faixa de pedestre
  // calçadas elevadas (meio-fio de 15 cm)
  for (const [a, b] of [L.calcE, L.calcD]) {
    for (const [z0, z1] of [[L.cruz[1], F], [L.margem[1], L.cruz[0]]]) {
      chao.caixa(b - a, .65, z1 - z0, (a + b) / 2, -.175, (z0 + z1) / 2, COR.calcada);
      const xm = a < 0 ? b : a;
      chao.caixa(.14, .66, z1 - z0, xm, -.17, (z0 + z1) / 2, COR.meioFio);
    }
  }
  // praça de concreto na frente à direita (impermeável)
  chao.caixa(X1 - 6, .52, F - L.cruz[1], (X1 + 6) / 2, -.24, (F + L.cruz[1]) / 2, '#d4cfc4');
  // margens rebaixadas e bairro ribeirinho (baixada)
  const B = L.baixada;
  chao.caixa(X1 - X0, .6, L.margem[1] - L.margem[0], 0, B - .3, (L.margem[0] + L.margem[1]) / 2, orla ? '#ead49c' : COR.grama);   // areia na orla
  if (!orla) chao.caixa(X1 - X0, .6, L.ribeirinha[1] - L.ribeirinha[0], 0, B - .3, (L.ribeirinha[0] + L.ribeirinha[1]) / 2, '#8fb36a');
  // muro de contenção entre a cidade e a margem
  chao.caixa(X1 - X0, -B + .1, .4, 0, B / 2, L.margem[1], '#a49f94');
  // leito do rio
  chao.caixa(X1 - X0, .4, L.rioZ[1] - L.rioZ[0], 0, L.rioFundo - .2, (L.rioZ[0] + L.rioZ[1]) / 2, '#6b5a45');
  for (const z of L.rioZ) chao.add(new THREE.BoxGeometry(X1 - X0, 2.2, 1.6), '#7d6b52', matriz(0, (L.rioFundo + B) / 2, z + (z === L.rioZ[0] ? .6 : -.6), z === L.rioZ[0] ? -.6 : .6, 0, 0));
  // terreno dos morros (atrás)
  chao.caixa(X1 - X0, .6, L.ribeirinha[0] - L.ZT, 0, -.3, (L.ribeirinha[0] + L.ZT) / 2, '#6e9862');
  // ponte
  if (!orla) {
  chao.caixa(9, .6, L.rioZ[1] - L.rioZ[0] + 6, 0, .1, (L.rioZ[0] + L.rioZ[1]) / 2, '#b9b3a6');
  chao.caixa(8, .62, L.rioZ[1] - L.rioZ[0] + 6, 0, .1, (L.rioZ[0] + L.rioZ[1]) / 2, COR.asfalto);
  for (const x of [-4.4, 4.4]) chao.caixa(.25, .9, L.rioZ[1] - L.rioZ[0] + 6, x, .75, (L.rioZ[0] + L.rioZ[1]) / 2, '#e9e4da');
  for (const z of [-33.5, -28.5]) chao.caixa(1.2, 2.6, 1.2, 0, -1.2, z, '#a39d90');
  }

  // --- prédios: quarteirões entre o cruzamento e a margem
  const quarteiroes = [
    [X0 + 1, -7, L.margem[1] + 1, L.cruz[0] - 1], [7, X1 - 1, L.margem[1] + 1, L.cruz[0] - 1],
  ];
  for (const [xa, xb, za, zb] of quarteiroes) {
    for (let x = xa + 2.5; x < xb - 2; x += 6.2) for (let z = za + 2.5; z < zb - 2; z += 6.4) {
      const perto = Math.min(Math.abs(x), 30) / 30;
      const h = 5 + r() * 9 + (1 - perto) * 10;
      predio(obj, x + (r() - .5) * .6, z, 4.6 + r(), 4.6 + r() * .8, h, r);
    }
  }
  // prédios da frente à direita (atrás da praça)
  predio(obj, 13, 3.5, 5, 5, 14, r); predio(obj, 20, 4, 5.5, 6, 20, r); predio(obj, 27, 3, 5, 5, 11, r);
  predio(obj, 15.5, 10, 4, 3.5, 6, r);
  // casas no bairro ribeirinho (na baixada)
  if (!orla) for (let x = X0 + 3; x < X1 - 2; x += 6.5) for (const z of [-38.5, -44]) if (Math.abs(x) > 6) casa(obj, x + (r() - .5), z + (r() - .5), r, B, (r() - .5) * .3);
  // casinhas no parque/fundo à esquerda
  casa(obj, -24, 9, r); casa(obj, -30, 4, r);

  // árvores (as da calçada da direita podem ser soltas, para balançar no vento)
  const vivas = [];
  for (let i = 0; i < 16; i++) arvore(obj, X0 + 2 + r() * (-9 - X0), 1 + r() * 11, .9 + r() * .5, r);
  for (let z = F - 3; z > L.margem[1] + 2; z -= 7) { if (z > L.cruz[0] - 1 && z < L.cruz[1] + 1) continue; if (z < -1) arvore(obj, -5.4, z, .75, r, .15); if (opts.vivas && z - 2 > -4) { const l = new Lote(); arvore(l, 0, 0, 1.05, r, 0); vivas.push([l, [5.2, .15, z - 2]]); } else arvore(obj, 5.4, z - 2, .75, r, .15); }
  for (let x = X0 + 2; x < X1; x += 5) if (Math.abs(x) > 6) { if (orla && !floripa) coqueiro(obj, x + r(), -23.2 - r() * 1.5, r, B); else if (floripa) arvore(obj, x + r(), -24 - r(), .8, r, B); else arvore(obj, x + r(), (L.margem[0] + L.margem[1]) / 2, .8, r, B); }
  if (floripa) ponteHercilioLuz(obj, r);
  if (pao) {   // Pão de Açúcar e Morro da Urca saindo da baía, com o bondinho
    const morro = new THREE.SphereGeometry(1, 9, 7); const pp = morro.attributes.position;
    for (let i = 0; i < pp.count; i++) { const k = 1 + (r() - .5) * .08; pp.setXYZ(i, pp.getX(i) * k, pp.getY(i), pp.getZ(i) * k); }
    obj.add(morro, '#6f8f6a', matriz(7, -1, -52, 0, .4, -.12, 5.2, 15, 5.6));
    obj.add(new THREE.SphereGeometry(1, 9, 7), '#5f8a5a', matriz(-4, -1.5, -48, 0, 0, 0, 7.5, 7.5, 6.5));
    obj.add(new THREE.SphereGeometry(1, 8, 6), '#6e9862', matriz(-12, -1.5, -45.5, 0, 0, 0, 5, 3.2, 4));
    for (const [a, b] of [[[-4, 5.8, -48], [7, 13.6, -52]], [[-12, 1.6, -45.5], [-4, 5.8, -48]]]) {
      const A = new THREE.Vector3(...a), Bv = new THREE.Vector3(...b), len = A.distanceTo(Bv);
      const m = new THREE.Matrix4().lookAt(A, Bv, new THREE.Vector3(0, 1, 0));
      const q = new THREE.Quaternion().setFromRotationMatrix(m);
      const c = A.clone().add(Bv).multiplyScalar(.5);
      obj.add(new THREE.CylinderGeometry(.03, .03, len, 4).rotateX(Math.PI / 2), '#3a3a3a', new THREE.Matrix4().compose(c, q, new THREE.Vector3(1, 1, 1)));
      const cab = A.clone().lerp(Bv, .55);
      obj.add(new THREE.BoxGeometry(.7, .55, .7), '#e94f37', matriz(cab.x, cab.y - .45, cab.z));
    }
  }
  for (let i = 0; i < 14; i++) arvore(obj, X0 + r() * (X1 - X0), L.ribeirinha[0] - 1 - r() * 10, 1 + r() * .6, r, 0);
  // montanhas
  for (let i = 0; i < 9; i++) montanha(obj, X0 - 6 + i * 9 + r() * 4, -56 - r() * 6, 8 + r() * 6, 14 + r() * 16, r);
  for (let i = 0; i < 6; i++) montanha(obj, X0 - 2 + i * 13 + r() * 5, -62 - r() * 5, 10 + r() * 6, 24 + r() * 14, r);
  // postes
  for (const z of [3.2, -9, -18]) for (const x of [-5.7, 5.7]) {
    obj.add(new THREE.CylinderGeometry(.06, .08, 4.6, 6), '#55595d', matriz(x, 2.3, z));
    obj.caixa(.9, .1, .22, x - Math.sign(x) * .4, 4.6, z, '#55595d');
  }

  const matChao = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .92, metalness: 0, envMapIntensity: .4 });
  const mChao = chao.malha(matChao, false); grupo.add(mChao);
  const mObj = obj.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .8 }), true); grupo.add(mObj);
  const matJanela = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .35, emissive: '#ffcf7a', emissiveIntensity: 0 });
  grupo.add(JAN.acesas.malha(matJanela, false));
  grupo.add(JAN.apagadas.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .35 }), false));
  JAN = null;
  const arvVivas = vivas.map(([l, base]) => { const m = l.malha(new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: .8 }), true); m.matrixAutoUpdate = false; m.userData.base = base; m.matrix.setPosition(...base); grupo.add(m); return m; });

  faceCorte(grupo);
  const dren = drenagem(grupo);

  // --- águas
  const rio = agua('#3f7f8f', X1 - X0, L.ribeirinha[1] - L.ribeirinha[0] + L.rioZ[1] - L.rioZ[0] + 20, 40, .9);
  rio.position.set(0, L.rioNormal, (L.ribeirinha[0] + L.margem[1]) / 2); grupo.add(rio);
  const rua = agua('#4d8790', X1 - X0, F - L.margem[1], 46, .74);
  rua.position.set(0, -1, (F + L.margem[1]) / 2); grupo.add(rua);
  // lâmina de água no corte (mostra a profundidade do alagamento na face)
  const laminaFace = new THREE.Mesh(new THREE.PlaneGeometry(X1 - X0, 1), new THREE.MeshBasicMaterial({ color: '#5a8a92', transparent: true, opacity: .6, depthWrite: false }));
  laminaFace.position.set(0, 0, F + .04); grupo.add(laminaFace);
  // filme de água escorrendo no asfalto (cena da impermeabilização)
  const filme = new THREE.Mesh(new THREE.PlaneGeometry(8, F - L.margem[1]), new THREE.MeshStandardMaterial({ color: '#7fb4d0', transparent: true, opacity: 0, roughness: .05, depthWrite: false }));
  filme.rotation.x = -Math.PI / 2; filme.position.set(0, .015, (F + L.margem[1]) / 2); grupo.add(filme);
  // infiltração: frente de umidade descendo no corte do parque
  const umido = new THREE.Mesh(new THREE.PlaneGeometry(-6 - X0, 1), new THREE.MeshBasicMaterial({ color: '#2a1a10', transparent: true, opacity: .45, depthWrite: false }));
  umido.position.set((X0 - 6) / 2, 0, F + .03); grupo.add(umido);

  // caixa de 1 m² (pluviômetro didático)
  const pluv = new THREE.Group();
  const vidro = new THREE.Mesh(new THREE.BoxGeometry(1, .6, 1), new THREE.MeshStandardMaterial({ color: '#dff4ff', transparent: true, opacity: .22, roughness: .05, depthWrite: false }));
  vidro.position.y = .3; pluv.add(vidro);
  const arestas = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, .6, 1)), new THREE.LineBasicMaterial({ color: '#ffffff' }));
  arestas.position.y = .3; pluv.add(arestas);
  const aguaPluv = new THREE.Mesh(new THREE.BoxGeometry(.98, 1, .98), new THREE.MeshStandardMaterial({ color: '#3d98d6', transparent: true, opacity: .85, roughness: .1 }));
  pluv.add(aguaPluv);
  const borda = new THREE.Mesh(new THREE.RingGeometry(.74, .8, 4, 1), new THREE.MeshBasicMaterial({ color: '#FFD166', transparent: true, opacity: .9 }));
  borda.rotation.set(-Math.PI / 2, 0, Math.PI / 4); borda.position.y = .02; pluv.add(borda);
  pluv.position.set(-6.75, .02, 8.6); pluv.visible = false; grupo.add(pluv);

  // veículos
  const cores = ['#d8473c', '#f2f2f2', '#3a6fb0', '#f0b94d', '#5a6b78', '#2f8f6f'];
  const carros = cores.map(c => { const g = carro(c); g.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); grupo.add(g); return g; });

  return { grupo, rio, rua, laminaFace, filme, umido, dren, pluv, aguaPluv, carros, matChao, matJanela, vivas: arvVivas };
}

/** atualiza água do corte da galeria: nível 0..1 (vazia..cheia) */
export function nivelGaleria(c, nivel, t) {
  const g = L.galeria, n = clamp(nivel, 0, 1);
  const y = g.y - g.r + 2 * g.r * n;
  const meia = Math.sqrt(Math.max(0, g.r * g.r - (y - g.y) ** 2));
  c.dren.aguaTubo.visible = n > .02 && n < .98;
  c.dren.aguaTubo.scale.x = Math.max(.01, 2 * meia - .02);
  c.dren.aguaTubo.position.y = y;
  // segmento de círculo
  const sh = new THREE.Shape();
  const ang = Math.asin(clamp((y - g.y) / g.r, -1, 1));
  sh.absarc(g.x, g.y, g.r - .01, -Math.PI - ang, ang, false);
  sh.lineTo(g.x - meia, y);
  c.dren.secao.geometry.dispose();
  c.dren.secao.geometry = new THREE.ShapeGeometry(sh, 32);
  c.dren.secao.visible = n > .01;
}
