// bira.js — o Bira em 3D, construído a partir do desenho original da rede
// (src/previsao/render/characters/elenco.py e hyperframes/compor.py):
// pele #A96D49, camisa teal #007F87, calça #234B67, tênis claro, cabelo
// #392D32 em tufos, olhos grandes ovais, sobrancelhas grossas, contorno escuro.
//
// Rig: quadril > pernas (coxa, joelho, canela, tornozelo) e tronco > peito >
// ombro > braço > cotovelo > antebraço > punho > mão > dedos (2 falanges).
// Braços por IK de dois ossos com limites articulares e ANTICOLISÃO: o braço,
// a mão e a ponta do dedo nunca entram no tronco, na cabeça ou no pescoço, e a
// mão nunca passa por trás do pescoço. Cada quadro registra a folga mínima
// medida, para o relatório de QA.
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { clamp, lerp, janela, smooth, chaves } from './nucleo.js';

export const ELENCO = {
  bira: { pele: '#A96D49', camisa: '#007F87', calca: '#234B67', tenis: '#F6F2E8', cabelo: '#392D32', logo: '#ffffff', nariz: '#8c5638' },
  bia: { pele: '#C78359', camisa: '#F0B94D', calca: '#234B67', tenis: '#F6F2E8', cabelo: '#392D32', logo: '#122E43', nariz: '#a46a48' },
};
const INK = '#122E43';
const D = { L1: .31, L2: .29, mao: .2, raioBraco: .078, ombro: [.375, 1.5, 0], cabeca: [0, 1.99, 0] };

/** Contorno "de tinta" por casca invertida (inverted hull) via deslocamento na normal. */
function matContorno() {
  const m = new THREE.MeshBasicMaterial({ color: INK, side: THREE.BackSide });
  m.onBeforeCompile = (s) => {
    s.uniforms.esp = { value: .016 };
    s.vertexShader = 'uniform float esp;\n' + s.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n transformed += normalize(normal) * esp;');
  };
  return m;
}

