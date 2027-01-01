"""Fonte primária regional: consulta direta de notícias técnicas do Simepar.
Publicação automática só de diagnóstico inequívoco, localizado e datado.
Notícias sem esses requisitos ficam para revisão; nunca viram confirmação por IA.
"""
from __future__ import annotations
import json
import os
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from . import config, fontes, roteiro, seguranca

FUSO=ZoneInfo("America/Sao_Paulo")
BASE="https://www.simepar.br"
LISTA=BASE+"/simepar/timeline/noticias"
MESES=dict(zip("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(),range(1,13)))
TIPOS={"tornado":"TORNADO","downburst":"DOWNBURST","granizo":"GRANIZO","vendaval":"VENDAVAL"}

class Pagina(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]; self.texto=[]; self.titulos=[]; self.heading=None; self.ignorar=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.ignorar+=1
        if tag=="a":
            href=dict(attrs).get("href","")
            link=urljoin(BASE,href)
            u=urlparse(link)
            if u.scheme=="https" and u.hostname in ("simepar.br","www.simepar.br") and re.fullmatch(r"/simepar/post/\d+/?",u.path) and not u.query:
                self.links.append(BASE+u.path.rstrip("/"))
        if tag in ("h1","h2","h3"): self.heading=[]
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.ignorar: self.ignorar-=1
        if tag in ("h1","h2","h3") and self.heading is not None:
            self.titulos.append(" ".join(self.heading));self.heading=None
    def handle_data(self,d):
        if self.ignorar: return
        t=" ".join(d.split())
        if t:
            self.texto.append(t)
            if self.heading is not None: self.heading.append(t)

def pagina(raw):
    p=Pagina();p.feed(raw.decode("utf-8","replace"));return p

def diagnostico(raw, url, agora, municipios):
    p=pagina(raw)
    texto=" ".join(p.texto)
    m=re.search(r"Publicado\s+em\s+(\d{2}/\d{2}/\d{4})\s+(?:às|as)\s+(\d{2}:\d{2})",texto,re.I)
    if not m: return None,"publicação sem data verificável"
    try: publicado=datetime.strptime(m.group(1)+" "+m.group(2),"%d/%m/%Y %H:%M").replace(tzinfo=FUSO)
    except ValueError: return None,"data inválida"
    if not agora-timedelta(hours=36)<=publicado<=agora+timedelta(minutes=5):
        return None,"publicação fora da janela"
    corpo=texto[m.end():].split("Sobre o Simepar",1)[0][:16000]
    tit=next((x for x in p.titulos if any(re.search(r"\b"+tp+r"\b",config.norm(x)) for tp in TIPOS)), "")
    n=config.norm(tit)
    if not tit or re.search(r"\b(risco|possibilidade|suspeita|previsto|previsao|pode|investiga|investigacao|possivel|nao|descarta|simulacao|estudo)\b",n):
        return None,"sem diagnóstico explícito no título"
    tipos=[tp for tp in TIPOS if re.search(r"\b"+tp+r"\b",n)]
    if len(tipos)!=1: return None,"classificação ambígua"
    tipo=tipos[0]
    # A localidade tem de constar explicitamente no título, não em uma cidade
    # citada como sede do radar ou numa ilustração de evento antigo.
    cidades=[m for m in municipios if m["uf"]=="PR" and re.search(r"(?<![a-z])"+re.escape(config.norm(m["nome"]))+r"(?![a-z])",n)]
    if not cidades: return None,"município não identificado no título"
    cidades.sort(key=lambda x:len(x["nome"]),reverse=True)
    cidade=cidades[0]
    if len(cidades)>1 and any(config.norm(x["nome"]) not in config.norm(cidade["nome"]) for x in cidades[1:]):
        return None,"mais de um município no título"
    bn=config.norm(corpo)
    if re.search(r"\b(?:nao\s+(?:foi|houve|se confirmou|confirmou)|descart\w*|suspeita|possivel)\b[^.;]{0,55}\b"+tipo+r"\b",bn):
        return None,"diagnóstico negado ou incerto"
    if tipo=="downburst":
        confirmado=bool(re.search(r"classificad[oa]\s+como\s+(?:um\s+)?downburst|confirm\w+\s+(?:um\s+)?downburst",bn))
    elif tipo=="tornado":
        confirmado=bool(re.search(r"simepar\s+(?:classifica|confirma)\s+(?:um\s+)?tornado",n) and
            re.search(r"(?:identific\w+|confirm\w+)[^.;]{0,100}tornado|tornado[^.;]{0,100}classificad[oa]",bn))
    else:
        confirmado=bool(re.search(r"simepar\s+(?:confirma|classifica)\s+(?:a ocorrencia de\s+)?"+tipo,n)
            and re.search(r"(?:registr\w+|confirm\w+)[^.;]{0,60}"+tipo,bn))
    if not confirmado: return None,"sem confirmação técnica inequívoca"
    dm=re.search(r"\b(\d{1,2})(?:o|º)?\s+de\s+("+"|".join(MESES)+r")\s+de\s+(20\d{2})\b",bn[:900])
    if not dm: return None,"data do evento não verificada"
    try: data=datetime(int(dm.group(3)),MESES[dm.group(2)],int(dm.group(1))).date()
    except ValueError: return None,"data do evento inválida"
    if not 0<=(agora.astimezone(FUSO).date()-data).days<=2: return None,"evento antigo ou futuro"
    return {"tipo":tipo,"cidade":cidade["nome"],"ibge":cidade["codigo_ibge"],"data":data.isoformat(),
            "publicado":publicado.isoformat(),"url":url,"titulo":seguranca.limpar(tit,160)},"confirmado pelo Simepar"

def baixar_oficial(url, timeout=20, tentativas=1):
    with urlopen(Request(url,headers={"User-Agent":fontes.UA}),timeout=timeout) as r:
        u=urlparse(r.geturl())
        if u.scheme!="https" or u.hostname not in ("simepar.br","www.simepar.br"):
            raise ValueError("redirecionamento fora do Simepar")
        b=r.read(3_000_001)
        if len(b)>3_000_000: raise ValueError("resposta excessiva")
        return b

def consultar(agora, municipios, baixar=baixar_oficial):
    # Busca direta no domínio do órgão, sem cotas de IA ou Google Notícias.
    idx=pagina(baixar(LISTA,timeout=20,tentativas=1))
    links=list(dict.fromkeys(idx.links))[:8]
    if not links: raise RuntimeError("Simepar: página sem links reconhecíveis; revisar fonte")
    confirmados=[]; revisao=[]; falhas=0
    for url in links:
        try:
            ev,motivo=diagnostico(baixar(url,timeout=15,tentativas=1),url,agora,municipios)
        except Exception as exc:
            falhas+=1
            revisao.append({"url":url,"motivo":"falha na fonte: "+str(exc)[:130]});continue
        if ev: confirmados.append(ev)
        elif motivo!="publicação fora da janela": revisao.append({"url":url,"motivo":motivo})
    if falhas==len(links): raise RuntimeError('Todas as páginas do Simepar falharam; consulta inconclusiva')
    return confirmados,revisao

def id_evento(e):
    return f"{e['ibge']}-simepar_{e['tipo']}-{e['data']}"

def montar(e, agora):
    c=e["cidade"];tipo=e["tipo"];rotulo=TIPOS[tipo]
    data=datetime.fromisoformat(e["data"]).strftime("%d/%m/%Y")
    fala_tipo="fenômeno de ventos descendentes conhecido como downburst" if tipo=="downburst" else tipo
    f=[{"cena":"abertura","fala":f"{c}, Paraná. O Simepar confirmou o registro de {fala_tipo} no dia {data}."},
       {"cena":"alerta","titulo":rotulo,"detalhe":c.upper(),"fala":f"A classificação é de uma ocorrência registrada em {c}, segundo o comunicado técnico oficial."},
       {"cena":"frase","fala":"O registro é de um fenômeno que já aconteceu. Não significa que exista um novo alerta de tornado ou tempestade neste momento."},
       {"cena":"frase","fala":"A fonte desta informação é o Sistema de Tecnologia e Monitoramento Ambiental do Paraná. O comunicado oficial está indicado na legenda."},
       {"cena":"cta","chamada":"ACOMPANHE AS ATUALIZAÇÕES","fala":"Siga o Previsão Paraná para acompanhar os próximos boletins e os avisos oficiais da sua região."}]
    legenda=f"{c.upper()} — {rotulo} CONFIRMADO PELO SIMEPAR\nOcorrência registrada em {data}. A classificação consta do comunicado técnico do Simepar. Não é um novo alerta de risco.\nFonte oficial: {e['url']}\n@previsaopr"
    return {"tipo":"alerta","apresenta":"bia","validade":(agora+timedelta(hours=4)).astimezone(FUSO).strftime("%Y-%m-%dT%H:%M"),
            "titulo":f"{c.upper()}: {rotulo}"[:34],"etiquetas":["OCORRÊNCIA CONFIRMADA","FONTE: SIMEPAR"],"ceu":"chuva","trilha":False,
            "fonte":"Simepar — "+e["url"],"ticker":[c.upper(),rotulo,"REGISTRO "+data],"falas":f,"legenda":legenda}

def executar(agora=None, saida=Path("output")):
    agora=agora or datetime.now(FUSO)
    confirmados,revisao=consultar(agora,config.municipios_monitorados())
    recibos=os.environ.get("RADAR_PR_RECIBOS")
    if recibos is None: raise RuntimeError("Sem leitura confirmada dos recibos PR; não publicar")
    ja=set(json.loads(recibos))
    fila=[]
    for e in confirmados:
        oid=id_evento(e)
        if oid in ja or any(x["id"]==oid for x in fila): continue
        arq=saida/"radar"/oid/"comunicado.yaml"
        roteiro.gravar(montar(e,agora),arq)
        fila.append({"id":oid,"arquivo":str(arq),"canal":"previsao-pr","publicar":config.carregar().get("publicacao_simepar_pr") is True and os.environ.get("RADAR_MODO")!="simulacao",
                     "duracao_estimada_s":42,"motivo":"diagnóstico direto e datado do Simepar"})
        if len(fila)>=2: break
    saida.mkdir(parents=True,exist_ok=True)
    rel={"confirmados":confirmados,"revisao":revisao,"edicoes":fila,"consultado_em":agora.isoformat()}
    (saida/"radar_regional.json").write_text(json.dumps(rel,ensure_ascii=False,indent=2),encoding="utf-8")
    (saida/"radar_resumo.md").write_text(f"## Monitor direto do Simepar\nConfirmados: {len(confirmados)} | para revisão: {len(revisao)} | novos: {len(fila)}\n" + "\n".join(f"- {x['motivo']}: {x['url']}" for x in revisao),encoding="utf-8")
    print((saida/"radar_resumo.md").read_text())
    return rel

if __name__=="__main__":
    executar()
