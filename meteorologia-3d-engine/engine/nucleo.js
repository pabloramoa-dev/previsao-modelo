// nucleo.js — renderer, céu, luzes, câmera e utilidades de tempo.
// Tudo é função do tempo t (segundos): o mesmo t sempre gera o mesmo quadro,
// então o vídeo pode ser renderizado quadro a quadro em qualquer máquina.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

export const W = 1080, H = 1920;

// ---------------------------------------------------------------- tempo
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a, b, k) => a + (b - a) * k;
export const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
export const easeIO = x => { x = clamp(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
export const easeOut = x => { x = clamp(x); return 1 - Math.pow(1 - x, 3); };
export const backOut = x => { x = clamp(x); const c = 1.70158, c3 = c + 1; return 1 + c3 * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
export const ramp = (t, a, b) => smooth((t - a) / (b - a));
/** janela suave: sobe em [a, a+f], desce em [b-f, b] */
export const janela = (t, a, b, f = .4) => ramp(t, a, a + f) * (1 - ramp(t, b - f, b));

/** chaves [[t, v], ...] (v número ou array) com interpolação easeIO */
export function chaves(t, ks, fn = easeIO) {
  if (t <= ks[0][0]) return ks[0][1];
  for (let i = 1; i < ks.length; i++) {
    if (t <= ks[i][0]) {
      const [t0, a] = ks[i - 1], [t1, b] = ks[i];
      const k = fn((t - t0) / (t1 - t0));
      return Array.isArray(a) ? a.map((v, j) => lerp(v, b[j], k)) : lerp(a, b, k);
    }
  }
  return ks[ks.length - 1][1];
}

export function rng(seed) {      // mulberry32 determinístico
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ------------------------------------------- geometria com cor por vértice
// Junta milhares de peças estáticas (prédios, árvores, calçadas) num único
// draw call: essencial para renderizar rápido sem GPU.
export class Lote {
  constructor() { this.gs = []; }
  add(geo, cor, mat4) {
    const g = geo.index ? geo.toNonIndexed() : geo.clone();
    if (mat4) g.applyMatrix4(mat4);
    const c = new THREE.Color(cor);
    const n = g.attributes.position.count, arr = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) { arr[i * 3] = c.r; arr[i * 3 + 1] = c.g; arr[i * 3 + 2] = c.b; }
    g.setAttribute('color', new THREE.BufferAttribute(arr, 3));
    for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'color'].includes(k)) g.deleteAttribute(k);
    this.gs.push(g);
    return this;
  }
  caixa(w, h, d, x, y, z, cor, ry = 0) {
    const m = new THREE.Matrix4().compose(new THREE.Vector3(x, y, z),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(0, ry, 0)), new THREE.Vector3(1, 1, 1));
    return this.add(new THREE.BoxGeometry(w, h, d), cor, m);
  }
  malha(material, sombra = true) {
    const geo = mergeGeometries(this.gs, false);
    geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, material);
    m.castShadow = sombra; m.receiveShadow = true;
    return m;
  }
}
export const matriz = (x, y, z, rx = 0, ry = 0, rz = 0, sx = 1, sy = 1, sz = 1) =>
  new THREE.Matrix4().compose(new THREE.Vector3(x, y, z),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz)), new THREE.Vector3(sx, sy, sz));

