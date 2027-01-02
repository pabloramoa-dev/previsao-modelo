// clima.js — nuvens 3D, chuva com intensidade variável, respingos, raios e
// setas animadas que mostram o caminho da água. Tudo determinístico em t.
import * as THREE from 'three';
import { rng, clamp, lerp } from './nucleo.js';

// ------------------------------------------------------------- nuvens
export function criarNuvens(scene, n = 14) {
  const r = rng(99), grupo = new THREE.Group(), nuvens = [];
  const mat = new THREE.MeshStandardMaterial({ color: '#ffffff', flatShading: true, roughness: 1, transparent: true, opacity: 1, envMapIntensity: .3 });
  for (let i = 0; i < n; i++) {
    const g = new THREE.Group();
    const bolhas = 5 + Math.floor(r() * 4);
    for (let b = 0; b < bolhas; b++) {
      const s = 2.2 + r() * 2.6;
      const m = new THREE.Mesh(new THREE.IcosahedronGeometry(s, 1), mat);
      m.position.set((b - bolhas / 2) * 2.4 + r(), r() * 1.6 + (b % 2) * .8, (r() - .5) * 3);
      m.scale.y = .72;
      g.add(m);
    }
    const base = { x: -60 + r() * 120, y: 20 + r() * 9, z: -50 + r() * 62, v: .35 + r() * .5, s: .8 + r() * .7 };
    g.scale.setScalar(base.s);
    g.userData = base;
    grupo.add(g); nuvens.push(g);
  }
  scene.add(grupo);
  return { grupo, nuvens, mat };
}
export function atualizarNuvens(N, t, tempestade, descida = 0) {
  N.mat.color.set('#ffffff').lerp(new THREE.Color('#4d5663'), clamp(tempestade));
  for (const g of N.nuvens) {
    const u = g.userData;
    let x = u.x + t * u.v * (1 + tempestade);
    x = ((x + 70) % 140 + 140) % 140 - 70;
    g.position.set(x, u.y - descida * 5 * tempestade, u.z);
    g.scale.setScalar(u.s * (1 + tempestade * .45));
  }
}

// --------------------------------------------------------------- chuva
export function criarChuva(scene, N = 5200) {
  const geo = new THREE.BoxGeometry(.018, 1, .018);
  const mat = new THREE.MeshBasicMaterial({ color: '#cfe2f2', transparent: true, opacity: .55, depthWrite: false, fog: true });
  const mesh = new THREE.InstancedMesh(geo, mat, N);
  mesh.frustumCulled = false;
  const r = rng(5), sem = [];
  for (let i = 0; i < N; i++) sem.push([r(), r(), r(), r()]);
  scene.add(mesh);
  // respingos: anéis que abrem no chão
  const rg = new THREE.RingGeometry(.03, .06, 10); rg.rotateX(-Math.PI / 2);
  const resp = new THREE.InstancedMesh(rg, new THREE.MeshBasicMaterial({ color: '#e6f2fb', transparent: true, opacity: .7, depthWrite: false }), 900);
  resp.frustumCulled = false; scene.add(resp);
  return { mesh, sem, N, resp };
}
const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _p = new THREE.Vector3(), _s = new THREE.Vector3(), _e = new THREE.Euler();
/**
 * intensidade 0..1; centro = ponto à frente da câmera; chao(x,z) = altura do
 * chão/água naquele ponto (a gota some ao tocar).
 */
export function atualizarChuva(C, t, intensidade, centro, chao, vento = .18, cam = null) {
  const k = clamp(intensidade);
  const n = Math.floor(C.N * Math.pow(k, .8));
  const raio = 16, topo = 22, vel = 15;
  _q.setFromEuler(_e.set(0, 0, vento));
  let j = 0;
  for (let i = 0; i < n; i++) {
    const [a, b, c, d] = C.sem[i];
    const x = centro.x + (a - .5) * raio * 2, z = centro.z + (b - .5) * raio * 2;
    // gotas coladas na lente viram "colunas" translúcidas: ficam de fora
    if (cam && (x - cam.x) ** 2 + (z - cam.z) ** 2 < 7) continue;
    const y0 = chao(x, z);
    const alt = topo - y0;
    const fase = ((t * vel * (0.85 + d * .3) + c * alt) % alt);
    const y = topo - fase;
    const comp = .55 + k * .6;
    _p.set(x + (topo - y) * vento * .5, y, z);
    if (C.limpa && cam && (_p.x - cam.x) ** 2 + (z - cam.z) ** 2 < 9) continue;   // gota inclinada que passaria na frente da lente
    _s.set(1, comp, 1);
    _m.compose(_p, _q, _s);
    C.mesh.setMatrixAt(j++, _m);
  }
  C.mesh.count = j;
  C.mesh.instanceMatrix.needsUpdate = true;
  C.mesh.material.opacity = .35 + .3 * k;
  // respingos
  const nr = Math.floor(900 * k);
  for (let i = 0; i < nr; i++) {
    const [a, b, c] = C.sem[i * 5 % C.N];
    const per = .45;
    const ph = ((t + c * per) % per) / per;
    const x = centro.x + (a - .5) * 18, z = centro.z + (b - .5) * 18;
    const s = .3 + ph * 2.2;
    _p.set(x, chao(x, z) + .02, z); _s.set(s, 1, s);
    _m.compose(_p, new THREE.Quaternion(), ph > .92 ? _s.set(0, 0, 0) : _s);
    C.resp.setMatrixAt(i, _m);
  }
  C.resp.count = nr;
  C.resp.instanceMatrix.needsUpdate = true;
  C.resp.material.opacity = .55 * k;
}

