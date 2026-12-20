// mapas.js — estúdio 3D com o GLOBO (Pacífico, El Niño, ventos alísios) e o
// MAPA DO BRASIL em relevo (estados extrudados, destaque do estado do canal).
// Dados livres: world-atlas (Natural Earth, domínio público) e
// @svg-maps/brazil (CC BY 4.0 — creditar "svg-maps").
import * as THREE from 'three';
import { SVGLoader } from 'three/addons/loaders/SVGLoader.js';
import { feature } from 'topojson-client';
import Brasil from '@svg-maps/brazil';
import { clamp, lerp, rng, smooth } from './nucleo.js';
import { criarSetas, atualizarSetas } from './clima.js';

const R = 10;
export const GRUPOS = {
  sul: ['pr', 'sc', 'rs'],
  norte_nordeste: ['ac', 'am', 'ap', 'pa', 'ro', 'rr', 'to', 'al', 'ba', 'ce', 'ma', 'pb', 'pe', 'pi', 'rn', 'se'],
  centro_sudeste: ['sp', 'rj', 'mg', 'es', 'go', 'mt', 'ms', 'df'],
};
const COR_GRUPO = { sul: '#3a86c8', norte_nordeste: '#e8913c', centro_sudeste: '#f2c94c' };
export const grupoDe = uf => Object.keys(GRUPOS).find(g => GRUPOS[g].includes(uf));

/** lat/lon (graus) -> ponto na esfera */
export function ll(lat, lon, r = R) {
  const f = (90 - lat) * Math.PI / 180, l = (lon + 180) * Math.PI / 180;
  return new THREE.Vector3(-r * Math.sin(f) * Math.cos(l), r * Math.cos(f), r * Math.sin(f) * Math.sin(l));
}

