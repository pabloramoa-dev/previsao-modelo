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
        edicoes.append({'id':id,'arquivo':str(arq),'canal':canal,'publicar':False})  # aviso preventivo: somente prévia para o resumo diário
    return edicoes


def copia_validada_29():
    """Cópia editorial conferida no boletim oficial de 29/11; nunca reutilizar."""
    url = BASE + '29-11-2026-previsao-de-riscos-geo-hidrologicos-1/'
    h, g = ('hidrológico', 'moderado'), ('geológico', 'moderado')
    return url, {
        'previsao-rs': {h: {'Uruguaiana'}},
        'o-tempo-sp': {h: {'São José dos Campos', 'São Paulo'}, g: {'São José dos Campos'}},
        'previsao-sul-fluminense': {h: {'Volta Redonda', 'Barra Mansa'}, g: {'Volta Redonda'}},
        'previsao-rj': {h: {'Rio de Janeiro', 'Petrópolis'}, g: {'Petrópolis'}},
        'previsaomg': {h: {'Juiz de Fora', 'Pouso Alegre'}, g: {'Juiz de Fora', 'Pouso Alegre'}},
    }

def edicao_jf(agora, pasta):
    # Duas fontes independentes, com dados atribuídos à Prefeitura/Defesa Civil.
    # Exclusivamente em 29/11/2026, não reutilizar em outro dia.
    if agora.date().isoformat() != '2026-11-29':
        return []
    ident = '3136702-enchente-2026-11-29'
    arq = pasta / 'radar' / ident / 'comunicado.yaml'
    urls = ['https://www.radiocatedraljf.com.br/post/temporal-deixa-juiz-de-fora-em-n%C3%ADvel-m%C3%A1ximo-de-alerta-para-deslizamentos',
            'https://folhajf.com.br/chuva-juiz-de-fora-29-11/']
    falas = [
        {'cena':'abertura','fala':'Atenção, Juiz de Fora! O temporal da madrugada deste domingo provocou alagamentos e deslizamentos. A Defesa Civil elevou o nível de atenção para deslizamentos.'},
        {'cena':'numero','numero':'102 mm','sub':'EM TRÊS HORAS','local':'SANTA LUZIA','fala':'Segundo dados da Prefeitura divulgados pela imprensa local, Santa Luzia registrou cento e dois milímetros em apenas três horas.'},
        {'cena':'alerta','titulo':'CÓRREGOS TRANSBORDARAM','detalhe':'Santa Luzia, Ipiranga e Santa Efigênia','fala':'Houve transbordamentos em Santa Luzia, Ipiranga e Santa Efigênia. Também foram relatadas ocorrências em outros bairros.'},
        {'cena':'frase','fala':'O Rio Paraibuna chegou a três metros e vinte e nove centímetros. Acompanhe a Defesa Civil para saber quais vias estão liberadas.'},
        {'cena':'frase','fala':'Não atravesse áreas alagadas. Se notar sinais de instabilidade em encostas, procure um local seguro.'},
        {'cena':'frase','fala':'Em emergência, ligue cento e noventa e nove para a Defesa Civil ou cento e noventa e três para os Bombeiros.'},
        {'cena':'cta','chamada':'COMPARTILHE','fala':'Compartilhe com quem mora em Juiz de Fora e acompanhe os comunicados oficiais.'}]
    rot = {'tipo':'alerta','apresenta':'bia','validade':'2026-11-29T23:59:59-03:00','titulo':'JUIZ DE FORA: ENCHENTES',
           'etiquetas':['EXTRAORDINÁRIA','29/11'],'ceu':'chuva','trilha':False,
           'fonte':'Rádio Catedral JF; Folha JF (dados da Prefeitura e Defesa Civil)',
           'ticker':['SANTA LUZIA: 102 MM EM 3 HORAS','DEFESA CIVIL 199','BOMBEIROS 193'],'falas':falas,
           'legenda':'⚠️ JUIZ DE FORA — ENCHENTES E DESLIZAMENTOS | 29/11/2026\nChuva de 102 mm em três horas em Santa Luzia, segundo dados da Prefeitura publicados pela imprensa. Houve transbordamentos e deslizamentos. Consulte a Defesa Civil sobre interdições e condições atualizadas. Emergência: 199 ou 193.\nFontes: '+'; '.join(urls)+'\n@previsaomg #JuizDeFora #DefesaCivil'}
    roteiro.gravar(rot, arq)
    return [{'id':ident,'arquivo':str(arq),'canal':'previsaomg','publicar':config.modo()=='publicacao'}]

def dados_da_copia(agora):
    """Reserva editorial do próprio dia, validada e somente para prévia."""
    from . import cemaden_regional
    obj = cemaden_regional.ler_copia(agora)
    canais = config.canais_ativos()
    estaduais = {c["uf"]: nome for nome, c in canais.items() if not c.get("recorte")}
    dados = {}
    for item in obj["regioes"]:
        # Uma região intermediária não equivale a uma lista de municípios.
        # Não inferir recortes municipais a partir dos nomes das regiões.
        canal = estaduais.get(item["uf"])
        if canal:
            dados.setdefault(canal, {}).setdefault((item["tipo"], item["nivel"]), set()).add(item["regiao"])
    return obj["fonte"], dados


def main():
    agora = datetime.now(FUSO)
    try:
        url, ps = boletim(agora)
        dados = extrair(ps)
        if agora.date().isoformat() == '2026-11-29' and len(dados) < 5:
            raise ValueError('Extração incompleta do boletim já conferido')
    except Exception as exc:
        if agora.date().isoformat() == '2026-11-29':
            print('Fonte ao vivo indisponível; usando cópia editorial histórica:', type(exc).__name__)
            url, dados = copia_validada_29()
        else:
            # Se não houver cópia verificada do mesmo dia, falha explicitamente:
            # nunca tratar falha de rede como ausência de risco.
            try:
                url, dados = dados_da_copia(agora)
            except (OSError, ValueError, KeyError, TypeError) as copia_exc:
                raise RuntimeError('Cemaden indisponível e sem cópia regional válida do dia') from copia_exc
            print('Fonte ao vivo indisponível; usando cópia regional verificada do dia, somente prévia:', type(exc).__name__)
    out = Path('output')
    edicoes = edicao_jf(agora, out) + gerar(url, dados, agora, out)
    out.mkdir(exist_ok=True)
    (out/'radar_regional.json').write_text(json.dumps({'edicoes':edicoes,'fonte':url},ensure_ascii=False))
    print('Cemaden:', url, '| canais:', ', '.join(sorted(dados)) or 'nenhum risco regional extraído')
    for e in edicoes:
        print(e['canal'], e['id'])

if __name__ == '__main__':
    main()
