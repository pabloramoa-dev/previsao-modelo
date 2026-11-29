"""Boletim oficial diário do Cemaden, separado de ocorrências confirmadas.

Somente grupos regionais explicitamente associados à UF e risco moderado
ou superior. Formatos novos ou boletim ausente ficam registrados, sem
inventar municípios nem afirmar que houve desastre.
"""
from __future__ import annotations
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo
from . import config, fontes, roteiro

BASE = 'https://www.gov.br/cemaden/pt-br/assuntos/riscos-geo-hidrologicos/'
FUSO = ZoneInfo('America/Sao_Paulo')

class Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.paragrafos, self.atual = [], [], None
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href')
            if href:
                self.links.append(href)
        if tag in ('p', 'h2', 'h3', 'h4'):
            self.atual = []
        if tag == 'br' and self.atual is not None:
            self.atual.append(' ')
    def handle_data(self, data):
        if self.atual is not None:
            self.atual.append(data)
    def handle_endtag(self, tag):
        if tag in ('p', 'h2', 'h3', 'h4') and self.atual is not None:
            self.paragrafos.append(' '.join(''.join(self.atual).split()))
            self.atual = None

def carregar(url):
    p = Pagina()
    p.feed(fontes.baixar(url, timeout=35).decode('utf-8', errors='replace'))
    return p

def boletim(agora):
    data = agora.strftime('%d-%m-%Y')
    p = carregar(BASE)
    links = []
    for href in p.links:
        u = urljoin(BASE, href)
        parsed = urlparse(u)
        if parsed.scheme == 'https' and parsed.netloc == 'www.gov.br' and re.fullmatch(
                re.escape(urlparse(BASE).path) + data + r'-previsao-de-riscos-geo-hidrologicos(?:-\d+)?/?', parsed.path):
            links.append(u)
    if not links:
        raise ValueError('Boletim do dia não localizado na página oficial')
    url = links[0]
    return url, carregar(url).paragrafos

def extrair(paragrafos):
    index = {(m['uf'], config.norm(m['nome'])): m for m in config.municipios_monitorados()}
    saida = {}
    for p in paragrafos:
        t = config.norm(p)
        risco = re.search(r'\b(moderada|moderado|alta|alto|muito alta|muito alto)\b', t)
        if not risco or not re.search(r'possibilidade de ocorrencia|probabilidade de ocorrencia', t):
            continue
        tipo = 'geológico' if 'movimentos de massa' in t or 'deslizamento' in t and 'eventos hidrologicos' not in t else 'hidrológico' if 'eventos hidrologicos' in t else None
        if not tipo:
            continue
        reg = re.search(r'regio(?:es|ao) geograficas? intermediarias?\s+de\s+(.+?)(?:,?\s+devido|,?\s+em funcao|,?\s+em razao|,?\s+considerando|\s*\(figura|$)', t)
        if not reg:
            continue
        for trecho, uf in re.findall(r'([^()]+)\(([a-z]{2})\)', reg.group(1)):
            for nome in re.split(r'\s+e\s+|,|\s*[-–]\s*', trecho.strip(' ,')):
                nome = re.sub(r'^\s*(?:e\s+|de\s+|do\s+|da\s+)+', '', nome).strip()
                m = index.get((uf.upper(), nome))
                if not m:
                    continue
                canal = m['canal']
                nivel = 'moderado' if risco.group().startswith('modera') else 'alto'
                saida.setdefault(canal, {}).setdefault((tipo, nivel), set()).add(m['nome'])
    return saida

def juntar(nomes):
    nomes = sorted(nomes)
    return ', '.join(nomes[:-1]) + ' e ' + nomes[-1] if len(nomes) > 1 else nomes[0]

def gerar(url, dados, agora, pasta):
    edicoes = []
    data = agora.date().isoformat()
    for canal, riscos in sorted(dados.items()):
        cfg = config.canais_ativos()[canal]
        todos = set().union(*riscos.values())
        locais = juntar(todos)
        detalhes = [f'Risco {tipo} {nivel} nas regiões de {juntar(nomes)}.' for (tipo,nivel),nomes in sorted(riscos.items())]
        falas = [{'cena':'abertura','fala': f'Atenção, quem mora nas regiões de {locais}! O Cemaden publicou uma previsão de risco para hoje.'}]
        for (tipo,nivel), nomes in sorted(riscos.items()):
            falas.append({'cena':'alerta','titulo':f'RISCO {tipo.upper()} {nivel.upper()}', 'detalhe':juntar(nomes),
                         'fala':f'O boletim indica risco {tipo} {nivel} nas regiões de {juntar(nomes)}.'})
        if any(t == 'hidrológico' for t,n in riscos):
            falas.append({'cena':'frase','fala':'Atenção às margens de rios e córregos. Não atravesse áreas alagadas, nem a pé, nem de carro.'})
        if any(t == 'geológico' for t,n in riscos):
            falas.append({'cena':'frase','fala':'Em áreas de encosta, fique atento a rachaduras e outros sinais de instabilidade. Siga as orientações das autoridades locais.'})
        falas += [{'cena':'frase','fala':'Este é um aviso preventivo para as regiões citadas. Não é confirmação de enchente ou deslizamento em todos os municípios.'},
                  {'cena':'frase','fala':'Em situação de emergência, ligue cento e noventa e nove para a Defesa Civil ou cento e noventa e três para os Bombeiros.'},
                  {'cena':'cta','chamada':'COMPARTILHE','fala':'Compartilhe este aviso com quem mora nessas regiões e acompanhe as informações oficiais.'}]
        id = 'cemaden-' + canal + '-' + data + '-' + hashlib.sha256('|'.join(detalhes).encode()).hexdigest()[:10]
        arq = pasta / 'radar' / id / 'comunicado.yaml'
        rot = {'tipo':'alerta','apresenta':'bia','validade':data+'T23:59:59-03:00',
               'titulo':'CEMADEN: AVISO DE RISCO','etiquetas':['PREVENTIVO',agora.strftime('%d/%m')],
               'ceu':'chuva','trilha':False,'fonte':'Cemaden/MCTI — '+url,
               'ticker':['RISCO PREVENTIVO','DEFESA CIVIL 199','BOMBEIROS 193'],
               'falas':falas,'legenda':f'⚠️ CEMADEN — AVISO PREVENTIVO | {agora:%d/%m/%Y}\n'+'\n'.join(detalhes)+'\nRisco regional, não ocorrência confirmada em cada município. Siga a Defesa Civil. 199 / 193.\nFonte: '+url+'\n@'+cfg['handle']}
        roteiro.gravar(rot, arq)
        edicoes.append({'id':id,'arquivo':str(arq),'canal':canal,'publicar':config.modo()=='publicacao'})
    return edicoes

def main():
    agora = datetime.now(FUSO)
    url, ps = boletim(agora)
    dados = extrair(ps)
    out = Path('output')
    edicoes = gerar(url, dados, agora, out)
    out.mkdir(exist_ok=True)
    (out/'radar_regional.json').write_text(json.dumps({'edicoes':edicoes,'fonte':url},ensure_ascii=False))
    print('Cemaden:', url, '| canais:', ', '.join(sorted(dados)) or 'nenhum risco regional extraído')
    for e in edicoes:
        print(e['canal'], e['id'])

if __name__ == '__main__':
    main()