// --------------------------------------------------------------- mundo
export function criarMundo(canvas, escala = 1) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !(globalThis.SEM_AA), preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(1);
  renderer.setSize(Math.round(W * escala), Math.round(H * escala), false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, W / H, 0.1, 600);

  // reflexos baratos: ambiente de estúdio pré-filtrado (sem GPU dedicada)
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = .55;

  // céu em degradê (esfera invertida)
  const ceuMat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: { topo: { value: new THREE.Color('#3f8fd6') }, base: { value: new THREE.Color('#cfe9f5') }, flash: { value: 0 } },
    vertexShader: 'varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `uniform vec3 topo; uniform vec3 base; uniform float flash; varying vec3 vP;
      void main(){ float h = clamp(vP.y*1.6+.25,0.,1.); vec3 c = mix(base, topo, pow(h,.8));
      c = mix(c, vec3(.92,.95,1.), flash); gl_FragColor = vec4(c,1.); }`
  });
  const ceu = new THREE.Mesh(new THREE.SphereGeometry(450, 32, 16), ceuMat);
  scene.add(ceu);
  scene.fog = new THREE.Fog('#cfe9f5', 60, 260);

  const hemi = new THREE.HemisphereLight('#dff1ff', '#5d6b4a', 1.1);
  scene.add(hemi);
  const sol = new THREE.DirectionalLight('#fff1d6', 2.6);
  sol.position.set(-30, 55, 35);
  sol.castShadow = true;
  sol.shadow.mapSize.set(escala < 1 ? 1024 : 2048, escala < 1 ? 1024 : 2048);
  const sc = sol.shadow.camera; sc.left = -45; sc.right = 45; sc.top = 55; sc.bottom = -45; sc.near = 10; sc.far = 160;
  sol.shadow.bias = -0.0004; sol.shadow.normalBias = 0.03; sol.shadow.radius = 3;
  scene.add(sol, sol.target);
  const raio = new THREE.PointLight('#cfe0ff', 0, 400, 0);
  raio.position.set(10, 40, -30);
  scene.add(raio);

  return { renderer, scene, camera, ceu, ceuMat, hemi, sol, raio };
}

/** Clima geral: 0 = sol, 1 = temporal. Ajusta céu, névoa e luz. */
export function aplicarClima(m, tempestade, flash = 0) {
  const s = clamp(tempestade);
  const c = (a, b) => new THREE.Color(a).lerp(new THREE.Color(b), s);
  m.ceuMat.uniforms.topo.value.copy(c('#3f8fd6', '#2b3443'));
  m.ceuMat.uniforms.base.value.copy(c('#d6ecf6', '#7d8794'));
  m.ceuMat.uniforms.flash.value = flash * .85;
  m.scene.fog.color.copy(c('#d6ecf6', '#6f7a86'));
  m.scene.fog.near = lerp(70, 25, s); m.scene.fog.far = lerp(280, 150, s);
  m.hemi.color.copy(c('#e3f3ff', '#9aa6b5'));
  m.hemi.groundColor.copy(c('#5d6b4a', '#3c4440'));
  m.hemi.intensity = lerp(1.1, .95, s) + flash * 2.2;
  m.sol.intensity = lerp(2.7, .45, s);
  m.sol.color.copy(c('#fff1d6', '#c9d3e0'));
  m.raio.intensity = flash * 3.5;
  m.scene.environmentIntensity = lerp(.55, .75, s);
}

// --------------------------------------------------------------- câmera
// Planos: {t0, t1, de:{p:[x,y,z], a:[x,y,z], fov}, ate:{...}, curva}
// Entre um plano e o próximo há corte (a transição é desenhada no overlay).
export function camera(m, planos, t) {
  let pl = planos[0];
  for (const p of planos) if (t >= p.t0) pl = p;
  const k = (pl.curva || easeIO)((t - pl.t0) / Math.max(.001, pl.t1 - pl.t0));
  const P = pl.de.p.map((v, i) => lerp(v, pl.ate.p[i], k));
  const A = pl.de.a.map((v, i) => lerp(v, pl.ate.a[i], k));
  const fov = lerp(pl.de.fov || 50, pl.ate.fov || 50, k);
  // "mão" do operador: respiração sutil e determinística
  const tre = pl.tremor ?? .035;
  P[0] += Math.sin(t * .9) * tre + Math.sin(t * 2.3) * tre * .3;
  P[1] += Math.sin(t * 1.1 + 1) * tre * .7;
  A[0] += Math.sin(t * .7 + 2) * tre * .5;
  m.camera.position.set(...P);
  m.camera.fov = fov; m.camera.updateProjectionMatrix();
  m.camera.lookAt(...A);
  return pl;
}

// ----------------------------------------------- céu pela hora do dia
// hora 0..24, nublado 0..1 (cobertura de nuvens), flash 0..1 (raio).
const CEU_HORAS = [
  [0, '#0b1228', '#1f2a52'], [5, '#142042', '#e59a5c'], [6.3, '#3b6fb6', '#f6c792'], [8, '#3a88dc', '#d6ecf7'],
  [16, '#2f86e0', '#d2ebf7'], [17.6, '#3d6fb5', '#f7c27a'], [18.6, '#2e3a78', '#f08a5d'], [19.6, '#151d44', '#4a3f74'], [21, '#0b1228', '#1f2a52'], [24, '#0b1228', '#1f2a52'],
];
export function aplicarCeuHora(m, hora, nublado = 0, flash = 0) {
  let a = CEU_HORAS[0], b = CEU_HORAS[CEU_HORAS.length - 1];
  for (let i = 1; i < CEU_HORAS.length; i++) if (hora <= CEU_HORAS[i][0]) { a = CEU_HORAS[i - 1]; b = CEU_HORAS[i]; break; }
  const k = smooth((hora - a[0]) / Math.max(.01, b[0] - a[0]));
  const topo = new THREE.Color(a[1]).lerp(new THREE.Color(b[1]), k);
  const base = new THREE.Color(a[2]).lerp(new THREE.Color(b[2]), k);
  const ang = (hora - 6) / 12.6 * Math.PI;                 // nasce ~6h, põe ~18h40
  const elev = Math.sin(ang);
  const dia = clamp(elev * 3 + .15);                       // 0 noite .. 1 dia
  const n = clamp(nublado);
  const cinzaT = new THREE.Color('#5d6876').multiplyScalar(lerp(.25, 1, dia));
  const cinzaB = new THREE.Color('#9aa3ad').multiplyScalar(lerp(.3, 1, dia));
  topo.lerp(cinzaT, n * .85); base.lerp(cinzaB, n * .8);
  m.ceuMat.uniforms.topo.value.copy(topo);
  m.ceuMat.uniforms.base.value.copy(base);
  m.ceuMat.uniforms.flash.value = flash * .85;
  m.scene.fog.color.copy(base);
  m.scene.fog.near = lerp(90, 35, n); m.scene.fog.far = lerp(320, 170, n);
  m.sol.position.set(Math.cos(ang) * -70, Math.max(6, elev * 75), 30);
  const quente = new THREE.Color('#ffb36b').lerp(new THREE.Color('#fff4e0'), clamp(elev * 2));
  m.sol.color.copy(quente);
  m.sol.intensity = 3.0 * dia * (1 - .82 * n);
  m.hemi.color.set('#dff1ff').lerp(new THREE.Color('#5a6a9a'), 1 - dia).lerp(new THREE.Color('#a3adb9'), n * .6 * dia);
  m.hemi.groundColor.set('#5d6b4a').multiplyScalar(lerp(.35, 1, dia));
  m.hemi.intensity = lerp(.35, 1.15, dia) + flash * 2.2;
  m.raio.intensity = flash * 3.5;
  m.scene.environmentIntensity = lerp(.18, .6, dia);
  m.renderer.toneMappingExposure = lerp(1.25, 1.05, dia);
  return { dia, elev };
}
