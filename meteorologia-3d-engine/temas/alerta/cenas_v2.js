// Alerta 3D — modelo 2 (piloto de 02/01/2027, direção inspirada no cinetic).
// Regra única: a imagem prova o que a voz diz, no segundo em que diz.
//   abertura -> temporal na rua + título; cidades acendem quando são faladas;
//   vento    -> árvores dobram, guarda-chuva voa, o número inclina;
//   granizo  -> pedras batem no carro e na palavra;
//   chuva    -> rua com água, o número enche;
//   validade -> linha do tempo que anda com a fala;
//   o que fazer -> uma orientação por vez; fim -> caixa de comentário sendo digitada.
// Todos os números vêm do texto do aviso (dados.detalhe); sem número, só a palavra.
// Liga com `modelo: 2` no roteiro. O modelo 1 (cenas.js) segue igual.
import * as THREE from 'three';
import { W, H, janela, clamp, lerp, smooth, easeIO, easeOut, backOut, rng } from '../../engine/nucleo.js';
import { ondular, viatura, brilho } from '../../engine/cidade.js';
import * as OV from '../../engine/overlay.js';

const INK = '#0E2233', BRANCO = '#ffffff', AMARELO = '#FFD84A';
const norm = s => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^\w]/g, '');

// ------------------------------------------------------------ leitura da fala
/** instante em que um texto (uma ou mais palavras) é falado */
function quando(pal, texto, de = 0) {
  const alvo = String(texto).split(/\s+/).map(norm).filter(Boolean);
  for (let i = de; i <= pal.length - alvo.length; i++) if (alvo.every((a, j) => norm(pal[i + j].w) === a)) return { i, t0: pal[i].t0, t1: pal[i + alvo.length - 1].t1 };
  return null;
}
const MED = /(acima de|mais de|superior(?:es)? a|a partir de|pelo menos|até)?\s*(\d+(?:[.,]\d+)?)(?:\s*(?:a|e|-|–)\s*(\d+(?:[.,]\d+)?))?\s*(km\s*\/\s*h|mm\s*\/\s*h|mm\s*\/\s*dia|mm\s+em\s+\d+\s*h(?:oras?)?|mm)(?!\w)/gi;
function medidas(v) {
  return [...String(v || '').matchAll(MED)].map(m => ({ pre: (m[1] || '').toUpperCase(), a: m[2], b: m[3] || '', un: m[4].replace(/\s*\/\s*/, '/').replace('mm/h', 'mm por hora').replace('mm/dia', 'mm no dia') }));
}
const DESVIO = /(\d+)\s*(?:º|°|graus)?\s*C?\s*(acima|abaixo) da média/i;
const TIPOS = [['vento', /^(rajadas?|ventos?|vendaval)$/, /^VENTO/i], ['granizo', /^granizo$/, /^GRANIZO/i], ['chuva', /^(chuvas?|chover)$/, /^CHUVA/i],
  ['calor', /^(temperaturas?|calor)$/, /^(RISCO|TEMPERATURA|CALOR)/i], ['umidade', /^umidade$/, /^(RISCO|UMIDADE)/i], ['validade', /^(vale|valido|valida)$/, null]];
/** parte a fala nos assuntos que ela cita: [{tipo, t0, t1, med, pal}] */
function assuntos(f, chuvoso) {
  const pal = f.palavras || [], pares = String(f.dados?.detalhe || '').split(' · ').map(p => p.split(/:\s*/)), out = [];
  for (const [tipo, re, chave] of TIPOS) {
    if ((tipo === 'calor' || tipo === 'umidade') && chuvoso) continue;
    let i = pal.findIndex(p => re.test(norm(p.w)));
    if (i < 0) continue;
    if (tipo === 'validade' && !f.dados?.quando) continue;
    while (i > 0 && /^(risco|de|queda|possibilidade|onda|com)$/.test(norm(pal[i - 1].w)) && !/[,.;:]$/.test(pal[i - 1].w)) i--;
    const par = chave && pares.find(([k]) => chave.test(k)), txt = par ? par.slice(1).join(': ') : '';
    if (tipo === 'calor' && !DESVIO.exec(txt)) continue;                 // sem número, a placa comum explica melhor
    const um = tipo === 'umidade' && /(\d+)\s*%(?:\D+(\d+)\s*%)?/.exec(txt); if (tipo === 'umidade' && !um) continue;
    out.push({ tipo, i, t0: pal[i].t0, texto: txt, med: um ? [{ pre: '', a: um[1] + '%', b: um[2] ? um[2] + '%' : '', un: 'de umidade' }] : medidas(txt) });
  }
  out.sort((a, b) => a.i - b.i);
  out.forEach((s, k) => { s.t1 = out[k + 1] ? out[k + 1].t0 : f.t1 + .12; s.pal = pal.slice(s.i, out[k + 1] ? out[k + 1].i : pal.length); });
  // assunto dito depressa (ex.: "risco de granizo"): segura a imagem até o número do próximo
  out.forEach((s, k) => { const p = out[k + 1]; if (!p || s.t1 - s.t0 >= 1.5) return; const q = p.med[0] && quando(pal, p.med[0].a, p.i); const lim = q ? q.t0 - .12 : p.t0; if (lim > p.t0) { const n = Math.min(s.t0 + 1.5, lim); s.t1 = p.t0 = Math.max(p.t0, n); } });
  return out.filter(s => s.t1 - s.t0 > .5);
}

// ------------------------------------------------------------------- letras
function fonte(ctx, px, fam = 'Poppins', peso = 900) { ctx.font = `${peso} ${Math.round(px)}px ${fam}`; }
function caber(ctx, s, larg, max, min = 40, fam = 'Poppins', peso = 900) { let f = max; fonte(ctx, f, fam, peso); while (f > min && ctx.measureText(s).width > larg) { f -= 2; fonte(ctx, f, fam, peso); } return f; }
function tinta(ctx, s, x, y, cor, larg = 18) { ctx.lineJoin = 'round'; ctx.lineWidth = larg; ctx.strokeStyle = INK; ctx.strokeText(s, x, y); ctx.fillStyle = cor; ctx.fillText(s, x, y); }
function etiqueta(ctx, s, y, cor, corTxt, k, px = 58) {
  if (k <= 0) return; ctx.save(); ctx.translate(W / 2, y); ctx.scale(backOut(k), backOut(k)); fonte(ctx, px, 'Barlow', 800); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  const w = ctx.measureText(s).width + 70; ctx.beginPath(); ctx.roundRect(-w / 2, -px * .68, w, px * 1.36, 18); ctx.fillStyle = cor; ctx.fill(); ctx.fillStyle = corTxt; ctx.fillText(s, 0, 3); ctx.restore();
}
/** escurece o topo para o texto ler bem sobre a cena */
function sombraTopo(ctx, f = .7, ate = 1000) { const g = ctx.createLinearGradient(0, 0, 0, ate); g.addColorStop(0, `rgba(6,14,24,${f})`); g.addColorStop(.6, `rgba(6,14,24,${f * .62})`); g.addColorStop(1, 'rgba(6,14,24,0)'); ctx.fillStyle = g; ctx.fillRect(0, 0, W, ate); }

