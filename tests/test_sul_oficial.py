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
    from pathlib import Path
    from unittest.mock import patch
    url="https://github.com/pabloramoa-dev/previsao-modelo/releases/download/radar-4308201-oficialrs_tornado-2025-12-08-123/REEL.mp4"
    assert not sul_oficial_liberado("previsaors",url,"TORNADO CONFIRMADO PELA DEFESA CIVIL\n"+RS+"\n@previsaors")   # desligado em 02/01/2027
    with patch.object(Path, 'read_text', lambda self, **k: 'publicacao_oficial_sul: true\n'):   # chave ligada só no teste
        assert sul_oficial_liberado("previsaors",url,"TORNADO CONFIRMADO PELA DEFESA CIVIL\n"+RS+"\n@previsaors")
        assert not sul_oficial_liberado("previsaosc",url,"TORNADO CONFIRMADO PELA DEFESA CIVIL\n"+RS+"\n@previsaors")
        assert not sul_oficial_liberado("previsaors",url,"RISCO DE TORNADO\n"+RS+"\n@previsaors")

def test_regressao_laguna_2026():
    url="https://defesacivil.sc.gov.br/tempestade-severa-em-laguna-provoca-tornado-localizado-e-microexplosoes-na-noite-desta-quarta-feira-30/"
    # Fixture resumida fiel à nota oficial de 31/12/2026 (sem copiar o artigo).
    raw='<h2>Tempestade severa em Laguna provoca tornado localizado e microexplosões na noite desta quarta-feira (30)</h2><p>31 de dezembro de 2026</p><p>Em Campos Verdes, a análise técnica caracterizou a ocorrência de um tornado após avaliação dos vídeos e danos.</p>'.encode()
    mun=M+[{"uf":"SC","nome":"Laguna","codigo_ibge":"4209409"}]
    e,_=diagnostico(raw,url,datetime(2027,1,1,1,tzinfo=TZ),mun,"SC")
    assert e and id_evento(e)=="4209409-oficialsc_tornado-2026-12-30"
def test_nao_confirma_provoca_so_titulo():
    raw='<h2>Tempestade em Laguna provoca tornado nesta quarta-feira (30)</h2><p>31 de dezembro de 2026</p><p>Há suspeita de ocorrência de tornado.</p>'.encode()
    assert not diagnostico(raw,SC,datetime(2027,1,1,1,tzinfo=TZ),M+[{"uf":"SC","nome":"Laguna","codigo_ibge":"4209409"}],"SC")[0]
