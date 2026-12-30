// Alerta em 3D — serve para QUALQUER canal da rede: lê o roteiro do
// "Comunicado em dupla" (convertido por tools/de_comunicado.py). Bia e Bira
// juntos na calçada, o clima da cidade 3D segue o tipo de aviso (chuva forte,
// granizo, vento, calor, frio, nevoeiro) e as placas mostram exatamente os
// dados do roteiro (grau, quando, onde, números, contatos de emergência).
import * as THREE from 'three';
import { janela, ramp, clamp, lerp, smooth, easeIO, easeOut, chaves } from '../../engine/nucleo.js';
import { ondular, viatura } from '../../engine/cidade.js';
import * as OV from '../../engine/overlay.js';

export function criarTema(E) {
  const { tempos, cidade: C, mundo: M, roteiro: R } = E;
  const cenas = tempos.cenas, fim = tempos.duracao;
  const falas = cenas.map(c => c.falas[0]);
  const corte = i => cenas[i].t0 - .2;
  const cortes = cenas.slice(1).map((_, i) => corte(i + 1));
  const tIni = i => (i === 0 ? 0 : corte(i)), tFim = i => (i === cenas.length - 1 ? fim + 1 : corte(i + 1));
  const idx = t => { let i = 0; while (i < cenas.length - 1 && t >= corte(i + 1)) i++; return i; };
  const ev = new Set(R.eventos || ['chuva']);
  const cor = OV.COR_GRAU[R.grau] || OV.COR_GRAU.laranja;
  const corTxt = R.grau === 'vermelho' ? '#FF7A6B' : cor;      // vermelho puro some sobre o azul-escuro
  const [A, B] = R.personagens || ['bia', 'bira'];
  const POS = { [A]: [-5.5, 8.75], [B]: [-4.45, 8.95] };
  const meio = [-4.97, 8.85];

  // ------------------------------------------------- clima do aviso
  const chuvoso = ev.has('chuva') || ev.has('granizo') || ev.has('vento');
  const flashes = [];
  if (ev.has('chuva') || ev.has('granizo')) for (let t = 1.2; t < fim; t += 4.3 + (flashes.length % 3) * .9) flashes.push(t);
  const granizo = ev.has('granizo') ? E.particulas({ tipo: 'granizo', n: 700 }) : null;
  const folhas = ev.has('vento') ? E.particulas({ tipo: 'folhas', n: 220 }) : null;
  const vento = ev.has('vento') ? .55 : .18;
  const CAPA = .8;                                   // a capa ocupa o começo do vídeo
  const vtr = viatura(); vtr.position.set(-2.35, 0, 4.4); vtr.rotation.y = .25; M.scene.add(vtr);
  // rua alagando: só quando o AVISO fala em alagamento, inundação ou enxurrada
  const iAgua = R.alaga ? Math.min(1, falas.length - 1) : -1;
  const corteAgua = iAgua >= 0 ? falas[iAgua].t0 + (falas[iAgua].t1 - falas[iAgua].t0) * .5 : 0;

  // ------------------------------------------------- câmera por cena
  const dupla = (a, b, z0 = 15.2, z1 = 14.3) => [{ t0: a, t1: b, de: { p: [-4.1, 1.85, z0], a: [-4.97, 2.15, 8.85], fov: 44 }, ate: { p: [-4.3, 1.82, z1], a: [-4.97, 2.18, 8.85], fov: 43 } }];
  const close = (q, a, b) => { const [x, z] = POS[q]; return [{ t0: a, t1: b, de: { p: [x + .6, 1.7, z + 5.0], a: [x, 2.1, z], fov: 40 }, ate: { p: [x + .5, 1.7, z + 4.4], a: [x, 2.12, z], fov: 40 } }]; };
  const SHOTS = {
    abertura: (i, a, b) => [{ t0: a, t1: Math.min(b, 3.2), de: { p: [10, 24, 30], a: [0, 0, -16], fov: 50 }, ate: { p: [6, 18, 26], a: [-2, 0, -12], fov: 50 }, tremor: .05 },
      { t0: Math.min(b, 3.2), t1: b, de: { p: [6, 18, 26], a: [-2, 0, -12], fov: 50 }, ate: { p: [-4.1, 1.85, 15.2], a: [-4.97, 2.15, 8.85], fov: 44 }, curva: easeOut }],
    alerta: (i, a, b) => dupla(a, b), cartaz: (i, a, b) => dupla(a, b),
    numero: (i, a, b) => close(falas[i].quem, a, b),
    frase: (i, a, b) => close(falas[i].quem, a, b),
    agua: (i, a, b) => [{ t0: a, t1: corteAgua, de: { p: [-2.6, 2.7, 15.5], a: [-.6, .5, 0], fov: 50 }, ate: { p: [-1.4, 2.0, 13.4], a: [-.4, .5, -1], fov: 48 }, tremor: .06 }, ...dupla(corteAgua, b)],
    cta: (i, a, b) => [{ t0: a, t1: b, de: { p: [-4.2, 1.82, 14.6], a: [-4.97, 2.15, 8.85], fov: 43 }, ate: { p: [-3.2, 3.6, 18.0], a: [-4.8, 2.0, 7.5], fov: 46 } }],
  };
  const planos = cenas.flatMap((_, i) => {
    const tp = falas[i].cena || 'frase';
    if (i === 0 && tp !== 'abertura') return SHOTS.abertura(i, tIni(i), tFim(i));   // alerta que já começa na placa
    if (i === iAgua && i > 0) return SHOTS.agua(i, tIni(i), tFim(i));
    return (SHOTS[tp] || SHOTS.frase)(i, tIni(i), tFim(i));
  });

  // ------------------------------------------------- gestos
  const gestos = { [A]: [], [B]: [] };
  falas.forEach((f, i) => {
    const q = f.quem, a = f.t0, b = f.t1, ou = q === A ? B : A;
    const tp = f.cena;
    if (tp === 'cta') { gestos[q].push(['D', 'pare', a + .1, a + 1.8], ['E', 'explica', a + 1.6, b]); gestos[ou].push(['E', 'explica', a + 1.9, b]); }
    else if (tp === 'numero') gestos[q].push(['E', 'explica', a + .1, b - .1], ['D', 'mostra', a + .8, b - .3]);
    else if (tp === 'frase') gestos[q].push(['D', 'pare', a + .2, a + Math.min(2.4, b - a)], ['E', 'explica', a + 1.5, b - .1]);
    else if (i === 0 && chuvoso) gestos[q].push(['D', 'cima', a + .2, a + Math.min(2.6, b - a - .2)], ['E', 'explica', a + 2.2, b - .1]);
    else gestos[q].push(['E', 'explica', a + .1, b - .1]);
  });

  // ------------------------------------------------- overlays e sons
  if (iAgua > 0) cortes.push(corteAgua);
  const emerg = f => { const p = (f.palavras || []).find(x => /^emerg/i.test(x.w)); return f.dados?.orientacao ? (p ? p.t0 : f.t0 + (f.t1 - f.t0) * .5) : f.t0; };
  const blocos = OV.montarLegendas(tempos);
  const sons = [{ t: .3, som: 'notification-alert-clear', vol: .6 }];
  cortes.forEach(t => sons.push({ t: t - .25, som: 'whoosh-medium-soft', vol: .45 }));
  flashes.forEach((t, k) => sons.push({ t: t + .4 + (k % 2) * .35, som: 'trovao', vol: .8 }));
  falas.forEach((f, i) => {
    if (f.cena === 'numero') sons.push({ t: f.t0 + .25, som: 'sting-warm-short', vol: .4 });
    if (f.cena === 'cartaz' || f.cena === 'alerta') sons.push({ t: (i === 0 ? 2.4 : f.t0 + .25), som: 'impact-light-firm', vol: .4 });
    if (f.cena === 'cta') sons.push({ t: emerg(f) + .1, som: 'pop-medium-in', vol: .45 }, { t: emerg(f) + .3, som: 'pop-medium-in', vol: .4 });
  });
  const forcaChuva = ev.has('chuva') || ev.has('granizo') ? 1 : .3;      // aviso só de vento: garoa
  const intChuva = t => (chuvoso ? (.85 + .15 * Math.sin(t * .7)) * forcaChuva : 0);
  const trilhos = { chuva: intChuva, agua: t => (R.alaga && iAgua > 0 && t > tIni(iAgua) && t < corteAgua ? .9 : chuvoso ? .35 : 0) };

  const i0 = t => t < Math.min(tFim(0), 3.2);
  const tmp = new THREE.Vector3();
  function atualizar(t) {
    const pl = E.camera(planos, t);
    let fl = 0;
    for (const tf of flashes) { const d = t - tf; if (d >= 0 && d < .45) fl = Math.max(fl, (d < .08 ? 1 : d < .16 ? .35 : d < .24 ? .8 : 0) * (1 - d / .45)); }
    if (ev.has('calor') && !chuvoso) { E.ceuHora(13.2, .05, 0); }
    else if (ev.has('frio') && !chuvoso) { E.ceuHora(8.5, .55, 0); M.scene.fog.color.set('#b8c9da'); M.scene.fog.near = 20; M.scene.fog.far = 120; }
    else if (ev.has('nevoeiro') && !chuvoso) { E.ceuHora(8, .7, 0); M.scene.fog.color.set('#c9d0d6'); M.scene.fog.near = 6; M.scene.fog.far = 55; }
    else E.clima(.95 + .05 * Math.sin(t), fl);
    if (fl > .3) { M.camera.position.x += Math.sin(t * 90) * .03 * fl; M.camera.position.y += Math.cos(t * 77) * .025 * fl; }
    E.raio.visible = fl > .5; E.raio.position.set(-10 + (flashes.findIndex(x => t - x >= 0 && t - x < .45) % 3) * 12, 0, -40);
    E.nuvens(t, chuvoso ? 1 : ev.has('calor') ? 0 : .5);
    const naRua = iAgua > 0 && t >= tIni(iAgua) && t < corteAgua;
    const kAgua = naRua ? smooth((t - tIni(iAgua)) / Math.max(.5, corteAgua - tIni(iAgua) - .3)) : 0;
    const nivel = R.alaga ? (naRua ? .12 + .5 * kAgua : i0(t) ? .3 : .12) : .06;   // na calçada a água não cobre os pés
    E.estado.urbano = chuvoso || R.alaga ? nivel : -1; E.estado.rio = R.alaga ? -.5 : -1.2;
    M.camera.getWorldDirection(tmp);
    const centro = M.camera.position.clone().addScaledVector(tmp, 9);
    const chao = (x, z) => (z > 14 ? -7 : z < -22 ? -1.2 : Math.max(0, E.estado.urbano));
    E.chuva(t, intChuva(t), centro, chao, vento);
    if (granizo) E.atualizarParticulas(granizo, t, .9, centro, chao, vento);
    if (folhas) E.atualizarParticulas(folhas, t, 1, centro, chao, vento * 2);
    C.matChao.roughness = chuvoso ? .4 : .9; C.matChao.envMapIntensity = chuvoso ? 1.1 : .35;
    C.rua.visible = chuvoso || !!R.alaga; C.rua.position.y = nivel; ondular(C.rua, t, R.alaga ? .06 : .02, 1.6);
    C.rua.material.color.set(R.alaga ? '#4f7f8c' : '#4d8790'); C.rua.material.opacity = R.alaga ? .93 : .74;
    C.rio.position.y = E.estado.rio; ondular(C.rio, t, .08, 1.5);
    C.laminaFace.visible = false; C.umido.visible = false; C.filme.visible = false; C.pluv.visible = false;
    C.dren.lixo.visible = false; C.dren.queda.visible = false; C.dren.fundoPoco.visible = false;
    C.matJanela.emissiveIntensity = chuvoso ? .5 : 0;
    const [k0, k1, k2, k3, k4, k5] = C.carros;
    k0.position.set(-30 + (t * 3.2) % 64, 0, -2.4); k0.rotation.y = Math.PI / 2;
    k1.position.set(30 - (t * 2.6 + 26) % 64, 0, -5.1); k1.rotation.y = -Math.PI / 2;
    k2.position.set(2.1, 0, -1.5); k2.rotation.y = Math.PI; k3.position.set(1.7, 0, 4.2); k3.rotation.set(0, .1, 0);
    if (naRua) {   // carro parado que começa a boiar
      const b = clamp((nivel - .3) / .2); k3.position.set(.9 + b * .9, b * .16 + Math.sin(t * 2.1) * .03 * b, 5.2 + b * .6); k3.rotation.set(.03 * b * Math.sin(t * 1.7), .1 + b * .5, .05 * b * Math.sin(t * 2.3));
    }
    vtr.userData.piscar(t);
    k4.position.set(-17, 0, -2.4); k4.rotation.y = Math.PI / 2; k5.position.set(14, 0, -5.1); k5.rotation.y = -Math.PI / 2;

    // a dupla: quem fala olha para a câmera, quem escuta olha para quem fala
    const i = idx(t), fala = falas[i], fr = Math.floor(t * tempos.fps);
    for (const q of [A, B]) {
      const ws = {};
      for (const [lado, tp, a, b] of gestos[q]) { const w = janela(t, a, b, .38); if (w > (ws[lado]?.peso || 0)) ws[lado] = { tipo: tp, peso: w }; }
      const falando = fala.quem === q && t >= fala.t0 - .1 && t <= fala.t1 + .1;
      const outro = POS[q === A ? B : A];
      let olhar = M.camera.position.clone();
      if (!falando) olhar.lerp(new THREE.Vector3(outro[0], 1.55, outro[1]), .75);
      if (ws.D?.tipo === 'cima') olhar.lerp(new THREE.Vector3(POS[q][0] - 3, 22, POS[q][1] - 12), ws.D.peso * janela(t, fala.t0, fala.t0 + 1.6, .3) * .85);
      const [x, z] = POS[q];
      const rumo = Math.atan2(M.camera.position.x - x, M.camera.position.z - z) * .5 + (falando ? 0 : (outro[0] - x) * .25);
      const boca = (tempos.bocas && tempos.bocas[q]) ? (tempos.bocas[q][fr] || 0) : (falando ? tempos.boca[fr] || 0 : 0);
      E.posarP(q, t, { pos: [x, z], rumo, andar: 0, fase: 0, olhar, gestos: ws, boca, chiado: falando ? (tempos.chiado[fr] || 0) : 0,
        humor: { ergue: .45, angulo: fala.cena === 'cta' ? 0 : -.35, sorriso: fala.cena === 'cta' ? .6 : 0 },
        inclinar: .35 * (ws.E?.peso || 0), aceno: boca * .3, y: .15 });
    }
    return pl;
  }

  function desenhar(ctx, t) {
    const i = idx(t), f = falas[i], tp = f.cena;
    OV.vinheta(ctx, .45);
    if (ev.has('calor') && !chuvoso) OV.calor(ctx, .8, t);
    OV.bordaAlerta(ctx, cor, t, 1);
    if (R.simulacao) OV.marcaSimulacao(ctx);
    // abertura (ou 1ª placa): faixa do alerta
    const fimBanner = falas[0].t1 + .1;
    OV.bannerAlerta(ctx, R, CAPA, fimBanner, t);
    if ((R.cidades || []).length > 1) OV.cidadesAviso(ctx, R.cidades, CAPA + .7, fimBanner, t, 670, 7, R.total_cidades);
    let mostrouNumeros = falas.some(x => x.cena === 'numero');
    falas.forEach((fl, k) => {
      const a = fl.t0 - .05, b = fl.t1 + .2;
      if (fl.dados.avisamos) { OV.confronto(ctx, fl.dados, a, b, fl.t0 + (fl.t1 - fl.t0) * .42, t); return; }   // Previsto x Aconteceu
      if ((fl.cena === 'cartaz' || fl.cena === 'alerta') && (k > 0 || falas.length < 3)) {
        const d = Object.assign({ titulo: fl.dados.titulo || fl.dados.risco || fl.dados.nome, _cena: fl.cena }, fl.dados);
        // placa e, em seguida, os números do aviso bem grandes
        const nums = mostrouNumeros ? [] : (R.numeros || []); mostrouNumeros = mostrouNumeros || nums.length > 0;
        const ini = k === 0 ? fimBanner : a, meio = nums.length ? ini + (b - ini) * .5 : b;
        if (nums.length) delete d.detalhe;
        OV.placaAviso(ctx, d, R.grau, ini, meio, t);
        nums.forEach((n, j) => { const p = (b - meio) / nums.length, t0 = meio + .1 + j * p; OV.destaque(ctx, [n.valor + ' ' + n.unidade.split(' ')[0], n.rotulo + (n.unidade.includes(' ') ? ' · ' + n.unidade.replace(/^\S+\s/, '') : '')], t0, t0 + p - .35, t, { y: 430, cor: corTxt }); });
      }
      if (fl.cena === 'numero') OV.destaque(ctx, [fl.dados.numero || '', [fl.dados.sub, fl.dados.local].filter(Boolean).join(' · ')], fl.t0 + .2, fl.t1 + .1, t, { y: 420, cor: corTxt });
      if (fl.cena === 'frase' && fl.dados.orientacao) OV.orientacao(ctx, fl.dados.orientacao, fl.t0 + .1, fl.t1 + .1, t, 300, fl.dados.cartao);
      if (fl.cena === 'cta') {
        const te = emerg(fl), d = Object.assign({}, fl.dados); if (/199|193/.test(d.sub || '')) d.sub = '@' + E.handle;
        if (d.orientacao) OV.orientacao(ctx, d.orientacao, fl.t0 + .1, te - .15, t);
        OV.ctaEmergencia(ctx, d, te, t);
      }
    });
    if (iAgua > 0 && t > tIni(iAgua) && t < corteAgua) OV.rotulo(ctx, M.camera, [1.6, .6, 4.6], falas.some(x => x.dados.avisamos) ? 'RIO ACIMA DA COTA' : 'RISCO DE ALAGAMENTO', janela(t, tIni(iAgua) + .8, corteAgua - .1, .3), { cor: '#D92B2B', dy: -130, tam: 46, sub: 'cena ilustrativa' });
    if (t > CAPA) OV.ticker(ctx, R.ticker, t, cor, 1545);   // abaixo da legenda: não corta os personagens
    OV.desenharLegenda(ctx, blocos, t);
    OV.marca(ctx, E.handle, t, fim);
    OV.kicker(ctx, R.fonte ? `FONTE: ${String(R.fonte).split(/[—(]/)[0].trim().toUpperCase()}` : (R.selo || 'ALERTA'));
    for (const k of cortes) OV.transicao(ctx, k, t, .5);
    OV.clarao(ctx, t, CAPA);
  }
  return { atualizar, desenhar, sons, trilhos, planos, fim };
}
