# meteorologia-3d-engine

Motor de vídeos **educativos de meteorologia em 3D** da rede de previsão
(Bira e Bia). Gera um Reel vertical 1080×1920, 30 fps, com narração Kokoro,
legendas palavra a palavra, efeitos sonoros e capa — sem GPU e sem nenhum
serviço pago.

Piloto: **"Por que as cidades alagam tão rápido?"** (`temas/alagamento`).

## Como funciona

```
roteiro.yaml ─► narrar.py (Kokoro, voz do Bira) ─► tempos.json (falas, palavras, boca)
                                                     │
                 engine/ (Three.js no Chrome headless)◄┘  cada quadro = função do tempo t
                 renderizar.py ─► JPEG por pipe ─► FFmpeg ─► video_mudo.mp4
mixar.py (chuva/correnteza/trovão sintetizados + SFX CC0 + trilha com ducking) ─► mix.wav
produzir.py ─► VIDEO.mp4 (loudnorm −14 LUFS) + CAPA.jpg + LEGENDA.txt + conferência
```

| Pasta / arquivo | O que faz |
| --- | --- |
| `engine/nucleo.js` | renderer, céu em degradê, luz do sol com sombras, clima (sol → temporal), câmera por planos |
| `engine/cidade.js` | cidade low poly em maquete com **corte do terreno**: camadas do solo, lençol freático, bueiro, poço, galeria pluvial, rio, bairro ribeirinho, montanhas, veículos |
| `engine/clima.js` | nuvens 3D, chuva instanciada com intensidade variável, respingos, raio, setas do caminho da água |
| `engine/bira.js` | Bira/Bia 3D com rig completo, IK de dois ossos, **anticolisão** dos braços, dedos com 2 falanges, olhos, pálpebras, sobrancelhas, boca com sincronia labial |
| `engine/overlay.js` | legendas sincronizadas, rótulos presos ao 3D, cartões de destaque, etiquetas de cena, transições, CTA |
| `temas/<tema>/` | `roteiro.yaml` (falas), `cenas.js` (coreografia), `legenda.txt` (texto da publicação) |
| `tools/` | `narrar.py`, `renderizar.py`, `mixar.py`, `conferir.py`, `produzir.py` |

## Rodar

```bash
pip install -r requirements/edu3d.txt && python -m playwright install chromium
cd meteorologia-3d-engine && npm ci && cd ..
python meteorologia-3d-engine/tools/produzir.py --tema alagamento --saida output/edu3d
```

No GitHub: **Actions → Vídeo educativo 3D → Run workflow** (tema, personagem,
roteiro e cenário). O resultado sai como artifact; **nada é publicado**.

### Novo tema

Copie `temas/alagamento`, troque as falas do `roteiro.yaml` e ajuste
`cenas.js` (planos de câmera, gestos, rótulos). Todos os tempos vêm da
narração: mudar o texto não desalinha animação, legenda nem som.

## Personagem

O Bira 3D é reconstruído a partir do desenho oficial
(`src/previsao/render/characters/elenco.py` e `hyperframes/compor.py`):
mesmas cores (pele `#A96D49`, camisa `#007F87`, calça `#234B67`), os quatro
tufos de cabelo nas posições do desenho, olhos ovais com brilho, sobrancelhas
grossas, nariz, sorriso, logo da UF na camisa e o contorno escuro "de tinta".
Voz: a mesma mistura Kokoro do pipeline (`pm_alex:0.82+pm_santa:0.18`, 1,04×).

Anticolisão: braço, cotovelo, mão e ponta do dedo são amostrados a cada
quadro contra tronco, pelve, pescoço e cabeça; a mão nunca vai para trás do
pescoço e o cotovelo não entra no corpo. O render grava a folga mínima e os
quadros com contato em `video_mudo_qa.json`.

## Ferramentas avaliadas (licenças para uso comercial)