export function criarPersonagem(nome = 'bira', uf = 'RJ') {
  const C = ELENCO[nome];
  const mat = (cor, rough = .6) => new THREE.MeshStandardMaterial({ color: cor, roughness: rough, metalness: 0, envMapIntensity: .5 });
  const M = { pele: mat(C.pele, .55), camisa: mat(C.camisa, .7), calca: mat(C.calca, .8), tenis: mat(C.tenis, .5), cabelo: mat(C.cabelo, .85), branco: mat('#ffffff', .25), tinta: mat(INK, .4), boca: mat('#5b1f1f', .6), lingua: mat('#c0504d', .5), nariz: mat(C.nariz, .55) };
  const hull = matContorno();
  const meshes = [];
  const peca = (geo, m, pai, pos = [0, 0, 0], comContorno = true) => {
    const me = new THREE.Mesh(geo, m);
    // só peças grandes projetam sombra: dedos, olhos e boca não mudam a sombra
    // e cada uma custaria mais um desenho no passe de sombras (CPU, sem GPU)
    if (!geo.boundingSphere) geo.computeBoundingSphere();
    me.position.set(...pos); me.castShadow = geo.boundingSphere.radius > .085; me.receiveShadow = true;
    if (comContorno) { const h = new THREE.Mesh(geo, hull); me.add(h); }
    pai.add(me); meshes.push(me); return me;
  };
  const capsula = (r, comp) => new THREE.CapsuleGeometry(r, comp, 6, 14).translate(0, -comp / 2, 0);

  const raiz = new THREE.Group();          // pés no chão, olha para +z
  const corpo = new THREE.Group();         // escala geral
  corpo.scale.setScalar(.8);
  raiz.add(corpo);
  const quadril = new THREE.Group(); quadril.position.y = .98; corpo.add(quadril);

  // ---- pernas
  const pernas = {};
  for (const [lado, s] of [['E', 1], ['D', -1]]) {
    const coxa = new THREE.Group(); coxa.position.set(s * .145, 0, 0); quadril.add(coxa);
    peca(capsula(.112, .4), M.calca, coxa);
    const joelho = new THREE.Group(); joelho.position.y = -.44; coxa.add(joelho);
    peca(capsula(.1, .38), M.calca, joelho);
    const tornozelo = new THREE.Group(); tornozelo.position.y = -.44; joelho.add(tornozelo);
    peca(new RoundedBoxGeometry(.19, .13, .33, 3, .05), M.tenis, tornozelo, [0, -.045, .06]);
    pernas[lado] = { coxa, joelho, tornozelo };
  }
  // ---- tronco
  const peito = new THREE.Group(); peito.position.y = .02; quadril.add(peito);
  const tronco = peca(new RoundedBoxGeometry(.64, .68, .4, 4, .13), M.camisa, peito, [0, .29, 0]);
  // gola em V e logo da UF (como no desenho)
  const gola = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([new THREE.Vector3(-.1, .6, .2), new THREE.Vector3(0, .5, .205), new THREE.Vector3(.1, .6, .2)]), 12, .011, 6), M.tinta);
  peito.add(gola);
  const cv = document.createElement('canvas'); cv.width = 128; cv.height = 128;
  const cx = cv.getContext('2d'); cx.fillStyle = C.logo; cx.font = 'bold 74px Poppins, Montserrat, sans-serif'; cx.textAlign = 'center'; cx.textBaseline = 'middle'; cx.fillText(uf, 64, 70);
  const logo = new THREE.Mesh(new THREE.PlaneGeometry(.17, .17), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(cv), transparent: true }));
  logo.position.set(.14, .32, .203); peito.add(logo);

  // ---- braços
  const bracos = {};
  for (const [lado, s] of [['E', 1], ['D', -1]]) {
    const ombro = new THREE.Group(); ombro.position.set(s * D.ombro[0], D.ombro[1] - .98 - .02, 0); peito.add(ombro);
    peca(new THREE.SphereGeometry(.095, 14, 10), M.camisa, ombro);
    const sup = new THREE.Group(); ombro.add(sup);
    peca(capsula(D.raioBraco, D.L1 - .02), M.camisa, sup);
    const cot = new THREE.Group(); cot.position.y = -D.L1; sup.add(cot);
    peca(capsula(D.raioBraco * .92, D.L2 - .03), M.camisa, cot);
    const punho = new THREE.Group(); punho.position.y = -D.L2; cot.add(punho);
    // mão: palma + 4 dedos (2 falanges) + polegar
    peca(new RoundedBoxGeometry(.105, .11, .05, 3, .022), M.pele, punho, [0, -.06, 0]);
    const dedos = [];
    for (let i = 0; i < 4; i++) {
      const base = new THREE.Group(); base.position.set((i - 1.5) * .025 * -s, -.112, 0); punho.add(base);
      const c1 = [.042, .046, .043, .036][i], c2 = [.036, .04, .037, .03][i];
      peca(capsula(.0125, c1), M.pele, base, [0, 0, 0], false);
      const f2 = new THREE.Group(); f2.position.y = -c1 - .004; base.add(f2);
      peca(capsula(.0115, c2), M.pele, f2, [0, 0, 0], false);
      dedos.push([base, f2]);
    }
    const pol = new THREE.Group(); pol.position.set(s * .05, -.035, .012); punho.add(pol);
    peca(capsula(.014, .04), M.pele, pol, [0, 0, 0], false);
    const pol2 = new THREE.Group(); pol2.position.y = -.044; pol.add(pol2);
    peca(capsula(.013, .03), M.pele, pol2, [0, 0, 0], false);
    bracos[lado] = { s, ombro, sup, cot, punho, dedos, pol, pol2 };
  }

  // ---- pescoço e cabeça
  const pescoco = new THREE.Group(); pescoco.position.y = .62; peito.add(pescoco);
  peca(new THREE.CylinderGeometry(.085, .09, .16, 14).translate(0, .06, 0), M.pele, pescoco);
  const cabeca = new THREE.Group(); cabeca.position.y = .37; pescoco.add(cabeca);
  const HW = .32, HH = .35, HD = .29, R = .2;
  peca(new RoundedBoxGeometry(HW * 2, HH * 2, HD * 2, 6, R), M.pele, cabeca);
  const sup = (x, y) => {      // z da superfície da cabeça (caixa arredondada)
    const qx = Math.max(Math.abs(x) - (HW - R), 0), qy = Math.max(Math.abs(y) - (HH - R), 0);
    return (HD - R) + Math.sqrt(Math.max(0, R * R - qx * qx - qy * qy));
  };
  for (const s of [-1, 1]) peca(new THREE.SphereGeometry(.068, 12, 10).scale(.7, 1, 1), M.pele, cabeca, [s * .325, -.02, 0]);
  // cabelo: os 4 tufos da frente do desenho + calota de trás
  for (const [x, y, r] of [[-.212, .286, .126], [-.074, .342, .149], [.086, .339, .138], [.212, .268, .112]])
    peca(new THREE.SphereGeometry(r, 16, 12), M.cabelo, cabeca, [x, y - .02, .1]);
  for (const [x, y, z, r] of [[-.2, .24, -.08, .15], [0, .3, -.06, .17], [.2, .24, -.08, .15], [-.16, .16, -.22, .15], [.16, .16, -.22, .15], [0, .2, -.24, .16], [-.26, .1, -.12, .11], [.26, .1, -.12, .11]])
    peca(new THREE.SphereGeometry(r, 14, 10), M.cabelo, cabeca, [x, y, z]);
  if (nome === 'bia') {   // cabelo comprido atrás, tufo extra e presilha teal (como no desenho da Bia)
    peca(new RoundedBoxGeometry(.74, .8, .5, 4, .22), M.cabelo, cabeca, [0, -.1, -.1]);
    peca(new THREE.SphereGeometry(.167, 16, 12), M.cabelo, cabeca, [.3, .3, .02]);
    peca(new THREE.CapsuleGeometry(.018, .1, 4, 8).rotateZ(-1.1), mat('#007F87', .4), cabeca, [.25, .37, .14], false);
  }
  // olhos
  const olhos = [];
  for (const s of [-1, 1]) {
    const x = s * .126, y = .02, z = sup(x, y) - .012;
    const g = new THREE.Group(); g.position.set(x, y, z); cabeca.add(g);
    peca(new THREE.SphereGeometry(1, 20, 14).scale(.066, .081, .03), M.branco, g);
    const pup = new THREE.Group(); pup.position.z = .022; g.add(pup);
    peca(new THREE.SphereGeometry(.032, 14, 10).scale(1, 1, .45), M.tinta, pup, [0, 0, 0], false);
    peca(new THREE.SphereGeometry(.0095, 8, 6), M.branco, pup, [.011, .013, .013], false);
    const palp = peca(new THREE.SphereGeometry(1, 16, 10).scale(.072, .088, .042), M.pele, g, [0, 0, .004], false);
    palp.rotation.x = 0;
    olhos.push({ g, pup, palp });
  }
  // sobrancelhas
  const sobr = [];
  for (const s of [-1, 1]) {
    const b = peca(new THREE.CapsuleGeometry(.017, .1, 4, 8).rotateZ(Math.PI / 2), M.tinta, cabeca, [s * .126, .158, sup(s * .126, .158) + .004], false);
    sobr.push(b);
  }
  // nariz
  peca(new THREE.SphereGeometry(.03, 10, 8).scale(1, 1.2, .8), M.nariz, cabeca, [.012, -.065, sup(0, -.065) + .004], false);
  // boca: sorriso (linha) + abertura (lábio interno e língua)
  const zb = sup(0, -.17);
  const sorriso = new THREE.Mesh(new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(new THREE.Vector3(-.075, 0, 0), new THREE.Vector3(0, -.04, .008), new THREE.Vector3(.075, 0, 0)), 16, .0095, 6), M.tinta);
  const boca = new THREE.Group(); boca.position.set(0, -.165, zb - .005); cabeca.add(boca);
  boca.add(sorriso);
  const abre = new THREE.Group(); boca.add(abre);
  const interna = peca(new THREE.SphereGeometry(1, 18, 12).scale(.06, .045, .02), M.boca, abre, [0, -.012, .004]);
  peca(new THREE.SphereGeometry(1, 12, 8).scale(.035, .016, .012), M.lingua, abre, [0, -.04, .012], false);
  peca(new THREE.BoxGeometry(.07, .012, .01), M.branco, abre, [0, .022, .016], false);

  raiz.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
  return { raiz, corpo, quadril, peito, pescoco, cabeca, pernas, bracos, olhos, sobr, boca, abre, sorriso, interna, qa: { folgaMin: Infinity, correcoes: 0, quadros: 0, piores: [] } };
}