export function criarEstudio() {
  const scene = new THREE.Scene();
  const fundo = new THREE.Mesh(new THREE.SphereGeometry(300, 32, 16), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false,
    vertexShader: 'varying vec3 p; void main(){ p = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `varying vec3 p; void main(){ float h = p.y*.5+.5; vec3 c = mix(vec3(.02,.06,.13), vec3(.07,.2,.33), h);
      float s = fract(sin(dot(floor(p.xz*260.), vec2(12.9898,78.233)))*43758.5453); c += step(.9975, s)*.6; gl_FragColor = vec4(c,1.); }`,
  }));
  scene.add(fundo);
  scene.add(new THREE.HemisphereLight('#dbeeff', '#1b2a3a', 1.1));
  const sol = new THREE.DirectionalLight('#fff4e0', 2.4); sol.position.set(-30, 25, 40); scene.add(sol);
  const camera = new THREE.PerspectiveCamera(40, 1080 / 1920, .1, 800);
  return { scene, camera };
}

// ------------------------------------------------------------------ globo
export function criarGlobo(scene, mundoTopo) {
  const g = new THREE.Group(); scene.add(g);
  // textura equiretangular desenhada a partir do world-atlas
  const tw = 2048, th = 1024, cv = document.createElement('canvas'); cv.width = tw; cv.height = th;
  const c = cv.getContext('2d');
  const grad = c.createLinearGradient(0, 0, 0, th);
  grad.addColorStop(0, '#1d4f78'); grad.addColorStop(.5, '#2475a8'); grad.addColorStop(1, '#1d4f78');
  c.fillStyle = grad; c.fillRect(0, 0, tw, th);
  const paises = feature(mundoTopo, mundoTopo.objects.countries).features;
  const X = lon => (lon + 180) / 360 * tw, Y = lat => (90 - lat) / 180 * th;
  const anel = (ring, dx) => {
    let prev = null;
    ring.forEach(([lon, lat], i) => {
      let x = X(lon);
      if (prev !== null && Math.abs(x - prev) > tw / 2) x += x < prev ? tw : -tw;   // cruza o antimeridiano
      if (i === 0) c.moveTo(x + dx, Y(lat)); else c.lineTo(x + dx, Y(lat));
      prev = x;
    });
    c.closePath();
  };
  for (const f of paises) {
    const br = f.properties?.name === 'Brazil';
    const polys = f.geometry?.type === 'Polygon' ? [f.geometry.coordinates] : (f.geometry?.coordinates || []);
    for (const dx of [0, -tw, tw]) {
      c.beginPath();
      for (const p of polys) for (const ring of p) anel(ring, dx);
      c.fillStyle = br ? '#8bc34a' : (f.properties?.name === 'Antarctica' ? '#e8eef2' : '#6fa35c');
      c.fill('evenodd');
      c.lineWidth = br ? 3 : 1.2; c.strokeStyle = br ? '#FFD166' : 'rgba(30,50,30,.5)'; c.stroke();
    }
  }
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const terra = new THREE.Mesh(new THREE.SphereGeometry(R, 96, 64), new THREE.MeshStandardMaterial({ map: tex, roughness: .75, metalness: 0 }));
  g.add(terra);
  // camada de anomalia da temperatura do mar (redesenhada só quando muda)
  const ca = document.createElement('canvas'); ca.width = 1024; ca.height = 512;
  const cx = ca.getContext('2d');
  const texA = new THREE.CanvasTexture(ca); texA.colorSpace = THREE.SRGBColorSpace;
  const anom = new THREE.Mesh(new THREE.SphereGeometry(R + .03, 96, 64), new THREE.MeshBasicMaterial({ map: texA, transparent: true, depthWrite: false }));
  g.add(anom);
  // linha do Equador
  const eq = new THREE.Mesh(new THREE.TorusGeometry(R + .05, .025, 6, 180), new THREE.MeshBasicMaterial({ color: '#FFD166', transparent: true, opacity: .8 }));
  eq.rotation.x = Math.PI / 2; g.add(eq);
  // brilho da atmosfera
  const atm = new THREE.Mesh(new THREE.SphereGeometry(R * 1.06, 64, 32), new THREE.ShaderMaterial({
    side: THREE.BackSide, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: 'varying vec3 n; void main(){ n = normalize(normalMatrix*normal); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'varying vec3 n; void main(){ float i = pow(.72 - dot(n, vec3(0,0,1.)), 3.); gl_FragColor = vec4(.35,.7,1.,1.)*i; }',
  }));
  g.add(atm);
  // ventos alísios (de leste para oeste, sobre o Pacífico equatorial)
  const trilha = (lat) => { const pts = []; for (let lon = -85; lon >= -200; lon -= 8) pts.push(ll(lat, lon, R + .35).toArray()); return pts; };
  const ventos = [criarSetas(scene, trilha(7), { n: 9, cor: '#ffffff', tam: .9 }), criarSetas(scene, trilha(-7), { n: 9, cor: '#ffffff', tam: .9 })];
  for (const v of ventos) { scene.remove(v.mesh); g.add(v.mesh); }
  // nuvens de convecção (seguem a água quente)
  const nuvens = new THREE.Group(); g.add(nuvens);
  const r = rng(5), mn = new THREE.MeshStandardMaterial({ color: '#ffffff', flatShading: true, roughness: 1, transparent: true, opacity: .95 });
  for (let i = 0; i < 16; i++) { const m = new THREE.Mesh(new THREE.IcosahedronGeometry(.35 + r() * .35, 0), mn); m.userData = { dl: (r() - .5) * 24, dlat: (r() - .5) * 12, h: .5 + r() * .5 }; nuvens.add(m); }

  let ultimo = -1;
  function desenharAnomalia(f) {
    const k = Math.round(f * 60) / 60;
    if (k === ultimo) return; ultimo = k;
    cx.clearRect(0, 0, 1024, 512);
    const blob = (lon, lat, rx, ry, cor, a) => {
      const x = (lon + 180) / 360 * 1024, y = (90 - lat) / 180 * 512;
      for (const dx of [0, -1024, 1024]) {
        cx.save(); cx.translate(x + dx, y); cx.scale(rx, ry);
        const gr = cx.createRadialGradient(0, 0, 0, 0, 0, 1);
        gr.addColorStop(0, cor.replace('A', a)); gr.addColorStop(1, cor.replace('A', 0));
        cx.fillStyle = gr; cx.beginPath(); cx.arc(0, 0, 1, 0, Math.PI * 2); cx.fill(); cx.restore();
      }
    };
    // piscina de água quente: a oeste (normal) -> espalhada até o Peru (El Niño)
    blob(lerp(150, 155, k), 0, lerp(70, 60, k), 26, 'rgba(255,140,40,A)', lerp(.55, .45, k));
    blob(lerp(175, -130, k), 0, lerp(30, 120, k), lerp(18, 26, k), 'rgba(235,50,40,A)', .85 * k);
    blob(-95, -3, 40 * k + 1, 20, 'rgba(255,90,40,A)', .7 * k);
    // água fria junto à costa do Peru no ano normal
    blob(-88, -5, 34, 22, 'rgba(70,150,255,A)', .55 * (1 - k));
    texA.needsUpdate = true;
  }

  function atualizar(t, f, cam) {
    desenharAnomalia(clamp(f));
    for (const v of ventos) atualizarSetas(v, t, lerp(1, .25, f), cam.position, lerp(.45, .12, f));
    const lonC = lerp(150, -150, smooth(f));
    nuvens.children.forEach((m, i) => {
      const u = m.userData;
      m.position.copy(ll(u.dlat * .6, lonC + u.dl + Math.sin(t * .4 + i) * 1.5, R + .45 + u.h * .3));
      m.scale.setScalar(.8 + .3 * Math.sin(t * 1.3 + i));
    });
  }
  return { grupo: g, atualizar };
}

// ------------------------------------------------------- mapa do Brasil 3D
export function criarMapaBrasil(scene, ufDestaque) {
  const g = new THREE.Group(); scene.add(g);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${Brasil.viewBox}">` +
    Brasil.locations.map(l => `<path id="${l.id}" d="${l.path}"/>`).join('') + '</svg>';
  const dados = new SVGLoader().parse(svg);
  const escala = 22 / 639, estados = {};
  for (const p of dados.paths) {
    const id = p.userData?.node?.id;
    const grupo = grupoDe(id);
    const alvo = id === ufDestaque;
    const shapes = SVGLoader.createShapes(p);
    const geo = new THREE.ExtrudeGeometry(shapes, { depth: alvo ? 26 : 8, bevelEnabled: true, bevelSize: .8, bevelThickness: .8, bevelSegments: 1, curveSegments: 4 });
    const mat = new THREE.MeshStandardMaterial({ color: COR_GRUPO[grupo] || '#cccccc', roughness: .7, flatShading: true });
    const m = new THREE.Mesh(geo, mat);
    m.scale.set(escala, -escala, escala);           // SVG tem y para baixo
    m.rotation.x = -Math.PI / 2;                      // deitado no chão
    const borda = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30), new THREE.LineBasicMaterial({ color: '#122E43', transparent: true, opacity: .55 }));
    m.add(borda);
    g.add(m);
    geo.computeBoundingBox();
    const bb = geo.boundingBox, cxs = (bb.min.x + bb.max.x) / 2, cys = (bb.min.y + bb.max.y) / 2;
    estados[id] = { mesh: m, mat, grupo, centro: new THREE.Vector3(cxs * escala, 0, cys * escala) };
  }
  // centraliza o mapa na origem
  const cBrasil = new THREE.Vector3(613 / 2 * escala, 0, 639 / 2 * escala);
  g.position.set(-cBrasil.x, 0, -cBrasil.z);
  const centroDe = id => estados[id] ? estados[id].centro.clone().add(g.position).setY(estados[id] && id === ufDestaque ? 1.0 : .35) : new THREE.Vector3();
  const centroGrupo = gr => { const v = new THREE.Vector3(); let n = 0; for (const [id, e] of Object.entries(estados)) if (e.grupo === gr) { v.add(centroDe(id)); n++; } return v.divideScalar(Math.max(1, n)); };
  function atualizar(t, { cores = 1, destaque = 0 } = {}) {
    for (const [id, e] of Object.entries(estados)) {
      const base = new THREE.Color('#c9cfd6').lerp(new THREE.Color(COR_GRUPO[e.grupo]), cores);
      if (id === ufDestaque) { base.lerp(new THREE.Color('#FFD166'), destaque * (.55 + .45 * Math.sin(t * 5))); e.mesh.position.y = destaque * .6; }
      else if (destaque > 0) base.lerp(new THREE.Color('#8f9aa6'), destaque * .55);
      e.mat.color.copy(base);
    }
  }
  return { grupo: g, atualizar, centroDe, centroGrupo, estados };
}
