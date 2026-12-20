// "El Niño e as chuvas" — Bia e Bira na cidade (abertura e fecho) e um
// estúdio 3D com o globo (Pacífico, ventos alísios, água quente se espalhando)
// e o mapa do Brasil em relevo, terminando no estado do canal.
import * as THREE from 'three';
import { janela, ramp, clamp, lerp, smooth, easeIO, easeOut } from '../../engine/nucleo.js';
import { ondular } from '../../engine/cidade.js';
import { criarEstudio, criarGlobo, criarMapaBrasil, ll } from '../../engine/mapas.js';
import { criarChuva, atualizarChuva } from '../../engine/clima.js';
import * as OV from '../../engine/overlay.js';

export const precisa = ['mundo'];

export function criarTema(E) {
  const { tempos, cidade: C, mundo: M, roteiro: R } = E;
  const cenas = tempos.cenas, fim = tempos.duracao;
  const falas = cenas.map(c => c.falas[0]);
  const corte = i => cenas[i].t0 - .2;
  const cortes = cenas.slice(1).map((_, i) => corte(i + 1));
  const tIni = i => (i === 0 ? 0 : corte(i)), tFim = i => (i === cenas.length - 1 ? fim + 1 : corte(i + 1));
  const idx = t => { let i = 0; while (i < cenas.length - 1 && t >= corte(i + 1)) i++; return i; };
  const tipo = i => falas[i].cena;
  const uf = (R.uf || '').toLowerCase();

  // ---------------------------------------------- estúdio: globo e mapa
  const S = criarEstudio();
  const globo = criarGlobo(S.scene, E.mundoTopo);
  const mapa = criarMapaBrasil(S.scene, uf);
  mapa.grupo.position.y = -40;               // o mapa fica "embaixo" do globo no estúdio
  const chuvaMapa = criarChuva(S.scene, 1400);
  chuvaMapa.resp.visible = false;   // sem respingos na escala do mapa
  const solNE = new THREE.Mesh(new THREE.SphereGeometry(.9, 24, 16), new THREE.MeshBasicMaterial({ color: '#ffcc4d', fog: false }));
  S.scene.add(solNE);
  const cvH = document.createElement('canvas'); cvH.width = cvH.height = 128;
  { const g = cvH.getContext('2d'), gr = g.createRadialGradient(64, 64, 20, 64, 64, 64);
    gr.addColorStop(0, 'rgba(255,200,90,.55)'); gr.addColorStop(1, 'rgba(255,170,60,0)'); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); }
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cvH), transparent: true, depthWrite: false, fog: false }));
  halo.scale.set(4, 4, 1);
  solNE.add(halo);

  const [A, B] = R.personagens || ['bia', 'bira'];
  const POS = { [A]: [-5.5, 8.75], [B]: [-4.45, 8.95] };

  // ---------------------------------------------- câmeras
  const off = mapa.grupo.position.y;
  const pM = v => v.clone().add(new THREE.Vector3(0, off, 0));
  const alvoEstado = pM(mapa.centroDe(uf));
  const globoCam = (lat, lon, dist) => ll(lat, lon, dist);
  function cameraEstudio(i, t) {
    const k = smooth((t - tIni(i)) / (tFim(i) - tIni(i)));
    const cam = S.camera;
    let p, a = new THREE.Vector3(), fov = 40;
    switch (tipo(i)) {
      case 'globo_pacifico': p = globoCam(lerp(25, 12, k), lerp(-175, -160, k), lerp(46, 36, k)); break;
      case 'globo_elnino': p = globoCam(12, lerp(-160, -140, k), 36); break;
      case 'globo_america': p = globoCam(lerp(10, -14, k), lerp(-140, -62, k), lerp(36, 30, k)); break;
      case 'brasil': p = new THREE.Vector3(lerp(2, 0, k), off + lerp(48, 40, k), lerp(30, 24, k)); a.set(0, off, lerp(2, 3, k)); fov = 42; break;
      case 'estado': {
        const de = new THREE.Vector3(0, off + 40, 24), ate = alvoEstado.clone().add(new THREE.Vector3(1.2, 15, 12));
        const kk = easeIO(clamp((t - tIni(i)) / 2.4));
        p = de.lerp(ate, kk); a = new THREE.Vector3(0, off, 3).lerp(alvoEstado, kk); fov = 40; break;
      }
    }
    cam.position.copy(p); cam.fov = fov; cam.updateProjectionMatrix(); cam.lookAt(a);
    return cam;
  }
  const dupla = (a, b, z0 = 15.2, z1 = 14.0) => [{ t0: a, t1: b, de: { p: [-4.1, 1.85, z0], a: [-4.97, 2.15, 8.85], fov: 44 }, ate: { p: [-4.3, 1.82, z1], a: [-4.97, 2.18, 8.85], fov: 43 } }];
  const planos = [];
  falas.forEach((f, i) => {
    if (tipo(i) === 'cidade_gancho') planos.push({ t0: tIni(i), t1: 2.6, de: { p: [8, 20, 28], a: [-2, 2, -14], fov: 50 }, ate: { p: [4, 14, 24], a: [-3, 2, -10], fov: 50 }, tremor: .03 },
      { t0: 2.6, t1: tFim(i), de: { p: [4, 14, 24], a: [-3, 2, -10], fov: 50 }, ate: { p: [-4.2, 1.85, 15.0], a: [-4.97, 2.15, 8.85], fov: 44 }, curva: easeOut });
    else if (tipo(i) === 'cidade_final') planos.push(...dupla(tIni(i), tFim(i)));
    else planos.push({ t0: tIni(i), t1: tFim(i), de: { p: [0, 1, 20], a: [0, 1, 0] }, ate: { p: [0, 1, 20], a: [0, 1, 0] } });   // estúdio (câmera própria)
  });

  // ---------------------------------------------- gestos (só nas cenas da cidade)
  const gestos = { [A]: [], [B]: [] };
  falas.forEach((f, i) => {
    if (tipo(i) === 'cidade_gancho') { gestos[f.quem].push(['D', 'cima', f.t0 + .2, f.t0 + 2.6], ['E', 'explica', f.t0 + 2.2, f.t1]); }
    if (tipo(i) === 'cidade_final') { gestos[f.quem].push(['E', 'explica', f.t0 + .1, f.t0 + 3.4], ['D', 'pare', f.t0 + 1.2, f.t0 + 3.6], ['D', 'explica', f.t1 - 3.2, f.t1]); const o = f.quem === A ? B : A; gestos[o].push(['E', 'explica', f.t1 - 3, f.t1]); }
  });

  // ---------------------------------------------- textos
  const blocos = OV.montarLegendas(tempos);
  const iDe = c => falas.findIndex(f => f.cena === c);
  const rot = (cena, ponto, txt, opts, a = .5, b = 0) => ({ cena, ponto, txt, opts, a, b });
  const rotulos = [
    rot('globo_pacifico', () => ll(8, -140, 10.3), 'OCEANO PACÍFICO', { cor: '#2f6f9f', dy: -60 }, .8),
    rot('globo_pacifico', () => ll(0, -120, 10.1), 'LINHA DO EQUADOR', { cor: '#c79a1e', dy: 130, tam: 38 }, 2.2),
    rot('globo_elnino', () => ll(-24, 134, 10.2), 'AUSTRÁLIA', { cor: '#4f5b66', dy: -40, tam: 40 }, .5),
    rot('globo_elnino', () => ll(9, -118, 10.4), 'VENTOS ALÍSIOS', { cor: '#4f5b66', dy: -90, tam: 40 }, 1.4),
    rot('globo_elnino', () => ll(-9, -77, 10.2), 'PERU', { cor: '#e94f37', dy: -60, tam: 44 }, 3.6),
    rot('globo_america', () => ll(-10, -52, 10.2), 'BRASIL', { cor: '#2f8f4f', dy: -80 }, 1.2),
    rot('brasil', () => pM(mapa.centroGrupo('sul')), 'MAIS CHUVA', { cor: '#3a86c8', dy: 140, tam: 46 }, .8),
    rot('brasil', () => pM(mapa.centroGrupo('norte_nordeste')), 'MENOS CHUVA', { cor: '#d9772a', dy: -80, tam: 46 }, 1.8),
    rot('brasil', () => pM(mapa.centroGrupo('centro_sudeste')), 'MAIS CALOR', { cor: '#c79a1e', dy: -40, tam: 42 }, 4.2),
    rot('estado', () => alvoEstado.clone().add(new THREE.Vector3(0, .4, 0)), (R.estado || '').toUpperCase(), { cor: '#122E43', dy: -150, tam: 54, corTexto: '#FFD166' }, 2.2),
  ];
  const destaques = [];
  falas.forEach(f => { if (f.destaque) destaques.push({ t0: f.t0 + .3, t1: f.t1 + .1, linhas: f.destaque }); });

  const sons = [];
  cortes.forEach(t => sons.push({ t: t - .25, som: 'whoosh-medium-soft', vol: .45 }));
  rotulos.forEach(r => { const f = falas[iDe(r.cena)]; if (f) sons.push({ t: f.t0 + r.a, som: 'pop-small-in', vol: .3 }); });
  destaques.forEach(d => sons.push({ t: d.t0, som: 'sting-warm-short', vol: .4 }));
  const naCidade = t => /^cidade/.test(tipo(idx(t)));
  const trilhos = { chuva: t => (naCidade(t) ? .55 : (tipo(idx(t)) === 'estado' || tipo(idx(t)) === 'brasil') ? .25 : 0), agua: () => 0 };

  const tmp = new THREE.Vector3();
  function atualizar(t) {
    const i = idx(t), tp = tipo(i);
    if (/^cidade/.test(tp)) {
      E.camera(planos, t);
      E.clima(tp === 'cidade_gancho' ? .8 : .55, 0);
      E.nuvens(t, .8);
      E.estado.urbano = .03;
      M.camera.getWorldDirection(tmp);
      E.chuva(t, tp === 'cidade_gancho' ? .6 : .35, M.camera.position.clone().addScaledVector(tmp, 9), (x, z) => (z > 14 ? -7 : z < -22 ? -1.4 : .03));
      C.rua.visible = true; C.rua.position.y = .03; ondular(C.rua, t, .015, 1.4);
      C.matChao.roughness = .5; C.matChao.envMapIntensity = .9; C.rio.position.y = -1.4; ondular(C.rio, t, .06, 1.2);
      C.laminaFace.visible = false; C.umido.visible = false; C.filme.visible = false; C.pluv.visible = false;
      C.dren.lixo.visible = false; C.dren.queda.visible = false; C.dren.fundoPoco.visible = false;
      const [k0, k1, k2, k3, k4, k5] = C.carros;
      k0.position.set(-30 + (t * 3.6) % 64, 0, -2.4); k0.rotation.y = Math.PI / 2;
      k1.position.set(30 - (t * 3 + 26) % 64, 0, -5.1); k1.rotation.y = -Math.PI / 2;
      k2.position.set(2.1, 0, 10 - (t * 2.4) % 30); k2.rotation.y = Math.PI; k3.position.set(-2.1, 0, -14); k4.position.set(-17, 0, -2.4); k4.rotation.y = Math.PI / 2; k5.position.set(14, 0, -5.1);
      const f = falas[i], fr = Math.floor(t * tempos.fps);
      for (const q of [A, B]) {
        const ws = {};
        for (const [lado, g, a, b] of gestos[q]) { const w = janela(t, a, b, .38); if (w > (ws[lado]?.peso || 0)) ws[lado] = { tipo: g, peso: w }; }
        const falando = f.quem === q && t >= f.t0 - .1 && t <= f.t1 + .1;
        const outro = POS[q === A ? B : A];
        const olhar = M.camera.position.clone();
        if (!falando) olhar.lerp(new THREE.Vector3(outro[0], 1.55, outro[1]), .75);
        if (ws.D?.tipo === 'cima') olhar.lerp(new THREE.Vector3(POS[q][0] - 3, 22, POS[q][1] - 12), ws.D.peso * .8);
        const [x, z] = POS[q];
        const boca = tempos.bocas?.[q]?.[fr] || 0;
        E.posarP(q, t, { pos: [x, z], rumo: Math.atan2(M.camera.position.x - x, M.camera.position.z - z) * .5, andar: 0, fase: 0, olhar, gestos: ws, boca,
          chiado: falando ? tempos.chiado[fr] || 0 : 0, humor: { ergue: .45, sorriso: tp === 'cidade_final' && t > f.t1 - 3 ? .9 : .4 }, inclinar: .3 * (ws.E?.peso || 0), aceno: boca * .3, y: .15 });
      }
      return null;
    }
    // ---- estúdio
    const k = clamp((t - tIni(i)) / (tFim(i) - tIni(i)));
    const fEl = tp === 'globo_pacifico' ? 0 : tp === 'globo_elnino' ? smooth(clamp((t - falas[i].t0 - 2.2) / 3.2)) : 1;
    globo.grupo.visible = /^globo/.test(tp); mapa.grupo.visible = !globo.grupo.visible;
    globo.grupo.rotation.y = tp === 'globo_america' ? 0 : Math.sin(t * .05) * .02;
    const cam = cameraEstudio(i, t);
    globo.atualizar(t, fEl, cam);
    const cores = tp === 'brasil' ? smooth(clamp((t - falas[i].t0) / 1.2)) : 1;
    mapa.atualizar(t, { cores, destaque: tp === 'estado' ? smooth(clamp((t - falas[i].t0 - .8) / 1)) : 0 });
    // chuva sobre o Sul e sol no Norte/Nordeste
    const cSul = pM(mapa.centroGrupo('sul')), cNE = pM(mapa.centroGrupo('norte_nordeste'));
    // no plano do estado: Sul com chuva; Sudeste/Centro chuva fraca + sol; Norte/Nordeste só sol
    const intEstado = R.grupo === 'sul' ? .45 : R.grupo === 'centro_sudeste' ? .12 : 0;
    const intSul = mapa.grupo.visible ? (tp === 'brasil' ? .9 : tp === 'estado' ? intEstado : .35) : 0;
    const centroChuva = tp === 'estado' && R.grupo === 'sul' ? alvoEstado : cSul;
    atualizarChuva(chuvaMapa, t, intSul, centroChuva, () => off + .3, .1, null, 5.5, off + 9);
    const solNoEstado = tp === 'estado' && R.grupo !== 'sul';
    solNE.visible = mapa.grupo.visible && (tp === 'brasil' || solNoEstado || R.grupo === 'norte_nordeste');
    if (solNoEstado) solNE.position.copy(alvoEstado).add(new THREE.Vector3(1.8, 4 + Math.sin(t * 2) * .2, -1));
    else solNE.position.copy(cNE).add(new THREE.Vector3(0, 5 + Math.sin(t * 2) * .2, 0));
    halo.scale.setScalar(4 * (1 + .1 * Math.sin(t * 4)));
    return { cena: S.scene, cam };
  }

  function desenhar(ctx, t) {
    const i = idx(t), tp = tipo(i);
    const cam = /^cidade/.test(tp) ? M.camera : S.camera;
    OV.vinheta(ctx, .35);
    if (tp === 'cidade_gancho') titulo(ctx, t);
    for (const r of rotulos) {
      const f = falas[iDe(r.cena)]; if (!f || tp !== r.cena) continue;
      OV.rotulo(ctx, cam, r.ponto().toArray(), r.txt, janela(t, f.t0 + r.a, tFim(i) - .1, .3), r.opts);
    }
    for (const d of destaques) OV.destaque(ctx, d.linhas, d.t0, d.t1, t, { y: 420 });
    OV.desenharLegenda(ctx, blocos, t);
    OV.marca(ctx, E.handle, t, fim);
    OV.kicker(ctx, `FONTES: ${R.fontes || 'NOAA · OMM · INMET'}`);
    for (const k of cortes) OV.transicao(ctx, k, t, .5);
  }
  function titulo(ctx, t) {
    const a = janela(t, .2, falas[0].t1 - .6, .35);
    (R.titulo_capa || []).forEach((ln, k) => {
      const x = clamp((t - .2 - k * .18) / .45), c = 1.70158, e = 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2);
      ctx.save(); ctx.globalAlpha = clamp(a * 1.3); ctx.translate(540, 440 + k * 130); ctx.scale(e, e);
      ctx.font = `900 ${k ? 96 : 130}px Poppins`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
      ctx.lineWidth = 24; ctx.strokeStyle = '#122E43'; ctx.strokeText(ln, 0, 0);
      ctx.fillStyle = k ? '#ffffff' : '#ff7a45'; ctx.fillText(ln, 0, 0); ctx.restore();
    });
  }
  return { atualizar, desenhar, sons, trilhos, planos, fim };
}