// ================================================================= pose
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const BAIXO = V(0, -1, 0);
const _q = new THREE.Quaternion(), _q2 = new THREE.Quaternion(), _m = new THREE.Matrix4();

// volumes proibidos em coordenadas do personagem (unidades do rig)
const VOL = {
  tronco: { c: V(0, 1.29, 0), h: V(.32, .34, .2), r: .13 },
  pelve: { c: V(0, .8, 0), h: V(.27, .26, .14), r: .1 },
  cabeca: { c: V(0, 1.99, .0), r: V(.36, .41, .34) },
  pescoco: { a: V(0, 1.58, 0), b: V(0, 1.76, 0), r: .1 },
};
function sdBox(p, b) {
  const q = V(Math.abs(p.x - b.c.x) - (b.h.x - b.r), Math.abs(p.y - b.c.y) - (b.h.y - b.r), Math.abs(p.z - b.c.z) - (b.h.z - b.r));
  const out = V(Math.max(q.x, 0), Math.max(q.y, 0), Math.max(q.z, 0)).length();
  return out + Math.min(Math.max(q.x, q.y, q.z), 0) - b.r;
}
function sdElip(p, e) {
  const q = V((p.x - e.c.x) / e.r.x, (p.y - e.c.y) / e.r.y, (p.z - e.c.z) / e.r.z);
  return (q.length() - 1) * Math.min(e.r.x, e.r.y, e.r.z);
}
function sdCap(p, c) {
  const pa = p.clone().sub(c.a), ba = c.b.clone().sub(c.a);
  const h = clamp(pa.dot(ba) / ba.dot(ba));
  return pa.sub(ba.multiplyScalar(h)).length() - c.r;
}
/** folga (distância com sinal) de um ponto do braço ao corpo; negativo = dentro */
export function folga(p) {
  return Math.min(sdBox(p, VOL.tronco), sdBox(p, VOL.pelve), sdElip(p, VOL.cabeca), sdCap(p, VOL.pescoco));
}
function gradiente(p) {
  const e = .005, f0 = folga(p);
  return V(folga(V(p.x + e, p.y, p.z)) - f0, folga(V(p.x, p.y + e, p.z)) - f0, folga(V(p.x, p.y, p.z + e)) - f0).normalize();
}

