// pagina.js — monta o mundo, carrega o tema e expõe a API de render:
//   await M3D.preparar({tempos, roteiro, tema, handle, uf})
//   M3D.quadro(t) -> dataURL JPEG 1080x1920
//   M3D.qa()      -> relatório de anticolisão e desempenho
import * as THREE from 'three';
import { criarMundo, aplicarClima, aplicarCeuHora, camera as cam, W, H } from './nucleo.js';
import { criarCidade } from './cidade.js';
import { criarNuvens, atualizarNuvens, criarChuva, atualizarChuva, criarRaio, criarParticulas, atualizarParticulas } from './clima.js';
import { criarPersonagem, posar } from './bira.js';
import { carregarFontes } from './overlay.js';
import { capaAlerta } from './capa_alerta.js';

const gl = document.getElementById('gl');
const saida = document.getElementById('saida');
saida.width = W; saida.height = H;
const ctx = saida.getContext('2d');
ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';

window.M3D = {
  async preparar({ tempos, roteiro, tema, handle = roteiro?.handle || 'previsaorj', uf = 'RJ', fontes = '/hyperframes/assets/fonts', escala = 1 }) {
    await carregarFontes(fontes);
    gl.width = Math.round(W * escala); gl.height = Math.round(H * escala);
    const mundo = criarMundo(gl, escala);
    const cidade = criarCidade(mundo.scene, { cenario: roteiro.cenario, vivas: Number(roteiro.modelo) === 2 });
    const nuvens = criarNuvens(mundo.scene);
    const chuva = criarChuva(mundo.scene);
    chuva.limpa = Number(roteiro.modelo) === 2;
    const raio = criarRaio(mundo.scene);
    // um ou mais apresentadores (dupla Bia e Bira nos alertas/comunicados)
    const nomes = roteiro.personagens || [roteiro.personagem || 'bira'];
    const elenco = {};
    for (const n of nomes) { elenco[n] = criarPersonagem(n, uf); mundo.scene.add(elenco[n].raiz); }
    const bira = elenco[nomes[0]];
    const E = {
      mundo, cidade, tempos, roteiro, handle, raio, nuvensObj: nuvens, estado: { urbano: -1, rio: -1.6 },
      camera: (planos, t) => cam(mundo, planos, t),
      clima: (s, f) => aplicarClima(mundo, s, f),
      ceuHora: (h, n, f) => aplicarCeuHora(mundo, h, n, f),
      nuvens: (t, s) => atualizarNuvens(nuvens, t, s),
      chuva: (t, k, c, chao, vento = .18) => atualizarChuva(chuva, t, k, c, chao, vento, mundo.camera.position),
      posarBira: (t, o) => posar(bira, t, o),
      posarP: (n, t, o) => posar(elenco[n], t, o), elenco,
      particulas: (o) => Object.assign(criarParticulas(mundo.scene, o), { cam: mundo.camera.position }), atualizarParticulas,
    };
    const mod = await import(`../temas/${tema}/cenas.js`);
    this.tema = mod.criarTema(E);
    this.mundo = mundo; this.bira = bira; this.E = E;
    this.ms = [];
    mundo.renderer.compile(mundo.scene, mundo.camera);
    return { duracao: tempos.duracao, sons: this.tema.sons, blocos: this.tema.blocos };
  },
  /** refazer3d=false: reaproveita a cena 3D do quadro anterior e só redesenha a
   *  camada 2D (legendas, placas, letreiro). É a animação "em dois" (12-15
   *  quadros 3D/s com texto a 30 fps): quase metade do tempo de render. */
  quadro(t, qualidade = .9, refazer3d = true) {
    const t0 = performance.now();
    if (refazer3d || !this._ja) {
      this.tema.atualizar(t);
      this.mundo.renderer.render(this.mundo.scene, this.mundo.camera);
      this._ja = true;
    }
    ctx.drawImage(gl, 0, 0, W, H);
    this.tema.desenhar(ctx, t);
    const url = saida.toDataURL('image/jpeg', qualidade);
    this.ms.push(performance.now() - t0);
    return url;
  },
  /** capa 1080x1920: quadro 3D do tema + título grande, sem legendas */
  capa(t, linhas, cam = null, selo = 'METEOROLOGIA EM 3D') {
    this.tema.atualizar(t);
    if (cam) { const c = this.mundo.camera; c.position.set(...cam.p); c.fov = cam.fov || 50; c.updateProjectionMatrix(); c.lookAt(...cam.a); }
    this.mundo.renderer.render(this.mundo.scene, this.mundo.camera);
    ctx.drawImage(gl, 0, 0, W, H);
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, 'rgba(10,25,40,.82)'); g.addColorStop(.38, 'rgba(10,25,40,.15)'); g.addColorStop(.75, 'rgba(10,25,40,0)'); g.addColorStop(1, 'rgba(10,25,40,.55)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
    ctx.font = '800 54px Barlow';
    const sw = ctx.measureText(selo).width + 80;
    ctx.fillStyle = '#FFD166'; ctx.beginPath(); ctx.roundRect(W / 2 - sw / 2, 190, sw, 84, 42); ctx.fill();
    ctx.fillStyle = '#122E43'; ctx.fillText(selo, W / 2, 234);
    linhas.forEach((ln, i) => {
      ctx.font = '900 100px Poppins';
      ctx.lineWidth = 26; ctx.strokeStyle = '#122E43'; ctx.strokeText(ln, W / 2, 400 + i * 122);
      ctx.fillStyle = i === linhas.length - 1 ? '#FFD166' : '#ffffff'; ctx.fillText(ln, W / 2, 400 + i * 122);
    });
    ctx.font = '800 50px Barlow'; ctx.fillStyle = '#ffffff'; ctx.fillText('@' + this.E.handle, W / 2, H - 130);
    return saida.toDataURL('image/jpeg', .93);
  },
  /** capa só dos alertas (capa_alerta.js); spec vem de tools/de_comunicado.py */
  capaAlerta(t, spec) { return capaAlerta(this, gl, saida, ctx, t, spec); },
  trilhos(fps = 10) {
    const out = {};
    for (const [k, fn] of Object.entries(this.tema.trilhos)) {
      out[k] = []; for (let t = 0; t <= this.tema.fim; t += 1 / fps) out[k].push(+fn(t).toFixed(3));
    }
    return out;
  },
  qa() {
    const qs = Object.values(this.E.elenco), ms = this.ms.slice().sort((a, b) => a - b);
    const piores = qs.flatMap(q => q.qa.piores);
    return { quadros: Math.max(...qs.map(q => q.qa.quadros)), folga_min_m: +(Math.min(...qs.map(q => q.qa.folgaMin)) * .8).toFixed(4),
      correcoes_anticolisao: qs.reduce((a, q) => a + q.qa.correcoes, 0),
      quadros_com_contato: piores.length, piores: piores.slice(0, 20),
      ms_mediana: ms.length ? +ms[Math.floor(ms.length / 2)].toFixed(1) : null,
      triangulos: this.mundo.renderer.info.render.triangles, chamadas: this.mundo.renderer.info.render.calls };
  },
};
window.M3D_PRONTO = true;
