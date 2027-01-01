"""Consulta direta de diagnósticos oficiais RS/SC; nunca transforma previsão em fato."""
from __future__ import annotations
import json, os, re
from datetime import datetime, timedelta
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlparse
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo
from . import config, fontes, roteiro, seguranca

TZ=ZoneInfo("America/Sao_Paulo")
FONTES={
 "RS":("https://www.defesacivil.rs.gov.br/inicial","https://www3.defesacivil.rs.gov.br/inicial","https://www.defesacivil.rs.gov.br/noticias"),
 "SC":("https://defesacivil.sc.gov.br/sc-em-tempo-real/","https://defesacivil.sc.gov.br/categoria/notas/","https://defesacivil.sc.gov.br/noticias/"),
}
HOSTS={"RS":{"www.defesacivil.rs.gov.br","www3.defesacivil.rs.gov.br","defesacivil.rs.gov.br"},
       "SC":{"defesacivil.sc.gov.br","www.defesacivil.sc.gov.br"}}
ESTADOS={"RS":"Rio Grande do Sul","SC":"Santa Catarina"}
TIPOS=("tornado","downburst","granizo","vendaval")
MESES=dict(zip("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(),range(1,13)))
RISCO=r"\b(?:risco|possibilidade|suspeita|previsao|previsto|possivel|investiga|investigacao|descartad[oa]|retrospectiva|nao)\b"

class Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[];self.heads=[];self.body=[];self.heading=None;self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
        if tag=="a":self.links.append(dict(attrs).get("href",""))
        if tag in ("h1","h2","h3","h4"):self.heading=[]
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip:self.skip-=1
        if tag in ("h1","h2","h3","h4") and self.heading is not None:
            self.heads.append(" ".join(self.heading));self.heading=None
    def handle_data(self,d):
        if self.skip:return
        t=" ".join(d.split())
        if t:
            self.body.append(t)
            if self.heading is not None:self.heading.append(t)

def pagina(raw):
    p=Pagina();p.feed(raw.decode("utf-8","replace"));return p

def permitido(url,uf):
    u=urlparse(url)
    return u.scheme=="https" and u.hostname in HOSTS[uf] and not u.query and not u.fragment

def baixar(url,uf):
    if not permitido(url,uf):raise ValueError("domínio não autorizado")
    with urlopen(Request(url,headers={"User-Agent":fontes.UA}),timeout=15) as r:
        if not permitido(r.geturl(),uf):raise ValueError("redirecionamento não autorizado")
        b=r.read(3_000_001)
        if len(b)>3_000_000:raise ValueError("resposta excessiva")
        return b

def diagnostico(raw,url,agora,municipios,uf):
    if not permitido(url,uf):return None,"fonte não autorizada"
    p=pagina(raw)
    alvo=next((h for h in p.heads if any(re.search(r"\b"+t+r"\b",config.norm(h)) for t in TIPOS)),"")
    n=config.norm(alvo)
    if not alvo or re.search(RISCO,n):return None,"sem diagnóstico explícito no título"
    tipos=[t for t in TIPOS if re.search(r"\b"+t+r"\b",n)]
    if len(tipos)!=1:return None,"classificação ambígua"
    tipo=tipos[0]
    titulo_confirma=bool(re.search(r"(?:confirma|constata|identifica|classifica|provoca)[^.;]{0,65}\b"+tipo+r"\b|\b"+tipo+r"\b[^.;]{0,40}(?:atingiu|confirmad[oa]|ocorreu)",n))
    if not titulo_confirma:return None,"título sem confirmação"
    cidades=[m for m in municipios if m["uf"]==uf and re.search(r"(?<![a-z])"+re.escape(config.norm(m["nome"]))+r"(?![a-z])",n)]
    cidades.sort(key=lambda x:len(x["nome"]),reverse=True)
    if not cidades or any(config.norm(x["nome"]) not in config.norm(cidades[0]["nome"]) for x in cidades[1:]):return None,"município ambíguo"
    cidade=cidades[0]
    texto=config.norm(" ".join(p.body))
    pos=texto.find(n)
    corpo=texto[pos+len(n):][:7500]
    # Data de publicação tem de estar logo após o título, antes do relato.
    head=corpo[:350]
    pub=re.search(r"publicacao\s*:\s*(\d{1,2})/(\d{1,2})/(20\d{2})\s+(?:as\s+)?(\d{1,2})h(\d{2})",head)
    meses="|".join(MESES)
    if pub:
        try:publicado=datetime(int(pub[3]),int(pub[2]),int(pub[1]),int(pub[4]),int(pub[5]),tzinfo=TZ)
        except ValueError:return None,"data inválida"
    else:
        pm=re.search(r"\b(\d{1,2})\s+de\s+("+meses+r")\s+de\s+(20\d{2})\b",head)
        if not pm:return None,"publicação sem data verificável"
        try:publicado=datetime(int(pm[3]),MESES[pm[2]],int(pm[1]),tzinfo=TZ)
        except ValueError:return None,"data inválida"
    if not agora-timedelta(hours=48)<=publicado<=agora+timedelta(minutes=5):return None,"publicação fora da janela"
    # Corte antes de recomendações e links de notícias relacionadas.
    corpo=re.split(r"\b(?:noticias relacionadas|mais noticias|compartilhe|leia tambem)\b",corpo,maxsplit=1)[0]
    if re.search(r"\b(?:descart\w+|nao\s+(?:foi|houve|confirmou|identificou)|suspeita|possibilidade)\b[^.;]{0,60}\b"+tipo+r"\b",corpo):return None,"diagnóstico negado ou incerto"
    if not re.search(r"(?:confirm\w+|constat\w+|identific\w+|classific\w+|caracteriz\w+)[^.;]{0,100}\b"+tipo+r"\b|\b"+tipo+r"\b[^.;]{0,50}(?:confirmad[oa]|classificad[oa])",corpo):return None,"corpo sem confirmação técnica"
    # A data do evento precisa aparecer associada ao ocorrido, e não só ao dia da notícia.
    relato=re.search(r"(?:ocorrid[oa]|ocorreu|atingiu|registrad[oa]|registrou)[^.;]{0,140}",corpo)
    trechos=[m.group(0) for m in re.finditer(r"(?:ocorrid[oa]|ocorreu|atingiu|registrad[oa]|registrou)[^.;]{0,140}",corpo[:3500])]
    # Aceita dia/mês explícito em relato; resolve ano usando publicação e virada de ano.
    datas=set()
    for t in trechos:
        for dm in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b",t):
            for ano in ([int(dm[3])] if dm[3] else [publicado.year,publicado.year-1]):
                try:
                    d=datetime(ano,int(dm[2]),int(dm[1])).date()
                    if 0<=(publicado.date()-d).days<=3:datas.add(d)
                except ValueError:pass
        for dm in re.finditer(r"\b(\d{1,2})\s+de\s+("+meses+r")(?:\s+de\s+(20\d{2}))?\b",t):
            try:
                d=datetime(int(dm[3] or publicado.year),MESES[dm[2]],int(dm[1])).date()
                if 0<=(publicado.date()-d).days<=3:datas.add(d)
            except ValueError:pass
    # SC costuma registrar "sexta-feira (09)" em título de confirmação.
    for dm in re.finditer(r"(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?\s*\((\d{1,2})\)",n):
        semana=("segunda","terca","quarta","quinta","sexta","sabado","domingo").index(dm[1])
        for k in range(4):
            d=publicado.date()-timedelta(days=k)
            if d.day==int(dm[2]) and d.weekday()==semana:datas.add(d)
    if len(datas)!=1:return None,"data do evento não verificada"
    data=next(iter(datas))
    if not 0<=(agora.astimezone(TZ).date()-data).days<=2:return None,"evento antigo ou futuro"
    return dict(uf=uf,tipo=tipo,cidade=cidade["nome"],ibge=cidade["codigo_ibge"],data=data.isoformat(),url=url,
        publicado=publicado.isoformat(),titulo=seguranca.limpar(alvo,160)),"confirmado"

def consultar(uf,agora,municipios,fetch=baixar):
    links=[];erros=[]
    for lista in FONTES[uf]:
        try:
            p=pagina(fetch(lista,uf))
            for href in p.links:
                u=urljoin(lista,href)
                if permitido(u,uf) and any(re.search(r"[-/]"+t+r"(?:[-/]|$)",urlparse(u).path) for t in TIPOS):links.append(u)
        except Exception as exc:erros.append(str(exc)[:160])
    if len(erros)==len(FONTES[uf]):raise RuntimeError("nenhum portal estadual acessível")
    confirmados=[];revisao=[{"motivo":"fonte parcialmente indisponível: "+e,"url":FONTES[uf][0]} for e in erros]
    for url in list(dict.fromkeys(links))[:12]:
        try:
            e,m=diagnostico(fetch(url,uf),url,agora,municipios,uf)
            if e:confirmados.append(e)
            elif m!="publicação fora da janela":revisao.append({"url":url,"motivo":m})
        except Exception as exc:revisao.append({"url":url,"motivo":"falha: "+str(exc)[:130]})
    return confirmados,revisao

def id_evento(e):
    return f"{e['ibge']}-oficial{e['uf'].lower()}_{e['tipo']}-{e['data']}"

def montar(e,agora):
    c=e["cidade"];uf=e["uf"];estado=ESTADOS[uf];tipo=e["tipo"];data=datetime.fromisoformat(e["data"]).strftime("%d/%m/%Y")
    fala_tipo="fenômeno de ventos descendentes conhecido como downburst" if tipo=="downburst" else tipo
    legenda=f"{c.upper()} — {tipo.upper()} CONFIRMADO PELA DEFESA CIVIL\nOcorrência registrada em {data}, segundo o comunicado oficial da Defesa Civil de {estado}. Não é um novo aviso de risco.\nFonte oficial: {e['url']}\n@previsao{uf.lower()}"
    return dict(tipo="alerta",apresenta="bia",validade=(agora+timedelta(hours=4)).astimezone(TZ).strftime("%Y-%m-%dT%H:%M"),
      titulo=f"{c.upper()}: {tipo.upper()}"[:34],etiquetas=["OCORRÊNCIA CONFIRMADA","DEFESA CIVIL"],ceu="chuva",trilha=False,
      fonte="Defesa Civil — "+e["url"],ticker=[c.upper(),tipo.upper(),"REGISTRO "+data],legenda=legenda,
      falas=[{"cena":"abertura","fala":f"Atenção, {estado}! A Defesa Civil confirmou o registro de {fala_tipo} em {c}, no dia {data}."},
      {"cena":"alerta","titulo":tipo.upper(),"detalhe":c.upper(),"fala":f"A classificação do fenômeno em {c} consta no comunicado oficial do órgão estadual."},
      {"cena":"frase","fala":"Esse registro é de uma ocorrência que já aconteceu. Não significa que exista um novo aviso de risco para o município neste momento."},
      {"cena":"frase","fala":"A fonte oficial da informação está indicada na legenda, para que você possa conferir a nota completa."},
      {"cena":"cta","chamada":"ACOMPANHE AS ATUALIZAÇÕES","fala":f"Siga o Previsão {estado} para acompanhar os próximos boletins e avisos oficiais."}])

def executar(agora=None,saida=Path("output")):
    agora=agora or datetime.now(TZ)
    municipios=config.municipios_monitorados();cfg=config.carregar()
    fila=[];confirmados=[];revisao=[]
    for uf in FONTES:
        try:
            raw=os.getenv("RADAR_"+uf+"_RECIBOS")
            if raw is None:raise RuntimeError("recibos não consultados")
            ja=set(json.loads(raw))
            eventos,rev=consultar(uf,agora,municipios)
            confirmados.extend(eventos);revisao.extend(rev)
            for e in eventos:
                oid=id_evento(e)
                if oid in ja or any(x["id"]==oid for x in fila):continue
                arq=saida/"radar"/oid/"comunicado.yaml"
                roteiro.gravar(montar(e,agora),arq)
                fila.append(dict(id=oid,arquivo=str(arq),canal="previsao-"+uf.lower(),
                    publicar=cfg.get("publicacao_oficial_sul") is True and os.getenv("RADAR_MODO")!="simulacao",
                    duracao_estimada_s=42,motivo="diagnóstico estadual direto, inequívoco e datado"))
        except Exception as exc:revisao.append({"url":FONTES[uf][0],"motivo":uf+": "+str(exc)[:150]})
    saida.mkdir(parents=True,exist_ok=True)
    rel=dict(confirmados=confirmados,revisao=revisao,edicoes=fila,consultado_em=agora.isoformat())
    (saida/"radar_regional.json").write_text(json.dumps(rel,ensure_ascii=False,indent=2),encoding="utf-8")
    (saida/"radar_resumo.md").write_text(f"## Monitor direto RS/SC\nConfirmados: {len(confirmados)} | revisão: {len(revisao)} | novos: {len(fila)}\n"+"\n".join(f"- {x['motivo']}: {x['url']}" for x in revisao),encoding="utf-8")
    print((saida/"radar_resumo.md").read_text())
    return rel
if __name__=="__main__":executar()