/** IK de dois ossos no espaço do personagem. Devolve cotovelo e alvo final. */
function ik2(S, T, pole) {
  const L1 = D.L1, L2 = D.L2;
  const dv = T.clone().sub(S);
  let d = dv.length();
  d = clamp(d, .12, L1 + L2 - .002);
  const u = dv.normalize();
  const Tc = S.clone().addScaledVector(u, d);
  const a = (L1 * L1 - L2 * L2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, L1 * L1 - a * a));
  const v = pole.clone().addScaledVector(u, -pole.dot(u)).normalize();
  const E = S.clone().addScaledVector(u, a).addScaledVector(v, h);
  return { E, T: Tc };
}

function amostrasBraco(S, E, T, ponta) {
  const pts = [];
  for (let i = 3; i <= 8; i++) pts.push(S.clone().lerp(E, i / 8));        // ignora o encaixe do ombro
  for (let i = 1; i <= 8; i++) pts.push(E.clone().lerp(T, i / 8));
  for (let i = 1; i <= 4; i++) pts.push(T.clone().lerp(ponta, i / 4));
  return pts;
}

const MARGEM = D.raioBraco + .02;

/**
 * Resolve o braço com anticolisão. alvo/direção no espaço do personagem.
 * Empurra a mão para fora do corpo (frente e lado) até que todo o braço
 * tenha folga ≥ MARGEM. Também impede a mão atrás do pescoço.
 */
