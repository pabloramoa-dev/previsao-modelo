// Coreografia do piloto "Por que as cidades alagam tão rápido?".
// Todos os tempos vêm da narração (tempos.json): se o texto mudar, a
// animação, as legendas e os sons acompanham sozinhos.
import * as THREE from 'three';
import { chaves, janela, ramp, clamp, lerp, smooth, easeIO, easeOut } from '../../engine/nucleo.js';
import { L, ondular, nivelGaleria } from '../../engine/cidade.js';
import { criarSetas, atualizarSetas } from '../../engine/clima.js';
import { caminhada } from '../../engine/bira.js';
import * as OV from '../../engine/overlay.js';

export function criarTema(E) {
  const { tempos, cidade: C, mundo: M } = E;
  const T = {}; tempos.cenas.forEach(c => T[c.id] = c);
  const f = (id, i) => T[id].falas[i];
  const corte = id => T[id].t0 - .22;           // instante do corte (meio da transição)
  const fim = tempos.duracao;
  const ids = tempos.cenas.map(c => c.id);
  const cortes = ids.slice(1).map(corte);

  // ------------------------------------------------------- câmera
  const P = (t0, t1, de, ate, extra = {}) => ({ t0, t1, de, ate, ...extra });
  const g0 = f('gancho', 0), g1 = f('gancho', 1);
  const c0 = f('chuva', 0), c1 = f('chuva', 1), c2 = f('chuva', 2);
  const i0 = f('impermeabilizacao', 0), i1 = f('impermeabilizacao', 1);
  const b0 = f('bueiros', 0), b1 = f('bueiros', 1);
  const a0 = f('alagamento', 0), a1 = f('alagamento', 1);
  const e0 = f('encerramento', 0), e1 = f('encerramento', 1), e2 = f('encerramento', 2);
  const kC = corte('chuva'), kI = corte('impermeabilizacao'), kB = corte('bueiros'), kA = corte('alagamento'), kE = corte('encerramento');
  const planos = [
    P(0, g0.t1 - .3, { p: [16, 21, 36], a: [-1, 1, -8], fov: 52 }, { p: [-2.4, 1.85, 15.2], a: [-5.0, 1.35, 7.5], fov: 40 }, { curva: t => easeOut(t) * .92 + easeIO(t) * .08, tremor: .02 }),
    P(g0.t1 - .3, kC, { p: [-2.4, 1.85, 15.2], a: [-5.0, 1.35, 7.5], fov: 40 }, { p: [-3.4, 1.62, 12.6], a: [-5.0, 1.45, 8.8], fov: 34 }),
    P(kC, c1.t0 - .25, { p: [-3.7, .75, 12.4], a: [-5.0, 1.9, 8.8], fov: 46 }, { p: [-2.6, 2.6, 14.2], a: [2, 26, -14], fov: 58 }, { curva: easeIO }),
    P(c1.t0 - .25, c2.t0 - .2, { p: [-4.6, 2.15, 14.8], a: [-5.7, 1.0, 8.7], fov: 46 }, { p: [-4.8, 1.85, 13.6], a: [-5.75, 1.05, 8.7], fov: 46 }),
    P(c2.t0 - .2, kI, { p: [4, 34, 36], a: [-1, 0, -8], fov: 50 }, { p: [1, 28, 30], a: [-2, 0, -7], fov: 50 }),
    P(kI, i1.t0 - .1, { p: [-7.4, 3.6, 29.5], a: [-7.3, -1.6, 14], fov: 40 }, { p: [-7.3, 3.0, 27.0], a: [-7.2, -1.5, 14], fov: 40 }),
    P(i1.t0 - .1, kB, { p: [-7.3, 3.0, 27.0], a: [-7.2, -1.5, 14], fov: 40 }, { p: [-2.9, 2.7, 26.5], a: [-2.8, -1.4, 14], fov: 40 }, { curva: t => easeIO(clamp(t * 1.8)) }),
    P(kB, b1.t0, { p: [-3.0, 1.5, 23.2], a: [-3.0, -1.1, 14], fov: 44 }, { p: [-3.0, 1.1, 22.0], a: [-3.0, -1.2, 14], fov: 44 }),
    P(b1.t0, kA, { p: [-3.0, 1.1, 22.0], a: [-3.0, -1.2, 14], fov: 44 }, { p: [-3.2, 1.9, 19.6], a: [-3.3, -.6, 13], fov: 44 }),
    P(kA, a1.t0 - .1, { p: [-1.2, 1.15, 12.6], a: [-4.2, .7, 4.0], fov: 46 }, { p: [-1.6, 1.3, 11.6], a: [-4.4, .8, 4.2], fov: 44 }),
    P(a1.t0 - .1, kE, { p: [-.5, 6, 17], a: [0, 0, -10], fov: 50 }, { p: [-1, 27, 6], a: [0, -1.5, -38], fov: 50 }, { curva: easeIO }),
    P(kE, e1.t0 - .1, { p: [-3.2, 1.65, 11.4], a: [-4.6, 1.62, 4.8], fov: 44 }, { p: [-3.5, 1.7, 10.4], a: [-4.8, 1.66, 5.2], fov: 42 }),
    P(e1.t0 - .1, e2.t0 - .1, { p: [-3.6, 1.75, 10.4], a: [-4.85, 1.72, 5.9], fov: 40 }, { p: [-3.8, 1.75, 9.8], a: [-4.9, 1.74, 5.9], fov: 40 }),
    P(e2.t0 - .1, fim + 1, { p: [-3.8, 1.75, 9.8], a: [-4.9, 1.74, 5.9], fov: 40 }, { p: [-2.0, 3.2, 12.5], a: [-4.0, 1.4, 4.0], fov: 46 }),
  ];

  // ------------------------------------------------------- clima e água
  const flashes = [c0.t0 + 2.2, c0.t0 + 3.9, c2.t0 + 1.3, a0.t0 + .8, a1.t0 + 2.6];
  const tempestade = t => chaves(t, [[0, .05], [g1.t0, .18], [c0.t0, .3], [c0.t0 + 3.6, .9], [c2.t1, 1], [e1.t0, .9], [e2.t0, .6], [fim, .3]]);
  const chuva = t => chaves(t, [[0, 0], [g1.t0 + .8, 0], [c0.t0 + .6, .12], [c0.t0 + 3, .55], [c0.t1, .85], [c2.t0, 1], [e0.t1, .9], [e2.t0, .45], [fim, .08]]);
  const urbano = t => chaves(t, [[0, -.4], [c2.t0, -.4], [c2.t1, -.02], [b1.t0 + 1.2, -.02], [b1.t1, .07], [a0.t0, .09], [a0.t1, .34], [kE, .38], [e2.t0, .37], [fim, .3]]);
  const rio = t => chaves(t, [[0, -1.6], [c2.t1, -1.45], [a0.t1, -1.15], [a1.t0 + .4, -1.1], [a1.t1, -.22], [e2.t1, -.2], [fim, -.28]]);
  const galeria = t => chaves(t, [[b0.t0, .06], [b0.t1, .55], [b1.t0 + 2.6, 1]]);
  const tEntope = b1.t0 + .4, tTransborda = b1.t0 + 2.8;

  const chao = (x, z) => {
    if (z > L.FRENTE) return -7;
    let g = 0;
    if (z < L.margem[1]) g = (z > L.rioZ[0] && z < L.rioZ[1]) ? -2.5 : L.baixada;
    else if ((x > L.calcE[0] && x < L.calcE[1]) || (x > L.calcD[0] && x < L.calcD[1])) g = .15;
    if (z < L.margem[1]) return Math.max(g, E.estado.rio);
    return Math.max(g, E.estado.urbano);
  };

  // ------------------------------------------------------- setas
  const S = {
    infiltra1: criarSetas(M.scene, [[-8.6, -.15, 14.12], [-8.4, -1.6, 14.12], [-8.7, -3.5, 14.12]], { n: 5, cor: '#58c4ff', tam: .45 }),
    infiltra2: criarSetas(M.scene, [[-10.6, -.15, 14.12], [-10.8, -1.7, 14.12], [-10.5, -3.6, 14.12]], { n: 5, cor: '#58c4ff', tam: .45 }),
    escorre: criarSetas(M.scene, [[1.6, .06, 4], [.2, .06, 8.5], [-2.6, .06, 11.6], [-3.72, .06, 13.0]], { n: 7, cor: '#58c4ff', tam: .5 }),
    escorre2: criarSetas(M.scene, [[3.4, .06, 2], [3.2, .06, 7], [3.7, .06, 12.6]], { n: 5, cor: '#58c4ff', tam: .45 }),
    desce: criarSetas(M.scene, [[-3.72, -.3, 14.15], [-3.72, -2.35, 14.15], [-2.7, -2.4, 14.15], [-1.6, -2.55, 13.2], [-1.6, -2.55, 6]], { n: 7, cor: '#58c4ff', tam: .36, sempreVisivel: true }),
    volta: criarSetas(M.scene, [[-3.72, .02, 13.1], [-3.4, .5, 13.0], [-2.4, .25, 12.2], [-.8, .12, 10.8]], { n: 5, cor: '#ff6b5a', tam: .4 }),
    transborda: criarSetas(M.scene, [[0, -.1, -31], [2, 0, -37.5], [6, .1, -43]], { n: 5, cor: '#ff6b5a', tam: 1.6, sempreVisivel: true }),
    transborda2: criarSetas(M.scene, [[-10, -.1, -30], [-11, 0, -25], [-12, .1, -23.2]], { n: 4, cor: '#ff6b5a', tam: 1.4, sempreVisivel: true }),
    correnteza: criarSetas(M.scene, [[-6.5, .45, -3.0], [-10, .45, -3.4], [-14.5, .45, -4.0]], { n: 5, cor: '#ff6b5a', tam: .7 }),
  };
  // jato de água saindo da grade entupida
  const jato = new THREE.Mesh(new THREE.CylinderGeometry(.08, .22, 1, 10, 1, true), new THREE.MeshStandardMaterial({ color: '#8fc8e8', transparent: true, opacity: .7, roughness: .1 }));
  jato.position.set(L.bueiro.x, 0, L.bueiro.z); M.scene.add(jato);

  // ------------------------------------------------------- personagem
  const BX = -5.0;
  const trilha = [[0, BX, 1.2], [g0.t0 + .1, BX, 1.6], [g0.t1 - .9, BX, 8.8], [kI - .05, BX, 8.8], [kI + .05, -4.9, 12.45], [kB + .05, -4.9, 12.45], [b0.t0 + .9, -4.62, 12.85], [kA - .05, -4.62, 12.85], [kA + .05, BX, 6.0]];
  const gestos = [
    ['E', 'explica', g0.t1 - 1.1, g0.t1 + .1],
    ['D', 'vem', g1.t0 - .1, g1.t1 + .1],
    ['D', 'cima', c0.t0 + .1, c0.t1 - .1],
    ['D', 'aponta', c1.t0 + .1, c1.t1, [-6.75, .2, 8.6]],
    ['E', 'explica', c1.t0 + 1.6, c1.t1 - .1],
    ['D', 'aponta', i0.t0 + .15, i0.t1 - .05, [-8.4, -1.8, 14.2]],
    ['E', 'aponta', i1.t0 + .1, i1.t1 - .05, [-1, -.2, 14.2]],
    ['E', 'aponta', b0.t0 + .5, b0.t1 - .05, [-3.7, -1.4, 14.2]],
    ['E', 'explica', b1.t0 + .1, b1.t1 - .1],
    ['D', 'explica', b1.t0 + 1.2, b1.t1 - .4],
    ['E', 'mostra', a0.t0 + .2, a0.t1],
    ['D', 'pare', e0.t0 + .15, e0.t1 - .1],
    ['E', 'explica', e0.t0 + 3.2, e0.t1 - .2],
    ['E', 'aponta', e1.t0 + .1, e1.t1 - .1, [-2.6, 3.6, 9.6]],
    ['D', 'explica', e2.t0 + .1, fim - 1.6],
    ['E', 'explica', e2.t0 + .5, fim - 1.6],
  ];
  const humor = t => {
    const k = (v) => v;
    const tab = [
      [0, { ergue: .5, angulo: 0, sorriso: .8, assimetria: .5 }], [g1.t0, { ergue: .3, angulo: 0, sorriso: .9, assimetria: 0 }],
      [c0.t0, { ergue: .55, angulo: 0, sorriso: .4, assimetria: 0 }], [i0.t0, { ergue: .25, angulo: 0, sorriso: .5, assimetria: .2 }],
      [b0.t0, { ergue: .2, angulo: -.35, sorriso: .1, assimetria: 0 }], [b1.t0 + 1, { ergue: .35, angulo: -.6, sorriso: -.35, assimetria: 0 }],
      [a0.t0, { ergue: .4, angulo: -.7, sorriso: -.4, assimetria: 0 }], [e0.t0, { ergue: -.1, angulo: .45, sorriso: .05, assimetria: 0 }],
      [e1.t0, { ergue: .1, angulo: 0, sorriso: .4, assimetria: 0 }], [e2.t0, { ergue: .45, angulo: 0, sorriso: 1, assimetria: 0 }],
    ];
    let a = tab[0], b = tab[0];
    for (let i = 0; i < tab.length; i++) if (t >= tab[i][0]) { a = tab[i]; b = tab[Math.min(i + 1, tab.length - 1)]; }
    const w = smooth((t - a[0]) / .5);
    const ant = tab[Math.max(0, tab.indexOf(a) - 1)][1];
    const o = {};
    for (const key of Object.keys(a[1])) o[key] = lerp(ant[key], a[1][key], w);
    return o;
  };

  // ------------------------------------------------------- legendas e sons
  const blocos = OV.montarLegendas(tempos);
  const rot = (t0, t1, ponto, txt, opts) => ({ t0, t1, ponto, txt, opts });
  const rotulos = [
    rot(c1.t0 + .4, c1.t1 + .2, [-6.75, .62, 8.6], '1 m²', { sub: '5 cm de água = 50 litros', cor: '#007F87', dy: -120 }),
    rot(i0.t0 + 1.2, i0.t1 + .25, [-9.6, -2.3, 14.15], 'SOLO NATURAL', { sub: 'a água infiltra', cor: '#3f8f4f', dy: -40 }),
    rot(i0.t0 + 3.0, i1.t0 + .8, [-9.0, -4.0, 14.15], 'LENÇOL FREÁTICO', { cor: '#2f6f9f', dy: -10, tam: 36 }),
    rot(i1.t0 + 1.0, i1.t1 + .25, [-.6, .03, 13.7], 'ASFALTO', { sub: 'a água escorre', cor: '#4f5b66', dy: -230 }),
    rot(b0.t0 + .6, b1.t0 + .5, [-3.72, .06, 13.2], 'BUEIRO', { cor: '#007F87', dy: -150 }),
    rot(b0.t0 + 1.8, b1.t1 + .2, [-1.6, -1.45, 14.15], 'GALERIA PLUVIAL', { cor: '#2f6f9f', dy: -20, tam: 42 }),
    rot(tEntope + .4, b1.t1 + .2, [-3.72, .08, 13.2], 'ENTUPIDO!', { cor: '#e94f37', dy: -150 }),
    rot(tTransborda, b1.t1 + .2, [-1.0, -3.4, 14.15], 'CANO CHEIO', { cor: '#e94f37', dy: 200, tam: 42 }),
    rot(a0.t0 + 1.4, a0.t1 + .3, [-1.5, .36, 3.0], 'ALAGAMENTO', { sub: 'a rua não drena', cor: '#007F87', dy: -330 }),
    rot(a1.t0 + .4, a1.t1 + .3, [-1, .4, -12], 'ALAGAMENTO', { sub: 'água nas ruas', cor: '#007F87', dy: -90, tam: 44 }),
    rot(a1.t0 + 2.6, a1.t1 + .3, [8, -.2, -40], 'INUNDAÇÃO', { sub: 'o rio transborda', cor: '#e94f37', dy: -90, tam: 48 }),
  ];
  const destaques = [];
  for (const c of tempos.cenas) for (const fl of c.falas) if (fl.destaque) destaques.push({ t0: fl.t0 + .3, t1: fl.t1 + .1, linhas: fl.destaque });
  const etiquetas = [['chuva', 1, 'A chuva'], ['impermeabilizacao', 2, 'O chão da cidade'], ['bueiros', 3, 'Os bueiros'], ['alagamento', 4, 'Alagamento x inundação'], ['encerramento', 5, 'Segurança']];

  const sons = [];
  cortes.forEach(t => sons.push({ t: t - .25, som: 'whoosh-medium-soft', vol: .55 }));
  flashes.forEach((t, i) => sons.push({ t: t + .35 + (i % 2) * .4, som: 'trovao', vol: .9 }));
  rotulos.forEach(r => sons.push({ t: r.t0, som: 'pop-small-in', vol: .35 }));
  destaques.forEach(d => sons.push({ t: d.t0, som: 'sting-warm-short', vol: .45 }));
  sons.push({ t: tEntope, som: 'impact-light-firm', vol: .5 }, { t: tTransborda, som: 'boom-hit-medium', vol: .4 });
  sons.push({ t: e2.t1 - .2, som: 'shimmer-short-soft', vol: .4 });
  const trilhos = {   // curvas contínuas para o mixer (amostradas a 10 Hz)
    chuva: t => chuva(t), agua: t => janela(t, b0.t0, b1.t1 + .5, .5) * .9 + ramp(t, a0.t0, a0.t1) * .7 * (1 - ramp(t, e2.t0, fim)),
  };

  // ======================================================= quadro
  const tmp = new THREE.Vector3();
  function atualizar(t) {
    const pl = E.camera(planos, t);
    const st = E.estado;
    st.urbano = urbano(t); st.rio = rio(t);
    const tem = tempestade(t);
    let fl = 0;
    for (const tf of flashes) { const d = t - tf; if (d >= 0 && d < .45) fl = Math.max(fl, (d < .08 ? 1 : d < .16 ? .35 : d < .24 ? .8 : 0) * (1 - d / .45)); }
    E.clima(tem, fl);
    E.raio.visible = fl > .5; E.raio.position.set(-8 + (flashes.findIndex(x => t - x >= 0 && t - x < .45) % 3) * 12, 0, -38);
    E.nuvens(t, tem);
    // chuva concentrada à frente da câmera
    M.camera.getWorldDirection(tmp);
    const centro = M.camera.position.clone().addScaledVector(tmp, 9);
    E.chuva(t, chuva(t) * (1 - .55 * janela(t, a1.t0 - .1, kE, .3) - .4 * janela(t, c2.t0 - .2, kI, .3)), centro, chao);
    // chão molhado
    C.matChao.roughness = lerp(.92, .42, ramp(t, c0.t0 + 2, c2.t1));
    C.matChao.envMapIntensity = lerp(.35, 1.1, ramp(t, c0.t0 + 2, c2.t1));
    // águas
    C.rua.position.y = st.urbano; C.rua.visible = st.urbano > -.05;
    ondular(C.rua, t, .025 + .03 * ramp(t, a0.t0, a0.t1), 1.4);
    C.rua.material.color.set('#6c8a86').lerp(new THREE.Color('#7d7463'), ramp(t, a0.t0, a0.t1) * .6);
    C.rio.position.y = st.rio;
    ondular(C.rio, t, .06 + .08 * ramp(t, a1.t0, a1.t1), 1 + ramp(t, a1.t0, a1.t1));
    C.rio.material.color.set('#3f7f8f').lerp(new THREE.Color('#8b6a3a'), ramp(t, c2.t0, a1.t1) * .85);
    C.rio.material.opacity = .9 + .08 * ramp(t, a1.t0, a1.t1);
    const lam = Math.max(0, st.urbano - .01);
    C.laminaFace.visible = lam > .005; C.laminaFace.scale.y = lam; C.laminaFace.position.y = .01 + lam / 2;
    C.filme.material.opacity = .5 * janela(t, i1.t0 + .3, kA + .2, .6);
    const um = ramp(t, i0.t0 + .5, i0.t1) * 3.3;
    C.umido.visible = um > .02; C.umido.scale.y = um; C.umido.position.y = -um / 2;
    // drenagem
    nivelGaleria(C, galeria(t), t);
    const qa = janela(t, b0.t0 - .3, tEntope + .6, .3) + .25 * janela(t, i1.t0, kB, .4);
    C.dren.queda.visible = qa > .02 && t < tEntope + .6;
    C.dren.queda.scale.y = 2.05; C.dren.queda.position.y = -1.55; C.dren.queda.material.opacity = .75 * clamp(qa);
    C.dren.queda.scale.x = .3 + .7 * clamp(qa);
    const fp = ramp(t, b0.t0, tTransborda) * 2.05;
    C.dren.fundoPoco.visible = fp > .02; C.dren.fundoPoco.scale.y = fp; C.dren.fundoPoco.position.y = L.shaft.yBase + fp / 2;
    C.dren.lixo.children.forEach((m, i) => {
      const k = easeOut(clamp((t - tEntope + .9 - i * .03) / 1.1));
      m.position.lerpVectors(m.userData.de, m.userData.alvo, k);
      m.visible = t > tEntope - 1 && t < kA + 1;
      m.position.y = m.userData.alvo.y + Math.max(0, st.urbano) * .7 + Math.sin(t * 3 + i) * .01;
    });
    const jt = janela(t, tTransborda, kA, .4) * (.7 + .3 * Math.sin(t * 9));
    jato.visible = jt > .05; jato.scale.set(1, jt * .55, 1); jato.position.y = jt * .55 / 2 + .02;
    // pluviômetro
    const pv = janela(t, c1.t0 - .1, kI, .3);
    C.pluv.visible = pv > .01 && t < kI; C.pluv.scale.setScalar(Math.max(.01, smooth(pv)));
    const lv = .05 * ramp(t, c1.t0 + .8, c1.t1 - .8) + .002;
    C.aguaPluv.scale.y = lv; C.aguaPluv.position.y = lv / 2;
    // carros
    const [k0, k1, k2, k3, k4, k5] = C.carros;
    const tc = Math.min(t, a0.t0);
    k0.position.set(-30 + (tc * 4.6) % 64, Math.min(0, 0), -2.4); k0.rotation.y = Math.PI / 2;
    k1.position.set(30 - (tc * 3.8 + 26) % 64, 0, -5.1); k1.rotation.y = -Math.PI / 2;
    const zc = Math.max(-1.2, 10 - t * 2.4);
    k2.position.set(2.1, 0, zc); k2.rotation.set(0, Math.PI, 0);
    const arr = ramp(t, e0.t0 + 1.2, e1.t1);   // a correnteza arrasta o carro
    k4.position.set(-6.2 - arr * 4.8, Math.max(0, st.urbano - .28) * .6 * arr, -3.8 - arr * .5);
    k4.rotation.set(0, Math.PI / 2 + arr * .8, arr * .07 * Math.sin(t * 2.2));
    k3.position.set(-2.1, 0, 2.6); k3.rotation.y = 0;
    k5.position.set(12, L.baixada, -41.5); k5.rotation.y = Math.PI / 2 + .3;

    // setas
    const cp = M.camera.position;
    atualizarSetas(S.infiltra1, t, janela(t, i0.t0 + .6, i1.t0 + .3, .4), cp, .45);
    atualizarSetas(S.infiltra2, t + .3, janela(t, i0.t0 + .9, i1.t0 + .3, .4), cp, .45);
    atualizarSetas(S.escorre, t, janela(t, i1.t0 + .4, b1.t0 + .6, .4), cp, .5);
    atualizarSetas(S.escorre2, t, janela(t, i1.t0 + .8, b1.t0 + .6, .4), cp, .5);
    atualizarSetas(S.desce, t, janela(t, b0.t0 + .3, tEntope + .5, .4), cp, .55);
    atualizarSetas(S.volta, t, janela(t, tTransborda + .2, kA, .4), cp, .7);
    atualizarSetas(S.transborda, t, janela(t, a1.t0 + 2.4, kE, .5), cp, .4);
    atualizarSetas(S.transborda2, t, janela(t, a1.t0 + 2.8, kE, .5), cp, .4);
    atualizarSetas(S.correnteza, t, janela(t, e0.t0 + 2.2, e0.t1 + .3, .4), cp, .6);

    // personagem
    const cam = caminhada(t, trilha);
    const ws = {};
    let olhar = M.camera.position.clone();
    for (const [lado, tipo, a, b, alvo] of gestos) {
      const w = janela(t, a, b, .38);
      if (w > (ws[lado]?.peso || 0)) ws[lado] = { tipo, alvo, peso: w };
      if (w > .01 && (tipo === 'aponta' || tipo === 'cima')) {
        const ponto = tipo === 'cima' ? new THREE.Vector3(cam.pos[0] - 3, 22, cam.pos[1] - 12) : new THREE.Vector3(...alvo);
        const vf = w * janela(t, a, a + (b - a) * .55, .3);
        olhar.lerp(ponto, vf * .85);
      }
    }
    const rumoCam = Math.atan2(M.camera.position.x - cam.pos[0], M.camera.position.z - cam.pos[1]);
    const rumo = cam.rumo !== null && cam.andar > .2 ? cam.rumo : rumoCam * .55;
    const fr = Math.floor(t * tempos.fps);
    const dentroDagua = Math.max(0, st.urbano - .15);
    E.posarBira(t, {
      pos: cam.pos, rumo, andar: cam.andar, fase: cam.fase, olhar, gestos: ws,
      boca: tempos.boca[fr] || 0, chiado: tempos.chiado[fr] || 0, humor: humor(t),
      inclinar: .4 * (ws.E?.peso || 0) + .3 * (ws.D?.peso || 0), aceno: (tempos.boca[fr] || 0) * .3,
      y: 0.15,
    });
    void dentroDagua;
    return pl;
  }

  // ======================================================= overlay
  function desenhar(ctx, t) {
    const cam = M.camera;
    OV.vinheta(ctx, .35 + .2 * tempestade(t));
    for (const r of rotulos) OV.rotulo(ctx, cam, r.ponto, r.txt, janela(t, r.t0, r.t1, .3), r.opts);
    // título de abertura (gancho)
    if (t < g0.t1) OV.destaqueTitulo?.(ctx, t);
    for (const d of destaques) {
      const tel = d.linhas[0] === '199';
      OV.destaque(ctx, d.linhas, d.t0, d.t1, t, { y: 410, cor: tel ? '#FFD166' : '#FFD166', icone: tel ? OV.iconeTelefone : null });
    }
    for (const [id, n, titulo] of etiquetas) OV.etiquetaCena(ctx, n, titulo, T[id].t0 - .1, t, fim);
    if (t > e2.t0 + .2) OV.cta(ctx, E.handle, e2.t0 + .2, t);
    OV.desenharLegenda(ctx, blocos, t);
    OV.marca(ctx, E.handle, t, fim);
    for (const k of cortes) OV.transicao(ctx, k, t, .5);
    // título no início
    titulo(ctx, t);
  }
  function titulo(ctx, t) {
    const a = janela(t, .15, g0.t0 + 3.8, .35);
    if (a <= 0) return;
    const linhas = E.roteiro.titulo_capa || [E.tempos.titulo];
    ctx.save();
    linhas.forEach((ln, i) => {
      const e = OV_back(clamp((t - .15 - i * .18) / .45));
      ctx.save(); ctx.globalAlpha = clamp(a * 1.3); ctx.translate(540, 430 + i * 118); ctx.scale(e, e);
      ctx.font = '900 96px Poppins'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round'; ctx.lineWidth = 22; ctx.strokeStyle = '#122E43'; ctx.strokeText(ln, 0, 0);
      ctx.fillStyle = i === 1 ? '#FFD166' : '#ffffff'; ctx.fillText(ln, 0, 0);
      ctx.restore();
    });
    ctx.restore();
  }
  const OV_back = x => { const c = 1.70158, c3 = c + 1; return 1 + c3 * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };

  return { atualizar, desenhar, sons, trilhos, planos, fim };
}
