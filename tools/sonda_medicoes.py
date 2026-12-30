import json,urllib.request as u,datetime as d,sys
UA={'User-Agent':'PrevisaoTempoBrasil/2.0 (avisos meteorologicos publicos)'}
def g(url,n=700):
    try:
        r=u.urlopen(u.Request(url,headers=UA),timeout=40); b=r.read(); print('\nOK',r.status,len(b),url); print(b[:n].decode('utf-8','replace')); return b
    except Exception as e: print('\nERRO',url,repr(e)[:200], getattr(e,'read',lambda:b'')()[:200])
h=d.datetime.now(d.timezone.utc); on=(h-d.timedelta(days=1)).date().isoformat()
g(f'https://apitempo.inmet.gov.br/estacao/dados/{on}/1800')
g(f'https://apitempo.inmet.gov.br/estacao/dados/{on}')
g(f'https://apitempo.inmet.gov.br/estacao/{on}/{on}/A801')
g('https://apitempo.inmet.gov.br/estacoes/T',300)
g('https://apitempo.inmet.gov.br/condicao/capitais/'+on)
for b in ('https://resources.cemaden.gov.br/graficos/interativo/getJson2.php?uf=RS','http://sjc.salvar.cemaden.gov.br/resources/graficos/interativo/getJson2.php?uf=RS','https://painelalertas.cemaden.gov.br/wsAlertas2'): g(b)
x=g('https://aviationweather.gov/api/data/metar?ids=SBPA,SBCX,SBSM,SBCF,SBGL,SBBR,SBFL,SBCT&hours=30&format=json',1200)
if x:
    j=json.loads(x); print(len(j)); [print(m['rawOb']) for m in j if any(k in m['rawOb'] for k in ('TS','GR ','G3','G4','G5','G6','SQ'))][:40]
g('https://aviationweather.gov/api/data/stationinfo?bbox=-34,-74,6,-34&format=json',500)
g('https://news.google.com/rss/search?q=%22Porto%20Alegre%22%20temporal%20when:2d&hl=pt-BR&gl=BR&ceid=BR:pt-419',300)