function resolverBraco(S, alvo, dirDedo, side, qa) {
  let T = alvo.clone(), corr = 0, E, Tc;
  for (let it = 0; it < 14; it++) {
    // atrás do pescoço / da cabeça: proibido
    if (T.y > 1.4 && T.z < .12) { T.z = .12 + (T.y - 1.4) * .1; corr++; }
    // mão não cruza a linha do corpo por dentro do tronco
    if (side * T.x < .05 && T.z < .3 && T.y > .6 && T.y < 2.3) { T.z = Math.max(T.z, .3); corr++; }
    const pole = V(side * .55, -1, -.45 + (T.y > 1.4 ? .3 : 0)).normalize();
    ({ E, T: Tc } = ik2(S, T, pole));
    // cotovelo nunca dentro do corpo nem muito atrás das costas
    if (side * E.x < .3 || E.z < -.2) {
      const p2 = V(side * 1, -.6, .1).normalize();
      ({ E, T: Tc } = ik2(S, T, p2));
    }
    const ponta = Tc.clone().addScaledVector(dirDedo, D.mao);
    const pts = amostrasBraco(S, E, Tc, ponta);
    let pior = Infinity, pp = null;
    for (const p of pts) { const f = folga(p); if (f < pior) { pior = f; pp = p; } }
    if (pior >= MARGEM) break;
    const g = gradiente(pp);
    g.z = Math.max(g.z, .25); g.normalize();
    T.addScaledVector(g, MARGEM - pior + .015);
    corr++;
  }
  const ponta = Tc.clone().addScaledVector(dirDedo, D.mao);
  let pior = Infinity;
  for (const p of amostrasBraco(S, E, Tc, ponta)) pior = Math.min(pior, folga(p));
  return { E, T: Tc, corr, folga: pior };
}

function curvar(b, curls, abertura = 0) {
  b.dedos.forEach(([f1, f2], i) => {
    const c = curls[i];
    f1.rotation.set(-c * 1.45, 0, (i - 1.5) * abertura * .12 * b.s);
    f2.rotation.set(-c * 1.6, 0, 0);
  });
  const cp = curls[4];
  b.pol.rotation.set(-.35 - cp * .6, 0, b.s * (.55 - cp * .55));
  b.pol2.rotation.set(-cp * .9, 0, 0);
}

const DEDOS = {
  relaxado: [.28, .34, .4, .46, .25],
  aponta: [0, .97, 1, 1, .75],
  aberta: [0, .02, .05, .1, 0],
  firme: [.05, .08, .1, .14, .05],
};

