import subprocess as s
for r in """ """.split() or "previsao-rj previsao-pr previsaomg previsaobahia previsao-pe previsao-sc previsao-se previsao-es previsao-ce previsao-pa previsao-ma previsao-pb previsao-rs previsao-am previsao-bsb o-tempo-sp previsao-sul-fluminense".split():
    s.run(['git','clone','-q','--depth','1','-b','previsto-confirmado',f'https://github.com/pabloramoa-dev/{r}','/tmp/'+r],check=True)
    code="""
import previsto_confirmado as pc, json
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
cfg=pc.config(); tz=ZoneInfo(cfg.get('timezone') or 'America/Sao_Paulo'); ag=datetime.now(timezone.utc).astimezone(tz)
for a in pc.avisos_a_confirmar('.',ag,tz):
    t=pc.tipo_do_evento(a['evento']); print('AVISO',a['dia'],a['evento'],a['faladas'])
    for n,f in (('metar',lambda:pc.fatos_do_aeroporto(a,cfg,t)),('cemaden',lambda:pc.fatos_da_chuva(a,cfg,t)),('imprensa',lambda:pc.fatos_da_imprensa(a,cfg,t))):
        try:
            for x in f(): print('   ',n,x['peso'],x['frase'],'|',x['quando'],'|',x['fonte'])
        except Exception as e: print('   ERRO',n,repr(e)[:200])
print('RESULTADO',json.dumps(pc.confirmar('manha'),ensure_ascii=False))
"""
    o=s.run(['python','-c',code],cwd='/tmp/'+r,capture_output=True,text=True); print('@@',r); print(o.stdout,o.stderr[-600:],flush=True)