| Projeto | Licença | Uso comercial | Decisão |
| --- | --- | --- | --- |
| Three.js | MIT | sim | **usado** — todo o 3D |
| FFmpeg | LGPL/GPL | sim (ferramenta externa) | **usado** — codificação e mixagem |
| Kokoro (pesos) / kokoro-onnx | Apache-2.0 / MIT | sim | **usado** — a mesma voz do pipeline |
| Kit de SFX (wyzowl/sfx-kit) e trilha já do repo | CC0 | sim | **reaproveitados** |
| React Three Fiber | MIT | sim | não usado: só uma camada React sobre o Three.js; não muda o visual |
| Theatre.js | core Apache-2.0, studio AGPL-3.0 | core sim | não usado: o editor é visual e manual; a coreografia aqui é gerada por código a partir da narração |
| Remotion | licença própria (grátis só para pessoa física/empresas de até 3 pessoas) | condicional | não usado: o render quadro a quadro próprio faz o mesmo sem a restrição |
| Blender | GPL (o que você cria é seu) | sim | não usado no piloto: Cycles na CPU levaria horas; útil no futuro para modelar peças e exportar glTF |
| Effekseer | MIT | sim | não usado: as partículas de chuva instanciadas no Three.js bastam e não pedem editor |
| OpenVDB | Apache-2.0 (antes MPL-2.0) | sim | não usado: nuvens volumétricas exigem render que só vale com GPU |
| FreeMoCap | AGPL-3.0 | sim (com cuidado se distribuir o software) | não usado: precisa de filmagem de uma pessoa; boa ideia para gestos futuros |
| OpenToonz, Synfig, Pencil2D, Friction, Natron | BSD / GPL | sim | não usados: programas de animação 2D/composição com interface gráfica, sem ganho para um 3D automatizado |
| SVG.js | MIT | sim | não usado: o 2D (legendas, rótulos) é desenhado direto no canvas |
| HyperFrames (já no pipeline) | — | — | reaproveitados as fontes, a trilha e os efeitos; o vídeo 3D não precisa da composição HTML dele |

## Alertas em 3D (todos os canais)

O tema `alerta` lê **o mesmo roteiro do "Comunicado em dupla"** (`comunicados/*.yaml`,
plantão de avisos, radar de ocorrências). A validação, a validade, a
alternância Bia/Bira, o `{arroba}` e a legenda são os do próprio
`hyperframes/comunicado_dupla.py` do canal — o 3D diz exatamente o que o 2D diria.

```bash
python meteorologia-3d-engine/tools/produzir.py --comunicado comunicados/piloto_alerta_3d.yaml \
    --cenario cidade-rio --saida output/edu3d [--consulta output/plantao/consulta.json]
```

- Bia e Bira juntos na cena; quem fala olha para a câmera, quem escuta olha para quem fala.
- O clima da cidade sai do texto oficial: chuva/tempestade, granizo (pedras que quicam),
  vento (folhas e chuva inclinada), calor, frio, nevoeiro. Nunca inventa fenômeno.
- Moldura pulsando na cor do grau (amarelo/laranja/vermelho), faixa do alerta,
  placa QUANDO/ONDE, cidades sob aviso, números grandes, faixa de rodapé (ticker),
  cartões 199/193 e marca d'água "SIMULAÇÃO" quando o roteiro é de teste.
- Workflow manual **"Alerta em 3D (piloto, sem publicar)"** em qualquer repositório com o motor.

### Rede: um motor só

Todos os canais usam a ação `pabloramoa-dev/previsao-modelo/.github/actions/alerta-3d@main`
(script `tools/alerta_3d_rede.sh`). Mudou aqui, mudou em todos. O @previsaosc mantém
uma cópia deste motor (`previsao-sc/meteorologia-3d-engine`), que também serve ao Reel
das 18h: copie as alterações para lá.

- **Capa só dos alertas** (`engine/capa_alerta.js`): cor do grau, evento gigante, dupla
  recortada, número do aviso, onde e até quando. Ocupa também os primeiros 0,8 s do
  vídeo, então aparece mesmo onde o canal não envia capa. Conteúdo entre y=240 e y=1680 (recorte 3:4 da grade).
- **Sem grau oficial, sem cor inventada**: a capa diz "RISCO PREVISTO" ou "ALERTA".
- Recursos: rua alagando com carro boiando (só se o aviso fala em alagamento/inundação),
  viatura com giroflex, números do aviso em destaque, cartão "O QUE FAZER", chuva inclinada pelo vento.
- `tools/de_beats.py`: converte o roteiro dos canais sem Comunicado em dupla (RJ, Sul Flu, SP, PR, BSB).
- Cenários: `cidade-rio` (interior), `litoral`, `rio-orla`, `floripa`.
- Falhou ou estourou o tempo: `usado=normal` e o canal publica o vídeo normal. Desligar: variável `ALERTA_3D=nao`.

## Alerta modelo 2 (`temas/alerta/cenas_v2.js`)

Padrão da rede desde 02/01/2027. Para um canal voltar ao anterior: `modelo: "1"` na ação `alerta-3d`.
Cada assunto da fala vira um plano próprio, cortado na palavra: vento, granizo, chuva, calor,
validade, orientação e comentário. Os números vêm só do texto do aviso. Direção inspirada no
`Leonxlnx/cinetic` (MIT); nenhum código dele é usado aqui.