function orientarMao(b, dedoDir, palma, pers) {
  // base desejada no espaço do personagem -> mundo -> local do punho
  const Y = dedoDir.clone().negate().normalize();
  const Z = palma.clone().addScaledVector(Y, -palma.dot(Y)).normalize();
  const X = V().crossVectors(Y, Z).normalize();
  _m.makeBasis(X, Y, Z);
  const qPers = _q.setFromRotationMatrix(_m);
  const qRaiz = pers.raiz.getWorldQuaternion(new THREE.Quaternion());
  const qMundo = qRaiz.multiply(qPers);
  b.cot.updateWorldMatrix(true, false);
  const qCot = b.cot.getWorldQuaternion(new THREE.Quaternion());
  const local = qCot.invert().multiply(qMundo);
  // limite do punho: no máximo ~65° fora da linha do antebraço
  const ang = 2 * Math.acos(clamp(Math.abs(local.w), 0, 1));
  if (ang > 1.13) local.slerp(new THREE.Quaternion(), 1 - 1.13 / ang);
  b.punho.quaternion.copy(local);
}

/** Aplica o braço: S, E, T no espaço do personagem. */
function aplicarBraco(pers, b, E, T) {
  const raiz = pers.raiz;
  raiz.updateWorldMatrix(true, true);
  const toLocal = (obj, pPers) => obj.worldToLocal(raiz.localToWorld(pPers.clone()));
  // ombro -> cotovelo
  const eL = toLocal(b.ombro, E).normalize();
  b.sup.quaternion.setFromUnitVectors(BAIXO, eL);
  b.sup.updateWorldMatrix(true, false);
  const tL = toLocal(b.sup, T).sub(V(0, -D.L1, 0)).normalize();
  b.cot.quaternion.setFromUnitVectors(BAIXO, tL);
}

/**
 * Estado do personagem no tempo t.
 * opts = { pos:[x,z], rumo, andar(0..1), fase, olhar:Vector3 (mundo),
 *          gestos:{E:{tipo, alvo, peso}, D:{...}}, boca, chiado, humor:{...}, inclinar }
 */
