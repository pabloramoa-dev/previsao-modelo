// Previsão de AMANHÃ (18h) com a cidade 3D ao fundo.
// Cada fala do boletim vira um "momento de amanhã": o relógio da cena anda
// pelas horas e o céu, as nuvens e a chuva seguem a previsão hora a hora do
// local de referência (roteiro.previsao.horas). Nada aqui é fixo para um dia:
// o roteiro é gerado a partir do snapshot real (gerar_roteiro.py).
import * as THREE from 'three';
import { chaves, janela, ramp, clamp, lerp, smooth, easeIO, easeOut } from '../../engine/nucleo.js';
import { ondular } from '../../engine/cidade.js';
import { caminhada } from '../../engine/bira.js';
import * as OV from '../../engine/overlay.js';

export function criarTema(E) {
  const { tempos, cidade: C, mundo: M, roteiro: R } = E;
  const prev = R.previsao || { horas: [], dia: '' };
  const H = prev.horas.length ? prev.horas : [{ h: 0, temp: 25, prob: 0, mm: 0, nuvens: 30 }];
  const serie = (k, h) => {
    const hh = clamp(h, H[0].h, H[H.length - 1].h);
    let i = 0; while (i < H.length - 2 && H[i + 1].h <= hh) i++;
    const a = H[i], b = H[Math.min(i + 1, H.length - 1)];
    return lerp(a[k] ?? 0, b[k] ?? 0, b.h === a.h ? 0 : clamp((hh - a.h) / (b.h - a.h)));
  };
  const nublado = h => clamp(serie('nuvens', h) / 100);
  const chuvaH = h => clamp(Math.max(serie('mm', h) / 2.5, serie('prob', h) >= 28 ? .22 : 0));

  const cenas = tempos.cenas, fim = tempos.duracao;
  const falas = cenas.map(c => c.falas[0]);
  const corte = i => cenas[i].t0 - .2;
  const cortes = cenas.slice(1).map((_, i) => corte(i + 1));
  const tIni = i => (i === 0 ? 0 : corte(i)), tFim = i => (i === cenas.length - 1 ? fim + 1 : corte(i + 1));

  // ------------------------------------------- tipo de cada momento
  const tipo = falas.map((f, i) => {
    if (i === 0) return 'abertura';
    if (f.tipo === 'cta' || i === falas.length - 1) return 'cta';
    if (f.tipo === 'resumo') return 'quadro';
    if (f.tipo === 'gancho' && f.dados?.tema === 'chuva') return 'chuva';
    if (f.tipo === 'gancho' && f.dados?.tema === 'calor') return 'calor';
    if (f.tipo === 'gancho') return 'destaque';
    return 'dica';
  });
  const horaChuva = (() => {
    const c = falas.find(f => f.dados?.tema === 'chuva'); const mh = String(c?.dados?.numero || '').match(/^(\d{1,2})h$/);
    if (mh && +mh[1] < 24) return +mh[1];   // só quando o destaque é um horário ("15h"), não "26 mm"
    const pico = H.reduce((m, x) => (x.mm > m.mm && x.h >= 9 ? x : m), { mm: 0, h: 15 });   // sem hora no texto: pico de chuva do dia
    return pico.mm > 0 ? pico.h : 15;
  })();
  // hora mais quente do dia (para o momento do calor)
  const hQuente = H.reduce((m, x) => ((x.sens ?? x.temp) > (m.sens ?? m.temp) ? x : m), H[0]).h;
  const FAIXA = {
    abertura: [5.7, 9.2], chuva: [horaChuva - 1, horaChuva + 4.5], calor: [hQuente - 1.2, hQuente + .3],
    quadro: [14.5, 15.8], dica: [16, 17.3], destaque: [12, 13], cta: [19.6, 20.9],
  };
  const hora = t => {
    let i = 0; while (i < cenas.length - 1 && t >= corte(i + 1)) i++;
    const [h0, h1] = FAIXA[tipo[i]];
    return lerp(h0, h1, clamp((t - tIni(i)) / (Math.min(tFim(i), fim) - tIni(i))));
  };

  // ------------------------------------------- câmera por tipo
  const BX = -5.0, BZ = 8.8;
  const SHOTS = {
    abertura: (a, b) => [{ t0: a, t1: 3.4, de: { p: [0.5, 16, 26], a: [7, 4, -50], fov: 50 }, ate: { p: [0.2, 14, 20], a: [7, 3.5, -50], fov: 50 }, tremor: .02 },
      { t0: 3.4, t1: falas[0].t1 - .8, de: { p: [0.2, 14, 20], a: [7, 3.5, -50], fov: 50 }, ate: { p: [-2.6, 1.85, 15.0], a: [-5.0, 1.45, 7.5], fov: 40 }, curva: x => easeOut(x) * .9 + easeIO(x) * .1, tremor: .02 },
      { t0: falas[0].t1 - .8, t1: b, de: { p: [-2.6, 1.85, 15.0], a: [-5.0, 1.45, 7.5], fov: 40 }, ate: { p: [-3.3, 1.7, 13.0], a: [-5.0, 1.5, 8.8], fov: 36 } }],
    chuva: (a, b) => [{ t0: a, t1: b, de: { p: [-3.7, .8, 12.6], a: [-5, 2.0, 8.8], fov: 46 }, ate: { p: [-2.4, 2.8, 14.4], a: [2, 26, -18], fov: 58 } }],
    calor: (a, b) => [{ t0: a, t1: b, de: { p: [-3.3, 1.55, 12.8], a: [-5.0, 1.75, 8.8], fov: 40 }, ate: { p: [-3.6, 1.6, 11.6], a: [-5.0, 1.78, 8.8], fov: 38 } }],
    destaque: (a, b) => SHOTS.calor(a, b),
    quadro: (a, b) => [{ t0: a, t1: b, de: { p: [-8, 27, 30], a: [2, -2, -26], fov: 50 }, ate: { p: [6, 24, 28], a: [0, -2, -28], fov: 50 } }],
    dica: (a, b) => [{ t0: a, t1: b, de: { p: [-3.4, 1.7, 13.2], a: [-5.0, 1.78, 8.8], fov: 42 }, ate: { p: [-3.7, 1.7, 12.0], a: [-5.0, 1.8, 8.8], fov: 40 } }],
    cta: (a, b) => [{ t0: a, t1: b, de: { p: [-3.6, 1.75, 12.4], a: [-5.0, 1.8, 8.8], fov: 40 }, ate: { p: [-1.6, 4.2, 17.5], a: [-4.2, 1.7, 5.5], fov: 46 } }],
  };
  const ab = R.camera_abertura;   // cenário pode trazer o seu enquadramento de abertura
  if (ab) SHOTS.abertura = (a, b) => [{ t0: a, t1: 3.4, de: ab.de, ate: ab.ate, tremor: .02 },
    { t0: 3.4, t1: falas[0].t1 - .8, de: ab.ate, ate: { p: [-2.6, 1.85, 15.0], a: [-5.0, 1.45, 7.5], fov: 40 }, curva: x => easeOut(x) * .9 + easeIO(x) * .1, tremor: .02 },
    { t0: falas[0].t1 - .8, t1: b, de: { p: [-2.6, 1.85, 15.0], a: [-5.0, 1.45, 7.5], fov: 40 }, ate: { p: [-3.3, 1.7, 13.0], a: [-5.0, 1.5, 8.8], fov: 36 } }];
  if (E.nuvensObj) E.nuvensObj.grupo.position.y = R.nuvens_acima ?? 8;   // nuvens acima das tomadas aéreas
  const planos = cenas.flatMap((_, i) => SHOTS[tipo[i]](tIni(i), tFim(i)));

  // ------------------------------------------- gestos e humor
  const gestos = [];
  falas.forEach((f, i) => {
    const a = f.t0, b = f.t1;
    switch (tipo[i]) {
      case 'abertura': gestos.push(['E', 'explica', b - 2.4, b]); break;
      case 'chuva': gestos.push(['D', 'cima', a + .1, b - .2]); break;
      case 'calor': case 'destaque': gestos.push(['E', 'explica', a + .2, b - .2], ['D', 'mostra', a + 1.2, b - .6]); break;
      case 'dica': gestos.push(['E', 'explica', a + .1, b - .1], ['D', 'explica', a + .8, b - .3]); break;
      case 'cta': gestos.push(['D', 'vem', a + .1, a + 1.8], ['E', 'explica', a + .3, fim - 1.2], ['D', 'explica', a + 1.9, fim - 1.2]); break;
    }
  });
  const humorDe = tp => ({ abertura: { ergue: .45, sorriso: .9, assimetria: .4 }, chuva: { ergue: .55, sorriso: .4 }, calor: { ergue: .7, sorriso: .5, angulo: -.15 },
    destaque: { ergue: .5, sorriso: .6 }, quadro: { ergue: .2, sorriso: .7 }, dica: { ergue: .3, sorriso: .8 }, cta: { ergue: .45, sorriso: 1 } }[tp]);

  // ------------------------------------------- overlays derivados do texto
  const blocos = OV.montarLegendas(tempos);
  const destaques = [], dicas = [];
  let comparacao = null;
  falas.forEach((f, i) => {
    if (f.dados?.numero) destaques.push({ t0: f.t0 + .25, t1: f.t1 + .1, linhas: [f.dados.numero, f.dados.sub || ''] });
    const m = f.legenda.match(/(sobem|sobe|caem|cai|descem|desce) cerca de (\d+) graus/);
    if (m) {
      const p = f.palavras.find(w => /^(sobem|sobe|caem|cai|descem|desce)$/.test(w.w));
      const sobe = /^sobe/.test(m[1]);
      const sens = /sensação[^.]*$/i.test(f.legenda.slice(0, m.index));
      comparacao = { txt: `${sobe ? '▲ +' : '▼ −'}${m[2]}° ${sens ? 'DE SENSAÇÃO VS HOJE' : 'EM RELAÇÃO A HOJE'}`, t0: p ? p.t0 : f.t0 + 2, t1: f.t1 + .2, cor: sobe ? '#e94f37' : '#3a86c8' };
    }
    if (tipo[i] === 'dica') {
      const acha = re => f.palavras.find(w => re.test(w.w.toLowerCase()));
      for (const [re, tp, rot] of [[/água/, 'agua', 'ÁGUA'], [/protetor/, 'protetor', 'PROTETOR'], [/guarda-chuva/, 'guarda', 'GUARDA-CHUVA']]) {
        const w = acha(re); if (w) dicas.push({ tipo: tp, rotulo: rot, t0: w.t0 - .1, fim: f.t1 + .25 });
      }
    }
  });
  const iQuadro = tipo.indexOf('quadro');
  const fCta = falas[falas.length - 1];

  const sons = [];
  cortes.forEach(t => sons.push({ t: t - .25, som: 'whoosh-medium-soft', vol: .5 }));
  destaques.forEach(d => sons.push({ t: d.t0, som: 'sting-warm-short', vol: .4 }));
  dicas.forEach(d => sons.push({ t: d.t0, som: 'pop-small-in', vol: .35 }));
  if (comparacao) sons.push({ t: comparacao.t0, som: 'pop-small-in', vol: .4 });
  if (iQuadro >= 0) (falas[iQuadro].dados?.cidades || []).slice(0, 7).forEach((_, k) => sons.push({ t: falas[iQuadro].t0 + .45 + k * .12, som: 'pop-small-in', vol: .2 }));
  sons.push({ t: fCta.t0 + .3, som: 'shimmer-short-soft', vol: .35 });
  const trilhos = { chuva: t => chuvaH(hora(t)), agua: () => 0 };

  // ============================================================ quadro
  const tmp = new THREE.Vector3();
  function atualizar(t) {
    const pl = E.camera(planos, t);
    const h = hora(t), n = nublado(h), ch = chuvaH(h);
    const { dia } = E.ceuHora(h, n * .9 + ch * .1, 0);
    E.estado.urbano = -1; E.estado.rio = -1.55;
    E.nuvens(t, n * .9);
    M.camera.getWorldDirection(tmp);
    E.chuva(t, ch, M.camera.position.clone().addScaledVector(tmp, 9), (x, z) => (z > 14 ? -7 : z < -22 ? -1.55 : 0));
    C.matJanela.emissiveIntensity = (1 - dia) * 1.6;
    C.matChao.roughness = lerp(.92, .45, ch); C.matChao.envMapIntensity = lerp(.35, 1, ch);
    C.rua.visible = false;
    C.rio.position.y = -1.55;
    C.rio.material.color.set('#2f8fa8').lerp(new THREE.Color('#3b5966'), n * .6).multiplyScalar(lerp(.35, 1, dia));
    ondular(C.rio, t, .08, 1.2);
    C.laminaFace.visible = false; C.umido.visible = false; C.filme.visible = false; C.pluv.visible = false;
    C.dren.lixo.visible = false; C.dren.queda.visible = false; C.dren.fundoPoco.visible = false;
    // carros circulando (de dia mais, à noite com faróis no corpo)
    const [k0, k1, k2, k3, k4, k5] = C.carros;
    k0.position.set(-30 + (t * 4.6) % 64, 0, -2.4); k0.rotation.y = Math.PI / 2;
    k1.position.set(30 - (t * 3.8 + 26) % 64, 0, -5.1); k1.rotation.y = -Math.PI / 2;
    k2.position.set(2.1, 0, 10 - (t * 2.6) % 34); k2.rotation.y = Math.PI;
    k3.position.set(-2.1, 0, -22 + (t * 3.0 + 8) % 34); k3.rotation.y = 0;
    k4.position.set(-17, 0, -2.4); k4.rotation.y = Math.PI / 2;
    k5.position.set(14, 0, -5.1); k5.rotation.y = -Math.PI / 2;

    // apresentadora
    const ws = {};
    let olhar = M.camera.position.clone();
    for (const [lado, tp, a, b] of gestos) {
      const w = janela(t, a, b, .38);
      if (w > (ws[lado]?.peso || 0)) ws[lado] = { tipo: tp, peso: w };
      if (w > .01 && tp === 'cima') olhar.lerp(new THREE.Vector3(BX - 3, 22, BZ - 12), w * janela(t, a, a + (b - a) * .55, .3) * .85);
    }
    let i = 0; while (i < cenas.length - 1 && t >= corte(i + 1)) i++;
    const hu = humorDe(tipo[i]);
    const fr = Math.floor(t * tempos.fps);
    const rumo = Math.atan2(M.camera.position.x - BX, M.camera.position.z - BZ) * .55;
    E.posarBira(t, { pos: [BX, BZ], rumo, andar: 0, fase: 0, olhar, gestos: ws, boca: tempos.boca[fr] || 0, chiado: tempos.chiado[fr] || 0,
      humor: hu, inclinar: .4 * (ws.E?.peso || 0) + .3 * (ws.D?.peso || 0), aceno: (tempos.boca[fr] || 0) * .3, y: .15 });
    return pl;
  }

  function desenhar(ctx, t) {
    const h = hora(t), n = nublado(h), ch = chuvaH(h);
    let i = 0; while (i < cenas.length - 1 && t >= corte(i + 1)) i++;
    OV.vinheta(ctx, .3);
    if (tipo[i] === 'calor') OV.calor(ctx, janela(t, tIni(i), tFim(i), .5), t);
    const noite = h < 5.8 || h > 19.2;
    OV.relogio(ctx, prev.dia, h, serie('temp', h), { nuvens: n, chuva: ch, noite }, tipo[i] === 'quadro' ? 0 : 1);
    if (t < falas[0].t1 - 1) titulo(ctx, t);
    for (const d of destaques) OV.destaque(ctx, d.linhas, d.t0, d.t1, t, { y: 470 });
    if (comparacao) OV.chipComparacao(ctx, comparacao.txt, comparacao.t0, comparacao.t1, t, comparacao.cor);
    if (iQuadro >= 0) OV.quadro(ctx, falas[iQuadro].dados, falas[iQuadro].t0 + .1, falas[iQuadro].t1 + .3, t);
    OV.dicas(ctx, dicas, t);
    if (t > fCta.t0) ctaFinal(ctx, t);
    OV.desenharLegenda(ctx, blocos, t);
    OV.marca(ctx, E.handle, t, fim);
    OV.kicker(ctx, 'PREVISÃO DAS 18H');
    for (const k of cortes) OV.transicao(ctx, k, t, .5);
  }
  function titulo(ctx, t) {
    const a = janela(t, .2, falas[0].t1 - 1, .35);
    const linhas = R.titulo_capa || [tempos.titulo];
    linhas.forEach((ln, k) => {
      const x = clamp((t - .2 - k * .18) / .45), c = 1.70158, e = 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2);
      ctx.save(); ctx.globalAlpha = clamp(a * 1.3); ctx.translate(540, 440 + k * 120); ctx.scale(e, e);
      ctx.font = '900 104px Poppins'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
      ctx.lineWidth = 22; ctx.strokeStyle = '#122E43'; ctx.strokeText(ln, 0, 0);
      ctx.fillStyle = k === 1 ? '#FFD166' : '#ffffff'; ctx.fillText(ln, 0, 0); ctx.restore();
    });
  }
  function ctaFinal(ctx, t) {
    const d = fCta.dados || {};
    const itens = [[d.chamada || 'COMENTE SEU BAIRRO', '#e94f37'], [d.sub || 'Previsão todo dia às 6h e às 18h', '#007F87']];
    itens.forEach(([txt, cor], k) => {
      const x = clamp((t - fCta.t0 - .2 - k * .3) / .45); if (x <= 0) return;
      const c = 1.70158, e = 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2);
      ctx.save(); ctx.translate(540, 470 + k * 150); ctx.scale(e, e);
      ctx.font = k ? '800 52px Barlow' : '900 64px Poppins';
      const w = ctx.measureText(txt.toUpperCase()).width + 100;
      ctx.beginPath(); ctx.roundRect(-w / 2, -56, w, 112, 56); ctx.fillStyle = cor; ctx.fill();
      ctx.lineWidth = 7; ctx.strokeStyle = '#122E43'; ctx.stroke();
      ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(txt.toUpperCase(), 0, 4);
      ctx.restore();
    });
  }

  return { atualizar, desenhar, sons, trilhos, planos, fim };
}
