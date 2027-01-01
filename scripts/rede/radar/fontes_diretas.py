"""Portais primários complementares. Só URLs HTTPS e hosts fixos, sem adivinhar data.
A falta de acesso ou metadado vira diagnóstico, nunca 'não ocorreu'.
"""
from datetime import datetime,timedelta,timezone
from html.parser import HTMLParser
from urllib.parse import urljoin,urlparse
from urllib.request import urlopen,Request
from . import config,fontes,seguranca
PORTAIS={
    'MS': ('https://agenciadenoticias.ms.gov.br/',),
    'MT': ('https://cuiaba.mt.gov.br/noticias',),
    'MA': ('https://imperatriz.ma.gov.br/noticias/',),
    'AM': ('https://www.sgb.gov.br/',),
    'SP': ('https://cge.prefeitura.sp.gov.br/v3/sala-de-imprensa.jsp',),
    'GO': ('https://goias.gov.br/defesacivil/',),
    'MG': ('https://www.agenciaminas.mg.gov.br/noticias',),
    'BA': ('https://www.ba.gov.br/inema/',),
}
class Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.links=[]; self.meta={}; self.h1=[]; self.inh=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='meta' and a.get('content'): self.meta[a.get('property') or a.get('name') or a.get('itemprop','')]=a['content']
        if tag=='h1':self.inh=True
        if tag=='time' and a.get('datetime'):self.meta.setdefault('datePublished',a['datetime'])
    def handle_endtag(self,tag):
        if tag=='h1':self.inh=False
    def handle_data(self,data):
        if self.inh:self.h1.append(data)
def _pagina(url,host):
    if urlparse(url).scheme!='https' or urlparse(url).hostname!=host: raise ValueError('host fora da lista')
    with urlopen(Request(url,headers={'User-Agent':fontes.UA}),timeout=10) as r:
        if urlparse(r.geturl()).hostname!=host:raise ValueError('redirecionamento não autorizado')
        b=r.read(2_000_001)
    if len(b)>2_000_000:raise ValueError('resposta excessiva')
    p=Pagina();p.feed(b.decode('utf-8','replace'));return p
def consultar(uf,agora):
    noticias=[];erros=[]
    for portal in PORTAIS.get(uf,()):
        host=urlparse(portal).hostname
        try:
            listagem=_pagina(portal,host)
            termos=('chuva','temporal','calor','alag','granizo','enchente','rodovia','rio-negro','inund','desliz','vendaval','tornado','microexplosao','downburst')
            links=list(dict.fromkeys(urljoin(portal,x) for x in listagem.links))
            links=[x for x in links if urlparse(x).scheme=='https' and urlparse(x).hostname==host and
                   any(t in config.norm(urlparse(x).path) for t in termos) and not urlparse(x).query][:6]
            for u in links:
                try:
                    p=_pagina(u,host)
                    t=seguranca.limpar(p.meta.get('og:title') or ' '.join(p.h1),300)
                    data=p.meta.get('article:published_time') or p.meta.get('datePublished') or p.meta.get('publication_date')
                    if not t or not data: continue
                    d=datetime.fromisoformat(data.replace('Z','+00:00'))
                    if not d.tzinfo: continue
                    if not agora-timedelta(hours=24)<=d<=agora+timedelta(minutes=10):continue
                    noticias.append(dict(titulo=t,url=u,dominio=host,veiculo=host,publicado=d.isoformat(),trecho='',oficial=True,origem='portal_oficial_direto'))
                except Exception as exc: erros.append(f'{host}: {type(exc).__name__}')
        except Exception as exc: erros.append(f'{host}: {type(exc).__name__}')
    return noticias,erros