export function posar(P, t, o) {
  const raiz = P.raiz;
  raiz.position.set(o.pos[0], o.y || 0, o.pos[1]);
  raiz.rotation.set(0, o.rumo || 0, 0);
  const andar = o.andar || 0, fase = o.fase || 0;
  const resp = Math.sin(t * 2.1) * .5 + .5;

  // pernas e quadril
  P.quadril.position.y = .98 - andar * .03 * Math.abs(Math.cos(fase)) + (1 - andar) * .004 * resp;
  P.quadril.rotation.y = Math.sin(fase) * .08 * andar;
  for (const [lado, s] of [['E', 1], ['D', -1]]) {
    const ph = fase + (s > 0 ? 0 : Math.PI);
    const sw = Math.sin(ph) * .48 * andar;
    const p = P.pernas[lado];
    p.coxa.rotation.x = -sw;
    p.joelho.rotation.x = Math.max(0, Math.cos(ph)) * .75 * andar + .03;
    p.tornozelo.rotation.x = sw * .4 - p.joelho.rotation.x * .3;
  }
  // tronco: respiração, balanço e inclinação para "conversar" com a câmera
  P.peito.rotation.set((o.inclinar || 0) * .12 + andar * .05, -Math.sin(fase) * .1 * andar, Math.sin(t * .8) * .015);
  P.peito.scale.set(1 + resp * .006, 1 + resp * .01, 1 + resp * .008);
  raiz.updateWorldMatrix(true, true);

  // ---- cabeça e olhos
  const alvoOlhar = o.olhar ? raiz.worldToLocal(o.olhar.clone()) : V(0, 1.9, 3);
  const pc = V(0, 1.99 * .8, 0);
  const dl = alvoOlhar.clone().sub(pc);
  let yaw = Math.atan2(dl.x, dl.z), pitch = -Math.atan2(dl.y, Math.hypot(dl.x, dl.z));
  const fala = o.boca || 0;
  const yawC = clamp(yaw * .75, -.85, .85), pitC = clamp(pitch * .7, -.45, .35);
  P.pescoco.rotation.set(pitC * .35, yawC * .35, 0);
  P.cabeca.rotation.set(pitC * .65 + Math.sin(t * 4.3) * .025 * fala - (o.aceno || 0) * .12, yawC * .65 + Math.sin(t * 1.3) * .03, Math.sin(t * .9) * .04 + (o.inclinaCabeca || 0));
  const restoY = clamp(yaw - yawC, -.5, .5), restoP = clamp(pitch - pitC, -.4, .4);
  const sac = (Math.floor(t / 1.3) % 3 - 1) * .006;
  for (const ol of P.olhos) {
    ol.pup.position.x = clamp(restoY * .06 + sac, -.026, .026);
    ol.pup.position.y = clamp(-restoP * .06, -.03, .03);
  }
  // piscar: a cada ~3,7 s (variação determinística)
  const per = 3.7, k = t % per, b = (k < .16 ? Math.sin(k / .16 * Math.PI) : 0) + (o.piscar || 0);
  for (const ol of P.olhos) {
    const v = clamp(b);
    ol.palp.visible = v > .02;
    ol.palp.scale.y = Math.max(.02, v);
    ol.palp.position.y = .081 * (1 - v) * .9;
  }
  // humor: sobrancelhas e sorriso
  const h = Object.assign({ ergue: 0, angulo: 0, sorriso: .6, assimetria: 0 }, o.humor || {});
  P.sobr.forEach((s, i) => {
    const lado = i === 0 ? -1 : 1;
    s.position.y = .158 + h.ergue * .03 + (lado > 0 ? h.assimetria * .03 : 0) + fala * .006;
    s.rotation.z = lado * h.angulo * .35;
  });
  // boca (sincronia labial por amplitude + "chiado" para sons de s/f/x)
  const ch = o.chiado || 0;
  const abertura = clamp(fala * 1.05);
  P.abre.visible = abertura > .06;
  P.abre.scale.set(1 + ch * .25 - abertura * .1, .15 + abertura * 1.05, 1);
  P.sorriso.visible = abertura < .35;
  P.sorriso.scale.set(1, h.sorriso, 1);

  // ---- braços
  const ombroPers = (b) => raiz.worldToLocal(b.ombro.getWorldPosition(V()));
  let folgaQ = Infinity, corrQ = 0;
  for (const lado of ['E', 'D']) {
    const b = P.bracos[lado], s = b.s;
    const S = ombroPers(b).divideScalar(.8);
    const g = (o.gestos && o.gestos[lado]) || { tipo: 'repouso', peso: 0 };
    // repouso (com balanço da caminhada)
    const balanco = -Math.sin(fase + (s > 0 ? Math.PI : 0)) * .16 * andar;
    const rep = { T: V(s * .43, .82 + resp * .01, .03 + balanco), dedo: V(s * .05, -1, balanco * .6).normalize(), palma: V(-s, 0, 0), dedos: DEDOS.relaxado, ab: 0 };
    const ge = gesto(g, S, s, t, raiz, o.boca || 0);
    const w = smooth(g.peso || 0);
    const T = rep.T.clone().lerp(ge.T, w);
    const dedo = rep.dedo.clone().lerp(ge.dedo, w).normalize();
    const palma = rep.palma.clone().lerp(ge.palma, w).normalize();
    const curls = rep.dedos.map((c, i) => lerp(c, ge.dedos[i], w));
    const res = resolverBraco(S, T, dedo, s, P.qa);
    aplicarBraco(P, b, res.E.clone().multiplyScalar(.8), res.T.clone().multiplyScalar(.8));
    orientarMao(b, dedo, palma, P);
    curvar(b, curls, lerp(0, ge.ab, w));
    folgaQ = Math.min(folgaQ, res.folga); corrQ += res.corr;
  }
  P.qa.quadros++; P.qa.correcoes += corrQ;
  if (folgaQ < P.qa.folgaMin) P.qa.folgaMin = folgaQ;
  if (folgaQ < MARGEM - .01) P.qa.piores.push({ t: +t.toFixed(2), folga: +folgaQ.toFixed(3) });
  return folgaQ;
}