export function criarTemaV2(E) {
  const { tempos, cidade: C, mundo: M, roteiro: R } = E;
  const falas = tempos.cenas.map(c => c.falas[0]), fim = tempos.duracao, CAPA = .8;
  const ev = new Set(R.eventos || ['chuva']);
  const chuvoso = ev.has('chuva') || ev.has('granizo') || ev.has('vento'), quente = ev.has('calor') && !chuvoso;
  const cor = OV.COR_GRAU[R.grau] || OV.COR_GRAU.laranja, corTxt = R.grau === 'vermelho' ? BRANCO : INK, corNum = R.grau === 'vermelho' ? '#FF8A7A' : '#FFA143';
  const [A, B] = R.personagens || ['bia', 'bira'];
  const POS = { [A]: [-5.5, 8.75], [B]: [-4.45, 8.95] };
  const selo = (R.selo_risco || R.selo || 'ALERTA').toUpperCase(), orgao = String(R.fonte || '').split(/[—(;]/)[0].trim().toUpperCase();

  // ------------------------------------------------- blocos do vídeo
  // cada bloco é um plano com um assunto só; o corte cai junto da palavra
  const blocos = [], AD = .1;
  const por = (tipo, t0, x = {}) => blocos.push({ tipo, t0: blocos.length ? Math.max(0, t0 - AD) : 0, ...x });
  const f0 = falas[0], p0 = f0.palavras || [];
  const iTot = p0.findIndex((p, i) => /^\d+$/.test(norm(p.w)) && /^(cidades|municipios)$/.test(norm(p0[i + 1]?.w || '')));
  const citadas = (R.citadas || []).map(n => ({ n, q: quando(p0, n) })).filter(c => c.q).sort((a, b) => a.q.t0 - b.q.t0).slice(0, 4);
  por('abertura', 0, { f: f0 });
  const tCid = iTot >= 0 ? p0[iTot].t0 : citadas.length ? citadas[0].q.t0 : null;
  if (tCid && tCid - CAPA > 1) por('cidades', tCid, { f: f0, total: iTot >= 0 ? p0[iTot].w.replace(/\D/g, '') : '' });
  falas.forEach((f, k) => {
    if (!k) return;
    if (f.cena === 'cta') {       // o fim pode trazer a orientação antes do convite
      const te = (f.palavras || []).find(p => /^digite|^comente/i.test(p.w));
      if (f.dados?.orientacao && te && te.t0 - f.t0 > 1.5) { por('fazer', f.t0, { f }); por('cta', te.t0, { f }); } else por('cta', f.t0, { f });
    } else if (f.cena === 'cartaz' || f.cena === 'alerta') {
      const ss = assuntos(f, chuvoso);
      if (!ss.length || ss[0].t0 - f.t0 > 1.2) por('placa', f.t0, { f });
      ss.forEach((s, j) => por(s.tipo, j === 0 && s.t0 - f.t0 <= 1.2 ? f.t0 : s.t0, { f, s }));
    } else if (f.cena === 'numero') {      // comunicados: "60 km/h" vira a cena do vento; "30 mm/h", a da chuva
      const med = medidas(f.dados?.numero), tipo = !med.length ? 'numero' : /^km/.test(med[0].un) ? 'vento' : 'chuva';
      por(tipo, f.t0, tipo === 'numero' ? { f } : { f, s: { med, pal: f.palavras || [], texto: '' } });
    } else por(f.dados?.orientacao ? 'fazer' : 'frase', f.t0, { f });
  });
  blocos.forEach((b, i) => { b.t1 = blocos[i + 1] ? blocos[i + 1].t0 : fim + 1; });
  const bloco = t => { let b = blocos[0]; for (const x of blocos) if (t >= x.t0) b = x; return b; };
  const cortes = blocos.slice(1).map(b => b.t0);

  // ------------------------------------------------- planos de câmera
  const pl = (b, p0_, a0, f0_, p1, a1, f1, x = {}) => ({ t0: b.t0, t1: b.t1, de: { p: p0_, a: a0, fov: f0_ }, ate: { p: p1, a: a1, fov: f1 }, curva: easeOut, ...x });
  const close = (b, q) => { const [x, z] = POS[q], s = x < -5 ? 1 : -1; return pl(b, [x + .5 * s, 1.8, z + 6.1], [x, 2.27, z], 41, [x + .3 * s, 1.8, z + 5.4], [x, 2.24, z], 40); };
  const dupla = b => pl(b, [-4.3, 1.8, 15.4], [-4.97, 2.2, 8.85], 44, [-4.7, 1.8, 14.5], [-4.97, 2.2, 8.85], 43);
  const PLANO = {
    abertura: b => pl(b, [.6, 11, 13.6], [0, 6.5, -30], 62, [-.4, 2.6, 8.6], [0, 7.2, -30], 58, { tremor: .05 }),
    cidades: b => quente ? pl(b, [13, 25, 27], [0, 2, -14], 50, [-7, 21, 24], [-1, 2, -14], 48) : pl(b, [13, 24, 26], [0, 3, -16], 52, [-7, 19, 22], [-1, 4, -18], 50),
    vento: b => pl(b, [-.9, 1.1, 14.2], [3.9, 3.0, 4.5], 54, [.2, 1.25, 12.6], [4.3, 2.9, 4], 52, { tremor: .11 }),
    granizo: b => pl(b, [-.9, 2.3, 10.4], [1.9, 2.15, 5], 47, [.1, 2.0, 9.4], [1.9, 1.95, 5], 45, { tremor: .07 }),
    chuva: b => pl(b, [-1.7, .95, 13.4], [.2, 2.2, 0], 55, [-1.0, 1.15, 12.2], [.3, 2.3, 0], 52, { tremor: .05 }),
    calor: b => pl(b, [1.5, 1.3, 13], [-.5, 7.5, -20], 58, [.5, 1.6, 11], [-.5, 7.8, -20], 54),
    umidade: b => PLANO.calor(b), validade: dupla, placa: dupla,
    fazer: b => close(b, b.f.quem), frase: b => close(b, b.f.quem), numero: b => close(b, b.f.quem),
    cta: b => pl(b, [-4.6, 1.8, 15.3], [-4.97, 2.25, 8.85], 44, [-4.97, 1.85, 14.5], [-4.97, 2.22, 8.85], 43),
  };
  const planos = blocos.map(b => PLANO[b.tipo](b));

  // ------------------------------------------------- objetos só deste modelo
  const vtr = viatura(); vtr.position.set(-2.2, 0, 3.6); vtr.rotation.y = .25; M.scene.add(vtr);
  const chave = new THREE.PointLight('#ffe9cf', 0, 14, 1.3); chave.position.set(-3.6, 4.2, 12.6); M.scene.add(chave);   // luz no rosto da dupla
  const gr = rng(404), PED = 260, pedras = Array.from({ length: PED }, () => [gr(), gr(), gr(), gr(), gr()]);
  const gelo = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 1), new THREE.MeshStandardMaterial({ color: '#f4faff', roughness: .25, emissive: '#9fc3dd', emissiveIntensity: .35, flatShading: true }), PED);
  gelo.frustumCulled = false; gelo.visible = false; M.scene.add(gelo);
  const folhas = ev.has('vento') ? E.particulas({ tipo: 'folhas', n: 260 }) : null;
  const granizo = ev.has('granizo') ? E.particulas({ tipo: 'granizo', n: 500 }) : null;
  const gc = new THREE.Group();    // guarda-chuva levado pelo vento
  gc.add(new THREE.Mesh(new THREE.ConeGeometry(.75, .42, 8, 1, true), new THREE.MeshStandardMaterial({ color: '#E3342B', side: THREE.DoubleSide, flatShading: true, roughness: .7 })));
  const cabo = new THREE.Mesh(new THREE.CylinderGeometry(.025, .025, 1.1, 5), new THREE.MeshStandardMaterial({ color: '#22303c' })); cabo.position.y = -.4; gc.add(cabo); gc.visible = false; M.scene.add(gc);
  const farois = [-.62, .62].map(x => { const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: brilho(), color: '#fff2c4', blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, fog: false })); s.position.set(x, .8, 2.15); s.scale.setScalar(1.5); return s; });
  farois.forEach(s => C.carros[2].add(s));
  const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(), _p = new THREE.Vector3(), _s = new THREE.Vector3(), tmp = new THREE.Vector3();
  const CX = 1.9, CZ = 5;          // carro parado que toma o granizo

  function pedrasNoCarro(t) {
    for (let i = 0; i < PED; i++) {
      const [a, b, c, d, e] = pedras[i], per = .9 + c * .35, ph = ((t + d * per) % per) / per, giro = Math.floor((t + d * per) / per);
      const x = CX + (((a + giro * .37) % 1) - .5) * 6.5, z = CZ + (((b + giro * .61) % 1) - .5) * 6;
      const teto = Math.abs(x - CX) < .85 && Math.abs(z - CZ + .2) < 1.05, capo = Math.abs(x - CX) < .95 && Math.abs(z - CZ) < 2;
      const y0 = teto ? 1.52 : capo ? .97 : .06; let y, xx = x, zz = z;
      if (ph < .45) y = y0 + (1 - ph / .45) * 9;
      else { const k = (ph - .45) / .55, v = teto || capo ? 1.5 : .5; y = Math.max(.06, y0 + 4 * v * k * (1 - k) - (teto || capo ? k * k * .5 : 0)); xx += (e - .5) * 2.6 * k; zz += (a - .3) * 1.8 * k; }
      _p.set(xx, y, zz); _q.setFromEuler(_e.set(t * 7 * a, t * 6 * b, 0)); _s.setScalar(.05 + .055 * e); gelo.setMatrixAt(i, _m.compose(_p, _q, _s));
    }
    gelo.instanceMatrix.needsUpdate = true;
  }

  // ------------------------------------------------- raios: nos cortes e na abertura
  const raios = chuvoso && (ev.has('chuva') || ev.has('granizo')) ? [CAPA + .05, CAPA + 1.5, ...blocos.filter((b, i) => i && ['cidades', 'chuva', 'validade', 'cta'].includes(b.tipo)).map(b => b.t0)] : [];
  const luzRaio = t => { let f = 0; for (const r of raios) { const d = t - r; if (d >= 0 && d < .5) f = Math.max(f, d < .1 ? 1 : d < .2 ? .25 : .6 * (1 - (d - .2) / .3)); } return f; };
  const gust = t => .62 + .25 * Math.sin(t * 2.1) + .13 * Math.sin(t * 5.3 + 1);

  // ------------------------------------------------- orientação em partes
  function partesFazer(f) {
    const txt = String(f.dados.orientacao || '').replace(/[.!]+$/, '').replace(/^durante [^,]{3,40},\s*/i, '');
    const ps = txt.split(/[.!;]\s+|\s+e\s+(?=(?:fique|não|evite|atenção|procure|afaste|desligue|beba|mantenha|busque|siga)\b)/i).map(s => s.trim()).filter(Boolean).slice(0, 3);
    let de = 0;
    return ps.map((s, i) => { const q = quando(f.palavras || [], s.split(/\s+/).slice(0, 2).join(' '), de); if (q) de = q.i + 1; return { s, t0: q ? q.t0 : f.t0 + (f.t1 - f.t0) * i / (ps.length + 1) }; });
  }
  blocos.forEach(b => {
    if (b.tipo !== 'fazer') return;
    b.itens = partesFazer(b.f);
    const em = (b.f.palavras || []).find(p => /^emerg/i.test(p.w)); b.te = em ? em.t0 : null;
  });

  // ------------------------------------------------- gestos da dupla
  const gestos = { [A]: [], [B]: [] };
  blocos.forEach(b => {
    const q = b.f.quem, ou = q === A ? B : A, a = b.t0 + .1, z = Math.min(b.t1, fim) - .1;
    if (b.tipo === 'fazer') { gestos[q].push(['D', 'pare', a, a + 1.7], ['E', 'explica', a + 1.5, z]); }
    else if (b.tipo === 'cta') { gestos[q].push(['E', 'explica', a, a + 2.2], ['D', 'mostra', a + .3, z]); gestos[ou].push(['E', 'explica', a + 1.2, z]); }
    else gestos[q].push(['E', 'explica', a, z], ['D', 'mostra', a + .6, z]);
  });

  // ------------------------------------------------- sons: presos ao que aparece
  const sons = [{ t: .25, som: 'notification-alert-clear', vol: .6 }, { t: CAPA - .02, som: 'cinematic-drum-big', vol: .5 }];
  raios.forEach((r, i) => sons.push({ t: r + .12 + (i % 2) * .15, som: 'trovao', vol: i ? .7 : 1 }));
  cortes.forEach(t => sons.push({ t: t - .16, som: 'whoosh-fast-soft', vol: .4 }));
  citadas.forEach((c, i) => sons.push({ t: c.q.t0 - .03, som: `tone-step-${i + 1}`, vol: .4 }));
  blocos.forEach(b => {
    if (b.s?.med?.length || (b.tipo === 'cidades' && b.total)) sons.push({ t: b.t0 + .3, som: 'data-number-land', vol: .45 });
    if (b.itens) b.itens.forEach(i => sons.push({ t: i.t0, som: 'impact-light-firm', vol: .35 }));
    if (b.te) sons.push({ t: b.te, som: 'pop-medium-in', vol: .45 });
    if (b.tipo === 'cta') sons.push({ t: b.t0 + .25, som: 'pop-medium-in', vol: .4 });
    if (b.tipo === 'validade') sons.push({ t: b.t0 + .2, som: 'pop-small-in', vol: .4 });
  });
  const tp = (t, k) => bloco(t).tipo === k;
  const trilhos = {
    chuva: t => (!chuvoso ? 0 : t < CAPA ? .3 : tp(t, 'chuva') ? 1.25 : ev.has('chuva') || ev.has('granizo') ? .6 : .2),
    agua: t => (tp(t, 'chuva') ? .9 : 0),
    vento: t => (ev.has('vento') ? (tp(t, 'vento') ? gust(t) * 1.3 : .25) : 0),
    granizo: t => (tp(t, 'granizo') ? 1 : 0),
  };

  // =================================================== cena 3D
  function atualizar(t) {
    const plano = E.camera(planos, t), b = bloco(t), k = clamp((t - b.t0) / (b.t1 - b.t0)), fl = luzRaio(t);
    const v = b.tipo === 'vento' ? gust(t) : ev.has('vento') ? .22 + .06 * Math.sin(t * 1.7) : .06;
    if (quente) { E.ceuHora(13.4, .03, 0); M.ceuMat.uniforms.topo.value.set('#f09a3e'); M.ceuMat.uniforms.base.value.set('#ffe3a6'); M.scene.fog.color.set('#ffd9a0'); M.scene.fog.near = 30; M.scene.fog.far = 190; M.sol.intensity = 3.6; M.sol.color.set('#ffd08a'); }
    else if (ev.has('frio') && !chuvoso) { E.ceuHora(8.5, .55, 0); M.scene.fog.color.set('#b8c9da'); M.scene.fog.near = 20; M.scene.fog.far = 120; }
    else if (ev.has('nevoeiro') && !chuvoso) { E.ceuHora(8, .7, 0); M.scene.fog.color.set('#c9d0d6'); M.scene.fog.near = 6; M.scene.fog.far = 55; }
    else {                                   // temporal escuro de verdade, janelas acesas
      E.clima(1, fl);
      M.ceuMat.uniforms.topo.value.set('#10182a'); M.ceuMat.uniforms.base.value.set('#4d5c72');
      M.scene.fog.color.set('#3d4a5e').lerp(new THREE.Color('#c5d3ea'), fl * .5); M.scene.fog.near = 16; M.scene.fog.far = 105;
      M.hemi.color.set('#8fa6c8'); M.hemi.intensity = .78 + fl * 1.9; M.sol.color.set('#a9bfe0'); M.sol.intensity = .55; M.scene.environmentIntensity = .42;
    }
    const naDupla = !['abertura', 'cidades', 'vento', 'granizo', 'chuva', 'calor', 'umidade'].includes(b.tipo);
    chave.intensity = chuvoso && naDupla ? 34 : 0;
    if (b.tipo === 'vento') M.camera.rotateZ(.035 + .03 * Math.sin(t * 1.9) * v);
    if (fl > .5) { M.camera.position.x += Math.sin(t * 90) * .025 * fl; M.camera.position.y += Math.cos(t * 77) * .02 * fl; }
    E.raio.visible = fl > .2; E.raio.position.set(b.tipo === 'abertura' ? 5 : naDupla ? -12 : -7, 0, -40); E.raio.scale.setScalar(b.tipo === 'abertura' ? 1.5 : 1.15);
    E.nuvensObj.grupo.visible = !quente; E.nuvens(t * (1 + v), chuvoso ? 1 : quente ? 0 : .5); if (chuvoso) E.nuvensObj.mat.color.set('#2c3648').lerp(new THREE.Color('#b9c8e0'), fl * .7);

    const alaga = !!R.alaga, enche = b.tipo === 'chuva' ? smooth(k * 1.15) : 0;
    const nivel = alaga ? (b.tipo === 'chuva' ? .1 + .5 * enche : naDupla ? .1 : .3) : .05;
    E.estado.urbano = chuvoso ? nivel : -1; E.estado.rio = alaga ? -.5 : -1.2;
    M.camera.getWorldDirection(tmp);
    const centro = M.camera.position.clone().addScaledVector(tmp, 9), chao = (x, z) => (z > 14 ? -7 : z < -22 ? -1.2 : Math.max(0, E.estado.urbano));
    E.chuva(t, !chuvoso ? 0 : ev.has('chuva') || ev.has('granizo') ? (b.tipo === 'granizo' ? .35 : b.tipo === 'chuva' ? 1 : .8) : .25, centro, chao, .12 + v * 1.0);
    if (granizo) { granizo.mesh.visible = b.tipo === 'granizo'; if (granizo.mesh.visible) E.atualizarParticulas(granizo, t, .8, centro, chao, v); }
    gelo.visible = b.tipo === 'granizo'; if (gelo.visible) pedrasNoCarro(t);
    if (folhas) { folhas.mesh.visible = b.tipo === 'vento' || naDupla; E.atualizarParticulas(folhas, t, b.tipo === 'vento' ? 1 : .2, centro, chao, b.tipo === 'vento' ? 1.25 : .5); }
    // árvores vivas: dobram da base para a copa, com atraso entre elas
    (C.vivas || []).forEach((a, i) => { const g = (b.tipo === 'vento' ? gust(t - i * .17) * .62 : v * .35) + Math.sin(t * 11 + i) * .018 * (1 + v * 2); a.matrix.makeShear(0, 0, g, 0, 0, 0); a.matrix.setPosition(...a.userData.base); a.matrixWorldNeedsUpdate = true; });
    gc.visible = b.tipo === 'vento';
    if (gc.visible) { const u = clamp((t - b.t0 - .5) / Math.max(1.3, (b.t1 - b.t0) * .6)); gc.position.set(-4.5 + 13 * u, 1.6 + 2.4 * u + Math.sin(u * 9) * .5, 7.2 - 2 * u); gc.rotation.set(u * 7, u * 4, -1.1 - u * 9); }

    C.matChao.roughness = chuvoso ? .32 : .9; C.matChao.envMapIntensity = chuvoso ? 1.0 : .35;
    C.rua.visible = chuvoso; C.rua.position.y = nivel; if (chuvoso) ondular(C.rua, t, alaga ? .06 : .025, 1.7);
    C.rua.material.color.set(alaga ? '#3f6a78' : '#35566a'); C.rua.material.opacity = alaga ? .92 : .62;
    C.rio.position.y = E.estado.rio; ondular(C.rio, t, .08, 1.5);
    for (const o of [C.laminaFace, C.umido, C.filme, C.pluv, C.dren.lixo, C.dren.queda, C.dren.fundoPoco]) o.visible = false;
    C.matJanela.emissiveIntensity = chuvoso ? 1.25 : 0;
    const [k0, k1, k2, k3, k4, k5] = C.carros;
    k0.position.set(-30 + (t * 3.2) % 64, 0, -2.4); k0.rotation.y = Math.PI / 2; k1.position.set(30 - (t * 2.6 + 26) % 64, 0, -5.1); k1.rotation.y = -Math.PI / 2;
    // carro que vem devagar, de farol aceso, na cena da chuva; fora dela fica ao fundo
    if (b.tipo === 'chuva') k2.position.set(1.7, alaga ? Math.max(0, nivel - .3) * .5 : 0, lerp(-13, alaga ? -4 : 1.5, easeOut(k))); else k2.position.set(2.1, 0, -14);
    k2.rotation.set(0, 0, 0); farois.forEach(s => { s.visible = chuvoso; });
    const bate = b.tipo === 'granizo' ? Math.sin(t * 41) * .012 : 0; k3.position.set(CX, 0, CZ); k3.rotation.set(0, 0, bate); k3.visible = !['chuva', 'vento', 'calor', 'umidade'].includes(b.tipo);
    vtr.visible = b.tipo !== 'chuva' && b.tipo !== 'granizo' && b.tipo !== 'vento' && b.tipo !== 'calor' && b.tipo !== 'umidade'; vtr.userData.piscar(t);
    k4.position.set(-17, 0, -2.4); k4.rotation.y = Math.PI / 2; k5.position.set(14, 0, -5.1); k5.rotation.y = -Math.PI / 2;

    // dupla: só quando está em quadro (os outros planos ficam limpos e mais leves)
    const fr = Math.floor(t * tempos.fps), fala = b.f;
    for (const q of [A, B]) {
      E.elenco[q].raiz.visible = naDupla; if (!naDupla) continue;
      const ws = {};
      for (const [lado, g, a, z] of gestos[q]) { const w = janela(t, a, z, .32); if (w > (ws[lado]?.peso || 0)) ws[lado] = { tipo: g, peso: w }; }
      const falando = fala.quem === q && t >= fala.t0 - .1 && t <= fala.t1 + .1, outro = POS[q === A ? B : A], [x, z] = POS[q];
      const olhar = M.camera.position.clone(); if (!falando && b.tipo !== 'cta') olhar.lerp(new THREE.Vector3(outro[0], 1.55, outro[1]), .75);
      const boca = tempos.bocas?.[q] ? (tempos.bocas[q][fr] || 0) : (falando ? tempos.boca[fr] || 0 : 0);
      E.posarP(q, t, { pos: [x, z], rumo: Math.atan2(M.camera.position.x - x, M.camera.position.z - z) * .5 + (falando || b.tipo === 'cta' ? 0 : (outro[0] - x) * .25), andar: 0, fase: 0, olhar, gestos: ws, boca,
        chiado: falando ? (tempos.chiado[fr] || 0) : 0, humor: { ergue: .45, angulo: b.tipo === 'cta' ? 0 : -.35, sorriso: b.tipo === 'cta' ? .6 : 0 }, inclinar: .35 * (ws.E?.peso || 0), aceno: boca * .3, y: .15 });
    }
    return plano;
  }

  // =================================================== camada 2D
  const leg = OV.montarLegendas(tempos);
  const ent = (t, t0, d = .28) => clamp((t - t0) / d);

  /** número gigante em que cada parte entra quando é falada */
  function numero(ctx, b, t, { rotulo, efeito }) {
    const m = b.s.med[0]; sombraTopo(ctx, .72, 1050);
    etiqueta(ctx, rotulo + (m?.pre ? ` ${m.pre}` : ''), 330, cor, corTxt, ent(t, b.t0 + .05));
    if (!m) return;
    const qa = quando(b.s.pal, m.a), qb = m.b && quando(b.s.pal, m.b, qa ? qa.i + 1 : 0), ta = qa ? qa.t0 - .05 : b.t0 + .2, tb = qb ? qb.t0 - .05 : ta;
    const s = m.b ? `${m.a} a ${m.b}` : m.a, px = caber(ctx, s, 940, 330, 120), y = 560;
    ctx.save(); ctx.textBaseline = 'middle'; ctx.textAlign = 'left'; fonte(ctx, px);
    const tot = ctx.measureText(s).width, partes = m.b ? [[m.a, 0, ta], [' a ', 0, tb], [m.b, 0, tb]] : [[m.a, 0, ta]];
    const ka = ent(t, ta, .2); if (ka > 0) {
      ctx.translate(W / 2, y);
      if (efeito === 'vento') ctx.transform(1, 0, -(.1 + .2 * gust(t)), 1, 14 * gust(t) - 6, 0);
      if (efeito === 'calor') ctx.transform(1, Math.sin(t * 5) * .012, Math.sin(t * 4) * .02, 1, 0, 0);
      let x = -tot / 2; if (m.b && t < tb) x = lerp(-ctx.measureText(m.a).width / 2, -tot / 2, smooth(ent(t, tb - .16, .16)));
      for (const [p, , t0] of partes) { const w = ctx.measureText(p).width, k = ent(t, t0, .2); if (k > 0) { const e = backOut(k); ctx.save(); ctx.translate(x + w / 2, 0); ctx.scale(e, e); pintar(ctx, p, w, px, t, b, efeito); ctx.restore(); } x += w; }
    }
    ctx.restore();
    ctx.save(); ctx.globalAlpha = ent(t, tb + .12); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; fonte(ctx, 92); tinta(ctx, m.un, W / 2, y + px * .44 + 66, BRANCO, 20); ctx.restore();
    const m2 = b.s.med[1];
    if (m2) { const ult = m2.b || m2.a, q = quando(b.s.pal, ult, (qb || qa)?.i + 1 || 0) || { t0: tb + .9 }; etiqueta(ctx, `OU ${m2.pre ? m2.pre + ' ' : ''}${m2.b ? `${m2.a} a ${m2.b}` : m2.a} ${m2.un}`.toUpperCase(), y + px * .44 + 190, BRANCO, INK, ent(t, q.t0 - .25), 66); }
  }
  /** a tinta do número vira o próprio fenômeno */
  function pintar(ctx, s, w, px, t, b, efeito) {
    ctx.textAlign = 'center'; ctx.lineJoin = 'round'; ctx.lineWidth = px * .11; ctx.strokeStyle = INK; ctx.strokeText(s, 0, 0);
    ctx.fillStyle = efeito === 'chuva' ? '#f4fbff' : efeito === 'calor' ? '#FFB43A' : BRANCO; ctx.fillText(s, 0, 0);
    if (efeito !== 'chuva') return;
    // água subindo dentro dos algarismos
    const c = pintar.c || (pintar.c = document.createElement('canvas')), m = 40; c.width = Math.ceil(w + m * 2); c.height = Math.ceil(px * 1.3); const x = c.getContext('2d');
    const nv = lerp(.94, .3, easeIO(clamp((t - b.t0) / (b.t1 - b.t0) * 1.1))) * c.height;
    x.beginPath(); x.moveTo(0, c.height); for (let i = 0; i <= c.width; i += 8) x.lineTo(i, nv + Math.sin(i * .03 + t * 5) * 9 + Math.sin(i * .071 - t * 3.2) * 5); x.lineTo(c.width, c.height); x.closePath();
    const g = x.createLinearGradient(0, nv, 0, c.height); g.addColorStop(0, '#5cc6ff'); g.addColorStop(1, '#1a72c9'); x.fillStyle = g; x.fill();
    x.globalCompositeOperation = 'destination-in'; x.font = ctx.font; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(s, c.width / 2, c.height / 2);
    ctx.drawImage(c, -c.width / 2, -c.height / 2);
  }

  const CENA = {
    abertura(ctx, t, b) {
      sombraTopo(ctx, .62, 1100);
      const k = ent(t, CAPA + .05, .3), tit = String(R.titulo || '').toUpperCase();
      etiqueta(ctx, selo, 340, cor, corTxt, k, 92);
      const ws = tit.split(/\s+/), ls = []; let px = 200;
      // até 3 linhas, a mais larga manda no corpo
      const dist = n => { const tot = tit.length / n, o = ['']; for (const w of ws) { const a = o[o.length - 1]; if (a && (a + ' ' + w).length > tot + 3 && o.length < n) o.push(w); else o[o.length - 1] = (a + ' ' + w).trim(); } return o; };
      let melhor = null; for (let n = 1; n <= Math.min(3, ws.length); n++) { const o = dist(n), f = Math.min(...o.map(l => caber(ctx, l, 960, 210, 50)), 560 / n); if (!melhor || f > melhor.f) melhor = { o, f }; }
      ls.push(...melhor.o); px = melhor.f; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ls.forEach((l, i) => { const e = ent(t, CAPA + .2 + i * .09, .24); if (e <= 0) return; ctx.save(); ctx.translate(W / 2, Math.max(520, 438 + px * .5) + i * px * 1.02); ctx.scale(1, backOut(e)); ctx.globalAlpha = clamp(e * 2); fonte(ctx, px); tinta(ctx, l, 0, 0, i === ls.length - 1 ? AMARELO : BRANCO, px * .14); ctx.restore(); });
    },
    cidades(ctx, t, b) {
      sombraTopo(ctx, .78, 1200); let y = 480;
      if (b.total) {
        const n = Math.round(+b.total * easeOut(ent(t, b.t0 + .02, .5))); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        const px = 300; fonte(ctx, px); ctx.save(); ctx.translate(W / 2, y - 20); const e = lerp(.8, 1, backOut(ent(t, b.t0, .3))); ctx.scale(e, e); tinta(ctx, String(n), 0, 0, AMARELO, px * .12); ctx.restore();
        fonte(ctx, 74); tinta(ctx, 'CIDADES EM ALERTA', W / 2, y + 168, BRANCO, 18); y += 300;
      } else y = 420;
      citadas.forEach((c, i) => {        // cada cidade entra apagada e acende ao ser falada
        const a = ent(t, c.q.t0 - .12, .2); if (a <= 0) return; const on = t < c.q.t1 + .12, yy = y + i * 116, px = caber(ctx, c.n, 800, 72, 40), w = ctx.measureText(c.n).width + 150;
        ctx.save(); ctx.translate(W / 2 + (1 - easeOut(a)) * 220, yy); ctx.globalAlpha = a; ctx.beginPath(); ctx.roundRect(-w / 2, -50, w, 100, 26); ctx.fillStyle = on ? cor : 'rgba(14,34,51,.92)'; ctx.fill();
        ctx.fillStyle = on ? corTxt : cor; ctx.beginPath(); ctx.arc(-w / 2 + 52, -6, 17, 0, 7); ctx.moveTo(-w / 2 + 37, 2); ctx.lineTo(-w / 2 + 52, 30); ctx.lineTo(-w / 2 + 67, 2); ctx.fill(); ctx.fillStyle = on ? cor : INK; ctx.beginPath(); ctx.arc(-w / 2 + 52, -7, 7, 0, 7); ctx.fill();
        ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; fonte(ctx, px); ctx.fillStyle = on ? corTxt : BRANCO; ctx.fillText(c.n, -w / 2 + 92, 5); ctx.restore();
      });
    },
    vento(ctx, t, b) {
      numero(ctx, b, t, { rotulo: b.s.med.length ? 'RAJADAS DE VENTO' : 'VENTO FORTE', efeito: 'vento' });
      ctx.save(); ctx.lineCap = 'round'; ctx.strokeStyle = '#ffffff';      // riscos de vento, só nas bordas do texto
      for (let i = 0; i < 9; i++) { const u = ((t * (1.1 + (i % 3) * .25) + i * .37) % 1.6) - .3, y = 250 + i * 118 + (i % 2) * 30, x = u * W * 1.1; ctx.globalAlpha = .28 * Math.sin(clamp(u + .3, 0, 1) * Math.PI); ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(x, y); ctx.bezierCurveTo(x + 90, y - 16, x + 180, y + 16, x + 270, y - 4); ctx.stroke(); }
      ctx.restore();
    },
    granizo(ctx, t, b) {
      sombraTopo(ctx, .72, 1000); etiqueta(ctx, 'RISCO DE', 360, cor, corTxt, ent(t, b.t0 + .04));
      const q = b.s.pal.find(p => /^granizo/i.test(p.w)), t0 = q ? q.t0 - .05 : b.t0 + .2, px = caber(ctx, 'GRANIZO', 960, 250), y = 560, k = ent(t, t0, .18); if (k <= 0) return;
      ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; fonte(ctx, px); const w = ctx.measureText('GRANIZO').width; ctx.translate(W / 2 + Math.sin(t * 47) * 3, y + Math.cos(t * 53) * 3); ctx.scale(backOut(k), backOut(k)); tinta(ctx, 'GRANIZO', 0, 0, '#EAF6FF', px * .12); ctx.restore();
      for (let i = 0; i < 26; i++) {       // pedras batendo no alto das letras
        const [a, c, d, e] = pedras[i], per = .62 + c * .3, ph = ((t + d * per) % per) / per, x0 = W / 2 - w / 2 + a * w, topo = y - px * .37; let x = x0, yy;
        if (ph < .5) yy = topo - (1 - ph / .5) * 420; else { const u = (ph - .5) / .5; x += (e - .5) * 260 * u; yy = topo - 4 * 90 * u * (1 - u) + 240 * u * u; }
        const r = 9 + 11 * e; ctx.save(); ctx.globalAlpha = k * (ph > .85 ? (1 - ph) / .15 : 1); ctx.beginPath(); ctx.arc(x, yy, r, 0, 7); ctx.fillStyle = '#F7FCFF'; ctx.fill(); ctx.lineWidth = 4; ctx.strokeStyle = INK; ctx.stroke(); ctx.restore();
      }
    },
    chuva(ctx, t, b) {
      numero(ctx, b, t, { rotulo: !b.s.med.length ? 'CHUVA FORTE' : b.s.med[0].pre ? 'CHUVA' : 'CHUVA DE', efeito: 'chuva' });
      if (R.alaga) etiqueta(ctx, 'RISCO DE ALAGAMENTO · CENA ILUSTRATIVA', 1190, 'rgba(14,34,51,.88)', BRANCO, ent(t, b.t0 + .5), 40);
    },
    calor(ctx, t, b) {
      const m = DESVIO.exec(b.s.texto); sombraTopo(ctx, .5, 1050);
      etiqueta(ctx, 'TEMPERATURA', 330, cor, corTxt, ent(t, b.t0 + .05)); if (!m) return;
      const q = quando(b.s.pal, m[1]), k = ent(t, q ? q.t0 - .05 : b.t0 + .2, .2); if (k <= 0) return; const s = `${m[2] === 'acima' ? '+' : '-'}${m[1]}°C`;
      ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; const px = caber(ctx, s, 900, 360); ctx.translate(W / 2, 590); ctx.transform(1, Math.sin(t * 4) * .015, Math.sin(t * 3.1) * .03, 1, 0, 0); ctx.scale(backOut(k), backOut(k)); tinta(ctx, s, 0, 0, '#FFB43A', px * .12); ctx.restore();
      ctx.save(); ctx.globalAlpha = ent(t, (q ? q.t1 : b.t0) + .1); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; fonte(ctx, 88); tinta(ctx, `${m[2].toUpperCase()} DA MÉDIA`, W / 2, 830, BRANCO, 20); ctx.restore();
    },
    umidade(ctx, t, b) { numero(ctx, b, t, { rotulo: 'AR MUITO SECO', efeito: 'calor' }); },
    validade(ctx, t, b) {
      sombraTopo(ctx, .74, 1000); etiqueta(ctx, 'ATÉ QUANDO VALE', 320, cor, corTxt, ent(t, b.t0 + .05));
      const txt = String(b.f.dados.quando || ''), m = /^(?:de|das?)\s+(.+?)\s+(\d{1,2}h(?:\d{2})?)\s+até\s+(.+?)\s+(\d{1,2}h(?:\d{2})?)$/i.exec(txt);
      if (!m) { ctx.save(); ctx.globalAlpha = ent(t, b.t0 + .15); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; caber(ctx, txt, 960, 92, 40); tinta(ctx, txt, W / 2, 520, BRANCO, 18); ctx.restore(); return; }
      const ate = b.s.pal.find(p => norm(p.w) === 'ate'), t2 = ate ? ate.t0 : b.t0 + .8, x0 = 285, x1 = 795, y = 765, k = easeIO(clamp((t - b.t0 - .3) / Math.max(.5, t2 + .35 - b.t0 - .3)));
      ctx.save(); ctx.lineCap = 'round'; ctx.lineWidth = 34; ctx.strokeStyle = INK; ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke(); ctx.lineWidth = 18; ctx.strokeStyle = 'rgba(255,255,255,.28)'; ctx.stroke();
      ctx.strokeStyle = cor; ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(lerp(x0, x1, k), y); ctx.stroke();
      [[x0, m[1], m[2], b.t0 + .2], [x1, m[3], m[4], t2 - .05]].forEach(([x, dia, hora, ti], i) => {
        const e = ent(t, ti, .22); ctx.beginPath(); ctx.arc(x, y, 30, 0, 7); ctx.fillStyle = e > 0 ? (i ? AMARELO : BRANCO) : '#51657a'; ctx.fill(); ctx.lineWidth = 10; ctx.strokeStyle = INK; ctx.stroke(); if (e <= 0) return;
        ctx.save(); ctx.translate(x, y - 180); ctx.scale(backOut(e), backOut(e)); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; caber(ctx, hora, 400, 168); tinta(ctx, hora, 0, 0, i ? AMARELO : BRANCO, 24); fonte(ctx, 62, 'Barlow', 800); tinta(ctx, dia.toUpperCase(), 0, -130, BRANCO, 14); ctx.restore();
      });
      ctx.restore();
    },
    fazer(ctx, t, b) {
      sombraTopo(ctx, .7, 1000); etiqueta(ctx, 'O QUE FAZER', 300, '#0B8F8A', BRANCO, ent(t, b.t0 + .05));
      const aceso = b.itens.filter(i => t >= i.t0 - .1).length - 1;
      b.itens.forEach((it, i) => {
        const e = ent(t, it.t0 - .1, .25); if (e <= 0) return; const on = i === aceso && !(b.te && t >= b.te), y = 450 + i * 182;
        ctx.save(); ctx.translate(W / 2 - (1 - easeOut(e)) * 260, y); ctx.globalAlpha = e; ctx.beginPath(); ctx.roundRect(-480, -80, 960, 160, 36); ctx.fillStyle = on ? BRANCO : 'rgba(240,246,250,.82)'; ctx.fill(); if (on) { ctx.lineWidth = 10; ctx.strokeStyle = cor; ctx.stroke(); }
        ctx.save(); ctx.translate(-385, 0); ctx.scale(.72, .72); OV.pictograma(ctx, 0, 0, OV.tipoOrientacao(it.s)); ctx.restore();
        const s = it.s[0].toUpperCase() + it.s.slice(1); ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillStyle = INK;
        let px = caber(ctx, s, 720, 74, 50); if (ctx.measureText(s).width <= 720) ctx.fillText(s, -285, 4);
        else { const p = s.split(' '); let c = 1, bst = 1e9; for (let j = 1; j < p.length; j++) { const v = Math.abs(p.slice(0, j).join(' ').length - p.slice(j).join(' ').length); if (v < bst) { bst = v; c = j; } } const ls = [p.slice(0, c).join(' '), p.slice(c).join(' ')]; px = Math.min(...ls.map(l => caber(ctx, l, 720, 62, 30))); fonte(ctx, px); ls.forEach((l, j) => ctx.fillText(l, -285, 4 + (j ? 1 : -1) * px * .56)); }
        ctx.restore();
      });
      if (b.te) contatos(ctx, t, b.te, 450 + b.itens.length * 182);
    },
    frase() {}, numero(ctx, t, b) { OV.destaque(ctx, [b.f.dados.numero || '', [b.f.dados.sub, b.f.dados.local].filter(Boolean).join(' · ')], b.f.t0 + .1, b.f.t1, t, { y: 430, cor: corNum }); },
    placa(ctx, t, b) { const d = Object.assign({ titulo: b.f.dados.titulo || b.f.dados.risco || b.f.dados.nome, _cena: b.f.cena }, b.f.dados); OV.placaAviso(ctx, d, R.grau, b.t0 + .05, b.t1 - .05, t); },
    cta(ctx, t, b) {
      // caixa de comentário: a ação pedida aparece acontecendo
      sombraTopo(ctx, .62, 950); const e = ent(t, b.t0 + .1, .3); if (e <= 0) return;
      const nomes = (citadas.length ? citadas.map(c => c.n) : (R.cidades || [])).slice(0, 3); if (!nomes.length) nomes.push('Sua cidade');
      const C0 = b.t0 + .75, D = 1.7, i = clamp(Math.floor((t - C0) / D), 0, nomes.length - 1), u = t - C0 - i * D, s = nomes[i].slice(0, Math.max(0, Math.floor(u * 15)));
      ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.globalAlpha = e; fonte(ctx, 96); tinta(ctx, 'DIGITE SUA CIDADE', W / 2, 350, BRANCO, 22); ctx.restore();
      ctx.save(); ctx.translate(W / 2, 540); ctx.scale(backOut(e), backOut(e)); ctx.beginPath(); ctx.roundRect(-470, -84, 940, 168, 84); ctx.fillStyle = BRANCO; ctx.fill(); ctx.lineWidth = 10; ctx.strokeStyle = cor; ctx.stroke();
      ctx.beginPath(); ctx.arc(-385, 0, 52, 0, 7); ctx.fillStyle = '#d5dee6'; ctx.fill(); ctx.fillStyle = '#8497a8'; ctx.beginPath(); ctx.arc(-385, -14, 20, 0, 7); ctx.fill(); ctx.beginPath(); ctx.ellipse(-385, 32, 33, 20, 0, Math.PI, 0); ctx.fill();
      ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; if (s) { caber(ctx, nomes[i], 560, 72, 40); ctx.fillStyle = INK; ctx.fillText(s, -305, 5); } else { fonte(ctx, 54, 'Poppins', 700); ctx.fillStyle = '#7f90a0'; ctx.fillText('Comente aqui...', -305, 5); }
      const cx = -305 + (s ? ctx.measureText(s).width + 8 : 0); if (Math.sin(t * 9) > -.2) { ctx.fillStyle = cor; ctx.fillRect(cx, -40, 7, 80); }
      const pr = s.length === nomes[i].length; ctx.beginPath(); ctx.arc(392, 0, 54 * (pr ? 1.06 : 1), 0, 7); ctx.fillStyle = pr ? '#0B8F8A' : '#c4d0d9'; ctx.fill(); ctx.strokeStyle = BRANCO; ctx.lineWidth = 11; ctx.lineCap = ctx.lineJoin = 'round'; ctx.beginPath(); ctx.moveTo(392, 24); ctx.lineTo(392, -22); ctx.moveTo(372, -4); ctx.lineTo(392, -24); ctx.lineTo(412, -4); ctx.stroke(); ctx.restore();
      if (!blocos.some(x => x.te)) contatos(ctx, t, b.t0 + .5, 770); else etiqueta(ctx, '@' + E.handle, 720, 'rgba(14,34,51,.9)', BRANCO, ent(t, b.t0 + .4), 56);
    },
  };
  function contatos(ctx, t, t0, y) {
    [['199', 'DEFESA CIVIL', -245], ['193', 'BOMBEIROS', 245]].forEach(([n, r, dx], i) => {
      const e = ent(t, t0 + i * .15, .28); if (e <= 0) return; ctx.save(); ctx.translate(W / 2 + dx, y); ctx.scale(backOut(e), backOut(e)); ctx.beginPath(); ctx.roundRect(-228, -72, 456, 144, 34); ctx.fillStyle = i ? '#C22A24' : '#E8740C'; ctx.fill(); ctx.lineWidth = 8; ctx.strokeStyle = BRANCO; ctx.stroke();
      ctx.textBaseline = 'middle'; ctx.textAlign = 'left'; ctx.fillStyle = BRANCO; fonte(ctx, 100); ctx.fillText(n, -204, 6); fonte(ctx, 42, 'Barlow', 800); const p = r.split(' '); p.forEach((l, j) => ctx.fillText(l, 14, p.length > 1 ? -20 + j * 44 : 4)); ctx.restore();
    });
  }

  function desenhar(ctx, t) {
    const b = bloco(t); OV.vinheta(ctx, .5); if (quente) OV.calor(ctx, .7, t);
    if (R.simulacao) OV.marcaSimulacao(ctx);
    ctx.save(); CENA[b.tipo](ctx, t, b); ctx.restore();
    // moldura: pulsa só na abertura; depois vira um fio da cor do grau
    const a = 1 - clamp((t - 3.2) / .5); ctx.save(); ctx.lineWidth = 12 + 16 * a * (.6 + .4 * Math.sin(t * 7)); ctx.strokeStyle = cor; ctx.strokeRect(ctx.lineWidth / 2, ctx.lineWidth / 2, W - ctx.lineWidth, H - ctx.lineWidth); ctx.restore();
    OV.desenharLegenda(ctx, leg, t); OV.marca(ctx, E.handle, t, fim);
    OV.kicker(ctx, b.tipo === 'abertura' || !orgao ? (orgao ? `FONTE: ${orgao}` : selo) : `${selo} · ${orgao}`);
    // corte seco com um clarão curto (um por corte, sem piscar)
    for (const c of cortes) { const d = t - c; if (d >= 0 && d < .16) { ctx.save(); ctx.globalAlpha = .55 * (1 - d / .16); ctx.fillStyle = quente ? '#fff0cc' : '#dfeaff'; ctx.fillRect(0, 0, W, H); ctx.restore(); } }
    OV.clarao(ctx, t, CAPA);
  }
  return { atualizar, desenhar, sons, trilhos, planos, fim, blocos: blocos.map(b => [b.tipo, +b.t0.toFixed(2), +b.t1.toFixed(2)]) };
}
