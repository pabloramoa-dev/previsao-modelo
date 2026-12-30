import json,urllib.request as u,csv,math
UA={'User-Agent':'PrevisaoTempoBrasil/2.0 (avisos meteorologicos publicos)'}
g=lambda url:u.urlopen(u.Request(url,headers=UA),timeout=60).read()
UF=dict(zip("11 12 13 14 15 16 17 21 22 23 24 25 26 27 28 29 31 32 33 35 41 42 43 50 51 52 53".split(),"RO AC AM RR PA AP TO MA PI CE RN PB PE AL SE BA MG ES RJ SP PR SC RS MS MT GO DF".split()))
M=list(csv.DictReader(open('scripts/rede/municipios.csv',encoding='utf-8-sig')))
la=[k for k in M[0] if k.lower().startswith('lat')][0]; lo=[k for k in M[0] if k.lower().startswith('lon')][0]
S={}
for a in range(-34,6,8):
    for b in range(-74,-33,8):
        try: j=json.loads(g(f'https://aviationweather.gov/api/data/stationinfo?bbox={a},{b},{a+8},{b+8}&format=json') or b'[]')
        except Exception as e: print('erro',a,b,e); continue
        for s in j:
            if s['country']=='BR' and 'METAR' in s['siteType']: S[s['icaoId']]=s
ids=sorted(S); ok={}
for i in range(0,len(ids),40):
    for m in json.loads(g('https://aviationweather.gov/api/data/metar?ids='+','.join(ids[i:i+40])+'&hours=24&format=json') or b'[]'): ok[m['icaoId']]=ok.get(m['icaoId'],0)+1
for i in ids:
    if i not in ok: continue
    s=S[i]; d=sorted((math.hypot(float(m[la])-s['lat'],(float(m[lo])-s['lon'])*math.cos(math.radians(s['lat'])))*111,m['nome'],UF[m['codigo_ibge'][:2]]) for m in M)[:3]
    print('EST',i,ok[i],s['site'],'|',' ; '.join(f'{n}/{f} {k:.0f}km' for k,n,f in d))