function gesto(g, S, s, t, raiz, fala) {
  const bate = Math.sin(t * 5.2) * .025 * fala;   // "batida" do gesto com a fala
  switch (g.tipo) {
    case 'aponta': {
      const alvo = raiz.worldToLocal(new THREE.Vector3(...g.alvo)).divideScalar(.8);
      const dir = alvo.clone().sub(S).normalize();
      const T = S.clone().addScaledVector(dir, .5).add(V(0, -.04 + bate, 0));
      return { T, dedo: dir, palma: V(0, -1, 0).addScaledVector(V(-s, 0, 0), .5).normalize(), dedos: DEDOS.aponta, ab: 0 };
    }
    case 'cima':
      return { T: V(s * .46, 2.08 + bate, .2), dedo: V(s * .1, 1, .15).normalize(), palma: V(0, 0, 1), dedos: DEDOS.aponta, ab: 0 };
    case 'explica':
      return { T: V(s * .36, 1.16 + bate, .42), dedo: V(s * .45, .15, 1).normalize(), palma: V(0, 1, .2).normalize(), dedos: DEDOS.aberta, ab: 1 };
    case 'pare':
      return { T: V(s * .24, 1.46, .5 + bate * .5), dedo: V(s * .05, 1, .12).normalize(), palma: V(0, 0, 1), dedos: DEDOS.firme, ab: .8 };
    case 'vem': {
      const c = (Math.sin(t * 7) * .5 + .5) * .8;
      return { T: V(s * .32, 1.2, .44), dedo: V(s * .3, .3, 1).normalize(), palma: V(0, 1, 0), dedos: [c, c, c, c, .3], ab: .2 };
    }
    case 'mostra':  // braço aberto apresentando o cenário
      return { T: V(s * .62, 1.12 + bate, .3), dedo: V(s * 1, .2, .5).normalize(), palma: V(0, .8, .6).normalize(), dedos: DEDOS.aberta, ab: 1 };
    default:
      return { T: V(s * .43, .82, .03), dedo: V(s * .05, -1, 0).normalize(), palma: V(-s, 0, 0), dedos: DEDOS.relaxado, ab: 0 };
  }
}

/** trajetória de caminhada: chaves [[t, x, z], ...] -> pos, rumo, andar, fase */
export function caminhada(t, ks, passo = .62) {
  const pos = (tt) => {
    if (tt <= ks[0][0]) return [ks[0][1], ks[0][2]];
    for (let i = 1; i < ks.length; i++) if (tt <= ks[i][0]) {
      const [t0, x0, z0] = ks[i - 1], [t1, x1, z1] = ks[i];
      const k = smooth((tt - t0) / (t1 - t0));
      return [lerp(x0, x1, k), lerp(z0, z1, k)];
    }
    const l = ks[ks.length - 1]; return [l[1], l[2]];
  };
  const p = pos(t), p2 = pos(t + .08);
  const vel = Math.hypot(p2[0] - p[0], p2[1] - p[1]) / .08;
  // distância percorrida (integração numérica) -> fase do passo
  let dist = 0, prev = pos(ks[0][0]);
  const n = 60;
  for (let i = 1; i <= n; i++) { const tt = ks[0][0] + (t - ks[0][0]) * i / n; const q = pos(tt); dist += Math.hypot(q[0] - prev[0], q[1] - prev[1]); prev = q; }
  const andar = clamp(vel / 1.1);
  const rumo = vel > .05 ? Math.atan2(p2[0] - p[0], p2[1] - p[1]) : null;
  return { pos: p, andar, fase: dist / passo * Math.PI, rumo };
}
