"""Regressões offline: 27 UFs, virada de ano, fontes, trava, deduplicação.
Executável tanto por unittest quanto na bateria pytest do GitHub.
"""
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from scripts.rede.radar import config, noticias, validacao, motor, armazem, publicar

NOW=datetime.fromisoformat('2027-01-01T00:30:00-03:00')
def e(t,domain='a.com.br',oficial=False,url=None):
    return dict(titulo=t,dominio=domain,veiculo=domain,publicado='2026-12-31T18:00:00-03:00',url=url or 'https://'+domain+'/2026/noticia',oficial=oficial,trecho='')

class Nacional(unittest.TestCase):
    def test_cadastro(self):
        m=config.municipios_monitorados()
        self.assertEqual(len(m),len({x["codigo_ibge"] for x in m}))
        self.assertGreaterEqual(len(m),5570)
        self.assertEqual(len({x['uf'] for x in m}),27)
        self.assertIsNone(config.canal_do_municipio('5208707')) # GO: não forçar credencial
        self.assertEqual(config.canal_do_municipio('2304400'),'previsao-ce')
        self.assertEqual(config.canal_do_municipio('3300407'),'previsao-sul-fluminense')
        self.assertEqual({x['nome'] for x in motor.municipios_no_titulo('Temporal alaga Cuiabá e Várzea Grande','MT')},{'Cuiabá','Várzea Grande'})
    def test_data_ano_novo(self):
        self.assertTrue(validacao.evidencia_relevante(e('Temporal alaga Cuiabá'),'Cuiabá',NOW,24)[0])
    def test_cuiaba_dois_veiculos(self):
        c={'cidade':'Cuiabá','uf':'MT','ibge':'5103403','canal':None}
        fontes=[e('Temporal alaga ruas e pronto-socorro em Cuiabá','a.com.br'),
                e('Chuva forte provoca alagamentos em Cuiabá e Várzea Grande','b.com.br')]
        self.assertEqual(noticias.prova(c,fontes,NOW)['tipo'],'alagamento')
        self.assertIsNone(noticias.prova(c,fontes[:1],NOW))
    def test_alerta_granizo_nao_confirma(self):
        c={'cidade':'Goiânia'}
        f=[e('Previsão de granizo em Goiânia','a.com.br'), e('Defesa Civil alerta para risco de granizo em Goiânia','b.com.br')]
        self.assertIsNone(noticias.prova(c,f,NOW))
        f=[e('Chuva com granizo cai em Goiânia','a.com.br'),e('Goiânia registra chuva de granizo','b.com.br')]
        self.assertEqual(noticias.prova(c,f,NOW)['tipo'],'granizo')
        self.assertIsNone(noticias.prova(c,[f[0],e(f[0]['titulo'],'b.com.br')],NOW))
    def test_diagnostico_tecnico_exige_fonte_oficial(self):
        c={'cidade':'Cuiabá'}
        f=[e('Defesa Civil confirma tornado em Cuiabá','a.com.br'),e('Tornado confirmado em Cuiabá','b.com.br')]
        self.assertIsNone(noticias.prova(c,f,NOW))
        f=[e('Defesa Civil confirma tornado em Cuiabá','cuiaba.mt.gov.br',True)]
        self.assertEqual(noticias.prova(c,f,NOW)['tipo'],'tornado')
        f=[e('Defesa Civil confirma microexplosão em Cuiabá','cuiaba.mt.gov.br',True)]
        self.assertEqual(noticias.prova(c,f,NOW)['tipo'],'microexplosao')
        f=[e('Cidade registra sensação térmica de 47°C em Cuiabá','cuiaba.mt.gov.br',True)]
        self.assertIsNone(noticias.prova(c,f,NOW))
    def test_calor_rio_nao_viram_temporal(self):
        c={'cidade':'Manaus','uf':'AM','ibge':'1302603','canal':'previsao-am'}
        f=e('Rio Negro sobe mais e chega a cota de 18,96 metros em Manaus','sgb.gov.br',True)
        p=noticias.prova(c,[f],NOW)
        self.assertEqual(p['tipo'],'nivel_rio')
        self.assertIn('NÍVEL DO RIO',noticias.montar(c,p,NOW,{'handle':'previsaoam'})['legenda'])
    def test_pendencia_e_recibo(self):
        c={'cidade':'Goiânia','uf':'GO','ibge':'5208707','canal':None}
        p=noticias.prova(c,[e('Chuva com granizo cai em Goiânia','a.com.br'),e('Goiânia registra chuva de granizo','b.com.br')],NOW)
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'RADAR_ESTADO':tmp,'RADAR_MODO':'simulacao'}):
            oc=armazem.Ocorrencias(); ed=[]
            motor._edicao_noticia(c,p,oc,NOW,Path(tmp),config.carregar(),ed)
            self.assertEqual(ed,[])
            self.assertEqual(next(iter(oc.d['noticias'].values()))['estado'],'sem canal autorizado')
            c['canal']='previsao-go'
            motor._edicao_noticia(c,p,oc,NOW,Path(tmp),config.carregar(),ed)
            self.assertEqual(ed,[])
    def test_motor_nacional_com_fontes_simuladas(self):
        # Usa FontesAoVivo real com respostas locais, exercitando a triagem
        # e os dois caminhos de coleta sem nenhuma chamada de rede.
        f=[e('Temporal alaga ruas de Cuiabá','a.com.br'),
           e('Chuva forte provoca alagamentos em Cuiabá','b.com.br'),
           e('Temporal alaga rodovias no interior','c.com.br')]
        for modo in ('rapida','profunda'):
            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'RADAR_ESTADO':tmp,'RADAR_NOTICIAS_DESTINOS':''}):
                cache=armazem.Cache()
                src=motor.FontesAoVivo(cache,NOW,rapida=modo=='rapida')
                with patch.object(config,'estados',return_value={'MT':'Mato Grosso'}), \
                     patch.object(src,'alertas_defesa_civil',return_value=[]), \
                     patch.object(src,'alertas_inmet',return_value=[]), \
                     patch.object(src,'chuva',return_value=([],{})), \
                     patch.object(src,'oficiais_diretas',return_value=[]), \
                     patch.object(src,'noticias',return_value=f), \
                     patch.object(src,'tavily',return_value=([],'simulado')), \
                     patch.object(motor.fontes,'consultas_municipios',return_value=[]), \
                     patch.object(motor.llm,'extrair',return_value=(None,'simulado')):
                    rel=motor.executar(modo,NOW,src=src,saida=Path(tmp)/'output',cache=cache)
                    self.assertGreaterEqual(rel['triagem_gratuita'],1)
                    self.assertTrue(rel['pistas_estaduais_sem_municipio'])
                    self.assertTrue(rel['noticias_confirmadas'])
                    self.assertEqual(rel['edicoes'],[])
    def test_trava_publicador(self):
        base='https://github.com/pabloramoa-dev/previsao-modelo/releases/download/radar-5103403-noticia_alagamento-2026-12-31-123/REEL.mp4'
        leg='CUIABÁ — NOTÍCIA CONFIRMADA: ALAGAMENTOS\nFontes consultadas:\nhttps://a.com.br/news\n@previsaomt'
        self.assertFalse(publicar.noticia_confirmada_liberada('previsaomt',base,leg))   # desligado em 02/01/2027
        with patch.object(Path, 'read_text', lambda self, **k: 'publicacao_noticias_confirmadas: true\n'):   # chave ligada só no teste
            self.assertTrue(publicar.noticia_confirmada_liberada('previsaomt',base,leg))
            self.assertFalse(publicar.noticia_confirmada_liberada('previsaogo',base,leg))
            self.assertFalse(publicar.noticia_confirmada_liberada('previsaomt',base,leg.replace('CONFIRMADA','PREVISTA')))
            self.assertFalse(publicar.noticia_confirmada_liberada('previsaomt',base.replace('noticia_alagamento','alagamento'),leg))
if __name__=='__main__':unittest.main()
