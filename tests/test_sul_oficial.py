from datetime import datetime
from zoneinfo import ZoneInfo
from scripts.rede.radar.sul_oficial import diagnostico,id_evento
from scripts.rede.radar.publicar import sul_oficial_liberado
TZ=ZoneInfo("America/Sao_Paulo")
M=[{"uf":"RS","nome":"Flores da Cunha","codigo_ibge":"4308201"},{"uf":"SC","nome":"Santo Amaro da Imperatriz","codigo_ibge":"4215703"}]
RS="https://www.defesacivil.rs.gov.br/defesa-civil-confirma-ocorrencia-de-tornado-em-flores-da-cunha"
SC="https://defesacivil.sc.gov.br/nota-meteorologica-sdc-sc-tornado-atingiu-santo-amaro-da-imperatriz/"
def test_rs_confirma():
    raw=b'<h1>Defesa Civil confirma tornado em Flores da Cunha</h1><p>Publicacao: 09/12/2025 as 17h57min</p><p>O Centro de Monitoramento confirmou um tornado ocorrido na cidade (8/12).</p>'
    e,_=diagnostico(raw,RS,datetime(2025,12,9,19,tzinfo=TZ),M,"RS")
    assert e and id_evento(e)=="4308201-oficialrs_tornado-2025-12-08"
def test_sc_confirma():
    raw='<h2>NOTA METEOROLÓGICA SDC/SC - Tornado atingiu o município de Santo Amaro da Imperatriz na última sexta-feira (09)</h2><p>11 de maio de 2025</p><p>A Defesa Civil constatou a ocorrência de um tornado.</p>'.encode()
    e,_=diagnostico(raw,SC,datetime(2025,5,11,12,tzinfo=TZ),M,"SC")
    assert e and e["data"]=="2025-05-09"
def test_negacao():
    raw=b'<h2>Descartada a possibilidade de tornado em Santo Amaro da Imperatriz</h2><p>11 de maio de 2025</p>'
    assert not diagnostico(raw,SC,datetime(2025,5,11,12,tzinfo=TZ),M,"SC")[0]
def test_publicador():
    url="https://github.com/pabloramoa-dev/previsao-modelo/releases/download/radar-4308201-oficialrs_tornado-2025-12-08-123/REEL.mp4"
    assert sul_oficial_liberado("previsaors",url,"TORNADO CONFIRMADO PELA DEFESA CIVIL\n"+RS+"\n@previsaors")
    assert not sul_oficial_liberado("previsaosc",url,"TORNADO CONFIRMADO PELA DEFESA CIVIL\n"+RS+"\n@previsaors")
    assert not sul_oficial_liberado("previsaors",url,"RISCO DE TORNADO\n"+RS+"\n@previsaors")