// ---------------------------------------------------------------- raio
export function criarRaio(scene) {
  const r = rng(13), pts = [];
  let x = 0, y = 34;
  while (y > 6) { pts.push(new THREE.Vector3(x, y, 0)); x += (r() - .5) * 3; y -= 1.5 + r() * 2; }
  const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 60, .16, 5, false);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: '#f4f8ff', fog: false }));
  m.visible = false; scene.add(m);
  return m;
}

// ---------------------------------------------------------------- setas
// Chevrons que deslizam ao longo de uma curva (o "caminho da água").
export function criarSetas(scene, pontos, { n = 8, cor = '#3fd0ff', tam = .5, sempreVisivel = false } = {}) {
  const curva = new THREE.CatmullRomCurve3(pontos.map(p => new THREE.Vector3(...p)));
  const sh = new THREE.Shape();
  sh.moveTo(-.5, -.35); sh.lineTo(0, .15); sh.lineTo(.5, -.35); sh.lineTo(.5, .05); sh.lineTo(0, .55); sh.lineTo(-.5, .05); sh.closePath();
  const geo = new THREE.ShapeGeometry(sh); geo.scale(tam, tam, tam);
  const mat = new THREE.MeshBasicMaterial({ color: cor, transparent: true, opacity: 0, side: THREE.DoubleSide, depthTest: !sempreVisivel, depthWrite: false, fog: false });
  const mesh = new THREE.InstancedMesh(geo, mat, n);
  mesh.frustumCulled = false; mesh.renderOrder = 10;
  scene.add(mesh);
  return { curva, mesh, n, tam };
}
const _up = new THREE.Vector3(), _t = new THREE.Vector3(), _n = new THREE.Vector3(), _b = new THREE.Vector3(), _rot = new THREE.Matrix4();
/** alpha 0..1; normal = para onde a "face" da seta olha (geralmente a câmera) */
export function atualizarSetas(S, t, alpha, cameraPos, vel = .35) {
  S.mesh.material.opacity = clamp(alpha) * .95;
  S.mesh.visible = alpha > .01;
  if (!S.mesh.visible) return;
  for (let i = 0; i < S.n; i++) {
    const u = ((i / S.n + t * vel) % 1 + 1) % 1;
    const p = S.curva.getPointAt(u);
    S.curva.getTangentAt(u, _t);
    _n.subVectors(cameraPos, p).normalize();
    _b.crossVectors(_t, _n).normalize();
    _n.crossVectors(_b, _t).normalize();
    _rot.makeBasis(_b, _t, _n);
    _q.setFromRotationMatrix(_rot);
    const s = Math.sin(u * Math.PI) * 1.1;
    _m.compose(p, _q, _s.set(s, s, s));
    S.mesh.setMatrixAt(i, _m);
  }
  S.mesh.instanceMatrix.needsUpdate = true;
}

// ------------------------------------------------- granizo e detritos
// Pedras de gelo que caem e quicam; folhas/papéis levados pelo vento.
export function criarParticulas(scene, { n = 700, tipo = 'granizo' } = {}) {
  const geo = tipo === 'granizo' ? new THREE.IcosahedronGeometry(.045, 0) : new THREE.PlaneGeometry(.16, .1);
  const mat = tipo === 'granizo'
    ? new THREE.MeshStandardMaterial({ color: '#eef6ff', roughness: .2, transparent: true, opacity: .95, envMapIntensity: 1.2 })
    : new THREE.MeshStandardMaterial({ color: '#6fae52', side: THREE.DoubleSide, roughness: .8 });
  const mesh = new THREE.InstancedMesh(geo, mat, n);
  mesh.frustumCulled = false; mesh.count = 0;
  const r = rng(tipo === 'granizo' ? 71 : 72), sem = [];
  for (let i = 0; i < n; i++) sem.push([r(), r(), r(), r()]);
  scene.add(mesh);
  return { mesh, sem, n, tipo };
}
export function atualizarParticulas(P, t, intensidade, centro, chao, vento = 0) {
  const k = clamp(intensidade), n = Math.floor(P.n * k);
  for (let i = 0; i < n; i++) {
    const [a, b, c, d] = P.sem[i];
    let x = centro.x + (a - .5) * 22, z = centro.z + (b - .5) * 22, y;
    if (P.tipo === 'granizo') {
      const per = 1.6, ph = ((t + c * per) % per) / per;     // cai em 70% do ciclo, quica no resto
      const y0 = chao(x, z);
      if (ph < .7) y = y0 + (1 - ph / .7) * 14;
      else { const q = (ph - .7) / .3; y = y0 + .05 + Math.sin(q * Math.PI) * .35 * (1 - q); }
      _p.set(x + vento * (1 - ph) * 3, y, z); _q.setFromEuler(_e.set(t * 3 + d * 6, t * 2 + c, 0)); _s.set(1, 1, 1);
    } else {
      const per = 3.5, ph = ((t * (.8 + d * .4) + c * per) % per) / per;
      x += (ph - .5) * 26 * Math.max(.3, vento); y = chao(x, z) + .3 + Math.abs(Math.sin(ph * 9 + d * 6)) * 2.5;
      _p.set(x, y, z); _q.setFromEuler(_e.set(t * 4 + d * 9, t * 5 + c * 7, t * 3)); _s.set(1, 1, 1);
    }
    if (P.cam && _p.distanceToSquared(P.cam) < 12) _s.set(0, 0, 0);     // colada na lente taparia o rosto
    _m.compose(_p, _q, _s); P.mesh.setMatrixAt(i, _m);
  }
  P.mesh.count = n; P.mesh.instanceMatrix.needsUpdate = true;
}
