"""Uma execução do radar.

  leve      (modo legado, sem agendamento automático).
  profunda  (07 e 19h BRT): alertas + RSS estadual e municipal em lotes +
            chuva prevista (MET Norway) + investigação hiperlocal dos candidatos.

Fluxo de uma investigação (do mais barato para o mais caro):
  1. Google Notícias RSS do município (grátis, com cache)
  2. Tavily SÓ se faltar confirmação ou detalhe (bairros/rios) — com teto
  3. OpenRouter :free para interpretar; sem ele, extração em Python
  4. validação editorial -> roteiro -> fila de edição (simulação por padrão)
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import armazem, config, extracao, fontes, llm, roteiro, tavily, validacao, noticias, fontes_diretas

FUSO = ZoneInfo('America/Sao_Paulo')
STOP_NOMES = {'serra', 'bonito', 'planalto', 'vitoria', 'esperanca', 'progresso', 'uniao', 'triunfo', 'cristal',
              'alegre', 'central', 'jardim', 'brasilia', 'colorado', 'bandeirantes', 'cascavel', 'natal', 'sao paulo',
              'rio de janeiro', 'bahia', 'parana', 'goias', 'para', 'sul', 'norte', 'pedras', 'pontal', 'castro',
              'campo grande', 'santa maria', 'amparo', 'sumidouro', 'sapucaia', 'ipe', 'nova friburgo'}


class FontesAoVivo:
    def __init__(self, cache, agora, rapida=False):
        self.cache, self.agora, self.erros = cache, agora, []
        self.janela = config.carregar()['investigacao']['janela_noticia_horas']
        self.rapida = rapida

    def _tentar(self, nome, fn, padrao):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - fonte fora do ar não derruba o radar
            self.erros.append({'fonte': nome, 'erro': f'{type(e).__name__}: {str(e)[:160]}'})
            return padrao

    def alertas_defesa_civil(self):
        return self._tentar('IDAP/Defesa Civil', lambda: fontes.alertas_defesa_civil(self.agora), [])

    def alertas_inmet(self):
        return self._tentar('INMET', lambda: fontes.alertas_inmet(self.agora), [])

    def noticias(self, consulta):
        c = self.cache.obter('rss', consulta)
        if c is not None:
            return c
        r = self._tentar('Google Notícias', lambda: fontes.google_noticias(consulta, self.agora, self.janela), None)
        if r is None:
            return []
        ttl = (10 if self.rapida else config.carregar()['investigacao']['cache_rss_minutos']) * 60
        return self.cache.guardar(r, ttl, 'rss', consulta)

    def oficiais_diretas(self, uf):
        c = self.cache.obter('portais_oficiais', uf)
        if c is not None:
            return c
        r, erros = fontes_diretas.consultar(uf, self.agora)
        self.erros.extend({'fonte':'portal oficial '+uf,'erro':e} for e in erros)
        if not erros:
            self.cache.guardar(r, 15*60, 'portais_oficiais', uf)
        return r

    def chuva(self, municipios):
        r = self._tentar('MET Norway', lambda: fontes.varrer_chuva(municipios, self.agora, self.cache), ([], {}))
        return r

    def tavily(self, consulta, cotas):
        return tavily.pesquisar(consulta, cotas, self.cache)


# ------------------------------------------------------------------ candidatos
@lru_cache(maxsize=27)
def _gazetteer(uf: str):
    ms = [m for m in config.municipios_monitorados() if m['uf'] == uf]
    ms = [m for m in ms if (m.get('capital') == '1' or config.norm(m['nome']) not in STOP_NOMES) and len(m['nome']) >= 5]
    return sorted(ms, key=lambda m: -len(m['nome']))


def municipios_no_titulo(titulo: str, uf: str):
    t = f' {config.norm(titulo)} '
    encontrados = []
    for m in _gazetteer(uf):
        n = config.norm(m['nome'])
        if re.search(rf'(?<![a-z]){re.escape(n)}(?![a-z])', t):
            if any(n in config.norm(x['nome']) for x in encontrados):
                continue
            if m.get('capital') == '1' and re.search(rf'\b(?:estado|interior) de {re.escape(n)}\b', t):
                continue
            encontrados.append(m)
    return encontrados


def municipio_no_titulo(titulo: str, uf: str):
    return next(iter(municipios_no_titulo(titulo, uf)), None)


def juntar_candidatos(alertas, chuvas, regionais) -> dict[str, dict]:
    idx = {m['codigo_ibge']: m for m in config.municipios_monitorados()}
    cand: dict[str, dict] = {}

    def pegar(ibge):
        m = idx[ibge]
        return cand.setdefault(ibge, {'ibge': ibge, 'cidade': m['nome'], 'uf': m['uf'], 'canal': m['canal'],
                                      'alertas': [], 'chuva_prevista': None, 'pistas': [], 'motivos': []})
    for a in alertas:
        for c in a.get('ibge', []):
            if c in idx:
                k = pegar(c)
                k['alertas'].append({x: a.get(x) for x in ('orgao', 'evento', 'severidade', 'fim', 'fonte')})
                k['motivos'].append(f"alerta {a.get('orgao', '')}: {a.get('evento', '')} ({a.get('severidade', '')})")
    for ch in chuvas:
        k = pegar(ch['ibge'])
        k['chuva_prevista'] = ch
        k['motivos'].append('chuva prevista: ' + ', '.join(ch['gatilhos']))
    for p in regionais:
        k = pegar(p['ibge'])
        k['pistas'].append(p['noticia'])
        k['motivos'].append('notícia regional: ' + p['noticia']['titulo'][:90])
    return cand


def pontuar(c: dict) -> float:
    sev = {'Extreme': 40, 'Severe': 25, 'Moderate': 10, 'Minor': 3}
    s = max([sev.get(a.get('severidade'), 0) for a in c['alertas']] or [0])
    s += 15 * min(4, len(c['pistas']))
    s += 35 * min(3, sum(bool(noticias.tipos_confirmados(e)) for e in c['pistas']))
    if c['chuva_prevista']:
        s += 5 * len(c['chuva_prevista']['gatilhos'])
        if c['chuva_prevista']['acumulado_previsto_mm'].get(24, 0) > config.carregar()['limiares']['prioridade_maxima_mm_24h']:
            s += 30
    return s


# ------------------------------------------------------------------ investigação
def investigar(c: dict, src, cotas, cache, agora: datetime, gratuito=False) -> dict:
    inv = config.carregar()['investigacao']
    janela = inv['janela_noticia_horas']
    ev = list(c['pistas'])
    ev += src.noticias(fontes.consulta_municipio(c['cidade'], c['uf']))
    ev += src.noticias(f'"{c["cidade"]}" "Defesa Civil" when:2d')
    rel, descartadas = [], {}
    vistos = set()
    for e in ev:
        k = (e.get('url'), config.norm(e.get('titulo', ''))[:80])
        if k in vistos:
            continue
        vistos.add(k)
        ok, motivo = validacao.evidencia_relevante(e, c['cidade'], agora, janela)
        if ok:
            rel.append(e)
        else:
            descartadas[motivo] = descartadas.get(motivo, 0) + 1

    py = extracao.extrair(c['cidade'], c['uf'], rel)
    raizes = {validacao.dominio_raiz(e.get('dominio', '')) for e in rel if not e.get('oficial')}
    precisa_aprofundar = rel and (len(raizes) < 2 or not py['bairros'] or not py['rios_corregos'])
    situacao_tavily = 'nao_necessario'
    if not gratuito and (precisa_aprofundar or (c['alertas'] and not rel)):
        q = f'{c["cidade"]} {c["uf"]} chuva Defesa Civil bairros atingidos rio ocorrências'
        extra, situacao_tavily = src.tavily(q, cotas)
        por_url = {x.get('url'): x for x in rel}
        for e in extra:
            ok, motivo = validacao.evidencia_relevante(e, c['cidade'], agora, janela)
            if not ok:
                descartadas[motivo] = descartadas.get(motivo, 0) + 1
            elif e.get('url') in por_url:          # mesma matéria: só acrescenta o trecho
                por_url[e['url']]['trecho'] = por_url[e['url']].get('trecho') or e.get('trecho', '')
            else:
                rel.append(e)
                por_url[e.get('url')] = e
        py = extracao.extrair(c['cidade'], c['uf'], rel)

    if not rel:
        classif = validacao.classificar(c, [], {'situacao': 'indefinido'}, agora)
        return {'candidato': c, 'evidencias': [], 'descartadas': descartadas, 'fatos': None,
                'classificacao': classif, 'tavily': situacao_tavily, 'llm': 'nao_necessario'}

    data_ref = agora.astimezone(FUSO).date().isoformat()
    fatos_llm, situacao_llm = (None, 'python_gratuito') if gratuito else llm.extrair(c['cidade'], c['uf'], rel, data_ref, cotas, cache)
    fatos = validacao.mesclar(fatos_llm, py)
    fatos, descartes = validacao.ancorar(fatos, rel)
    if fatos.get('situacao') not in ('ocorrencia_confirmada', 'risco_previsto', 'indefinido'):
        fatos['situacao'] = py['situacao']
    classif = validacao.classificar(c, rel, fatos, agora)
    return {'candidato': c, 'evidencias': rel, 'descartadas': descartadas, 'fatos': fatos,
            'fatos_descartados_por_falta_de_ancora': descartes, 'classificacao': classif,
            'tavily': situacao_tavily, 'llm': situacao_llm}


# ------------------------------------------------------------------ execução

def edicoes_defesa_civil(alertas, monitorados, ocorrencias, agora, saida, cfg):
    """CAP IDAP válido é suficiente para um AVISO, nunca para afirmar ocorrência.
    Agrupa municípios por aviso e canal, fora da cota de investigação jornalística.
    """
    from hashlib import sha256
    from . import seguranca
    idx = {m['codigo_ibge']: m for m in monitorados}
    fila = []
    vistos = set()
    niveis = {'Minor': 'baixo', 'Moderate': 'moderado', 'Severe': 'severo', 'Extreme': 'extremo'}
    for a in alertas:
        if a.get('fonte') != 'https://idapfile.mdr.gov.br/idap/api/rss/cap' or not a.get('id'):
            continue
        if 'defesa civil' not in config.norm(a.get('orgao', '')).replace('_', ' ').replace('-', ' '):
            continue
        if a.get('severidade') not in niveis:
            continue
        try:
            inicio = datetime.fromisoformat(a['inicio'])
            fim = datetime.fromisoformat(a['fim'])
            if not inicio.tzinfo or not fim.tzinfo or fim <= max(agora, inicio) or inicio > agora + timedelta(hours=24):
                continue
        except (KeyError, ValueError, TypeError):
            continue
        por_canal = {}
        for ibge in set(a.get('ibge', [])):
            if ibge in idx and idx[ibge].get('canal'):
                m = idx[ibge]
                por_canal.setdefault(m['canal'], []).append(m['nome'])
        for nome, cidades in por_canal.items():
            canal = dict(cfg['canais'][nome], nome=nome)
            cidades = sorted(set(cidades))
            evento = seguranca.limpar(a.get('evento'), 100)
            if not evento:
                continue
            chave = '|'.join(str(a.get(k, '')) for k in ('orgao', 'id', 'evento', 'severidade', 'inicio', 'fim'))
            chave += '|' + nome + '|' + '|'.join(cidades)
            oid = 'dc-' + sha256(chave.encode('utf-8')).hexdigest()[:24]
            if oid in vistos or ocorrencias.em_producao(oid) or ocorrencias.fatos_ja_publicados(oid):
                continue
            vistos.add(oid)
            nivel = niveis[a['severidade']]
            tz = ZoneInfo(canal['fuso']) if canal.get('fuso') else FUSO
            i, f = inicio.astimezone(tz), fim.astimezone(tz)
            periodo = f"de {i:%d/%m às %H:%M} até {f:%d/%m às %H:%M}"
            if canal.get('fuso_nome'):
                periodo += f", {canal['fuso_nome']}"
            exemplos = ', '.join(cidades[:5])
            orgao = seguranca.limpar(a['orgao'], 100)
            orientacao = seguranca.limpar(a.get('instrucoes') or '', 420)
            descricao = seguranca.limpar(a.get('descricao') or '', 350)
            falas = [
                {'cena': 'abertura', 'fala': f'Atenção, {exemplos}! A Defesa Civil emitiu aviso de {evento.lower()}, com severidade {nivel}.'},
                {'cena': 'alerta', 'titulo': 'AVISO OFICIAL', 'detalhe': exemplos[:100],
                 'fala': f'O aviso abrange {len(cidades)} município(s) deste canal e vale {periodo}. Confira a lista no vídeo e na fonte oficial.'},
                {'cena': 'frase', 'fala': descricao or 'O comunicado indica risco, não confirma que o fenômeno já ocorreu.'},
                {'cena': 'frase', 'fala': orientacao or 'Acompanhe as atualizações da Defesa Civil e siga as orientações para sua localidade.'},
                {'cena': 'frase', 'fala': 'Em emergência, ligue 199 para a Defesa Civil ou 193 para os Bombeiros.'},
                {'cena': 'cta', 'chamada': 'COMPARTILHE O AVISO', 'fala': 'Envie este aviso a quem mora nas localidades sob alerta.'},
            ]
            lista = ', '.join(cidades)
            legenda = f"AVISO OFICIAL DA DEFESA CIVIL — {evento} | {nivel}. Validade {periodo}. Municípios: {lista}. "
            if len(legenda) > 1500:
                legenda = f"AVISO OFICIAL DA DEFESA CIVIL — {evento} | {nivel}. Validade {periodo}. {len(cidades)} municípios; lista no vídeo e no IDAP oficial. "
            legenda += 'Risco previsto, não ocorrência confirmada. ' + (orientacao + ' ' if orientacao else '') + 'Emergência: 199 / 193. {arroba}'
            rot = {'tipo': 'alerta', 'apresenta': cfg['edicao']['apresenta'],
                   'validade': f.isoformat(), 'titulo': ('RISCO DE ' + evento.upper())[:34],
                   'etiquetas': ['DEFESA CIVIL', 'AVISO OFICIAL'], 'ceu': 'chuva', 'trilha': False,
                   'fonte': orgao + ' — ' + a['fonte'], 'ticker': cidades,
                   'falas': falas, 'legenda': legenda}
            arq = saida / 'radar' / oid / 'comunicado.yaml'
            roteiro.gravar(rot, arq)
            ocorrencias.registrar_pendente(oid, {'aviso:' + oid}, str(arq), agora.isoformat())
            dur = round(sum(len(x['fala'].split()) for x in falas) / roteiro.PALAVRAS_POR_SEG, 1)
            fila.append({'id': oid, 'gerar': True, 'motivo': 'aviso oficial independente da Defesa Civil',
                         'arquivo': str(arq), 'canal': nome, 'duracao_estimada_s': dur,
                         'publicar': False})  # avisos CAP entram apenas no resumo diário local
    return fila


def _edicao_noticia(c, prova, ocorrencias, agora, saida, cfg, edicoes):
    from datetime import datetime as dt
    tipo = prova['tipo']
    # Dia da primeira matéria; mantém o mesmo ID através da virada do dia
    # se o mesmo tipo/cidade já tiver sido detectado nas últimas 48h.
    data = min(dt.fromisoformat(e['publicado'].replace('Z','+00:00')) for e in prova['fontes']).astimezone(FUSO).date().isoformat()
    oid = f"{c['ibge']}-noticia_{tipo}-{data}"
    reg = ocorrencias.d.setdefault('noticias', {})
    for k, v in reg.items():
        if k.startswith(f"{c['ibge']}-noticia_{tipo}-") and v.get('visto',0) >= agora.timestamp()-48*3600:
            oid = k
            break
    antigo = reg.get(oid, {})
    recibos = set(os.environ.get('RADAR_NOTICIAS_RECIBOS','').split(','))
    reg[oid] = {'id':oid,'cidade':c['cidade'],'uf':c['uf'],'tipo':tipo,'canal':c.get('canal'),
                'fontes':[{k:e.get(k) for k in ('titulo','url','dominio','publicado')} for e in prova['fontes']],
                'visto':agora.timestamp(),'tentativa':antigo.get('tentativa',0),'estado':'confirmada'}
    item = reg[oid]
    if oid in recibos or antigo.get('estado') == 'publicada':
        item['estado'] = 'publicada'
        return {'gerar':False,'motivo':'recibo Meta existente'}
    if not c.get('canal'):
        item['estado'] = 'sem canal autorizado'
        return {'gerar':False,'motivo':item['estado']}
    canal = cfg['canais'][c['canal']]
    permitidos = set(os.environ.get('RADAR_NOTICIAS_DESTINOS','').split(','))
    # Receptor instalado e recibos consultados com sucesso na rodada.
    publicar = (cfg.get('publicacao_noticias_confirmadas') is True
                and os.environ.get('RADAR_MODO') != 'simulacao' and c['canal'] in permitidos)
    if not publicar:
        item['estado'] = 'aguarda receptor/recibos ou simulação'
        return {'gerar':False,'motivo':item['estado']}
    if item['tentativa'] and agora.timestamp()-item['tentativa'] < 3*3600:
        item['estado'] = 'aguardando recibo Meta'
        return {'gerar':False,'motivo':item['estado']}
    if any(x.get('id') == oid for x in edicoes):
        return {'gerar':False,'motivo':'já está na fila desta rodada'}
    if sum('-noticia_' in e.get('id','') for e in edicoes) >= 4:
        item['estado'] = 'confirmada na fila de renderização'
        return {'gerar':False,'motivo':item['estado']}
    rot = noticias.montar(c, prova, agora, canal)
    arq = saida/'radar'/oid/'comunicado.yaml'
    roteiro.gravar(rot, arq)
    item['tentativa'] = agora.timestamp()
    item['estado'] = 'aguardando recibo Meta'
    ed = {'id':oid,'arquivo':str(arq),'canal':c['canal'],'gerar':True,
          'motivo':'notícia confirmada por fontes concordantes','duracao_estimada_s':rot['_radar']['duracao_estimada_s'],'publicar':True}
    edicoes.append(ed)
    return ed


def executar(modo: str, agora: datetime | None = None, src=None, saida: Path = Path('output'),
             cache=None, cotas=None, ocorrencias=None) -> dict:
    agora = agora or datetime.now(timezone.utc)
    cfg = config.carregar()
    cache = cache or armazem.Cache()
    cotas = cotas or armazem.Cotas(agora)
    ocorrencias = ocorrencias or armazem.Ocorrencias()
    src = src or FontesAoVivo(cache, agora, rapida=modo=='rapida')
    monitorados = config.municipios_monitorados()
    # edições renderizadas com sucesso desde a última execução (vem do workflow)
    confirmadas = {x.strip() for x in os.environ.get('RADAR_EDICOES_OK', '').split(',') if x.strip()}
    pendencias = ocorrencias.resolver_pendentes(agora, confirmadas)

    alertas_dc = src.alertas_defesa_civil()
    edicoes_dc = edicoes_defesa_civil(alertas_dc, monitorados, ocorrencias, agora, saida, cfg) if modo != 'rapida' else []
    alertas = alertas_dc + src.alertas_inmet()
    chuvas, info_chuva, regionais = [], {}, []
    cobertura = {'municipios_consultados_rss': 0, 'lotes_rss': 0, 'lotes_com_falha': 0, 'por_uf': {}}
    pistas_vistas = set()
    estaduais = {}

    def adicionar_pista(m, n):
        chave = (m['codigo_ibge'], n.get('url') or n.get('titulo'))
        if chave not in pistas_vistas:
            pistas_vistas.add(chave)
            regionais.append({'ibge': m['codigo_ibge'], 'noticia': n})

    if modo in ('profunda', 'rapida'):
        if modo == 'profunda':
            # Modelos previstos não provam ocorrência; limitar às UFs com canal.
            chuvas, info_chuva = src.chuva([m for m in monitorados if m.get('canal')])
        for uf, estado_nome in config.estados().items():
            info = {'consultas': 0, 'falhas': 0}
            cobertura.setdefault('estadual', {})[uf] = info
            if hasattr(src, 'oficiais_diretas'):
                for n in src.oficiais_diretas(uf):
                    achados = municipios_no_titulo(n['titulo'], uf)
                    for m in achados:
                        adicionar_pista(m, n)
                    if not achados and noticias.tipos_confirmados(n):
                        estaduais[(uf,n.get('url') or n.get('titulo'))] = dict(n,uf=uf)
            for q in fontes.consultas_regionais(estado_nome):
                erros_antes = len(getattr(src, 'erros', []))
                for n in src.noticias(q):
                    achados = municipios_no_titulo(n['titulo'], uf)
                    for m in achados:
                        adicionar_pista(m, n)
                    if not achados and noticias.tipos_confirmados(n):
                        estaduais[(uf,n.get('url') or n.get('titulo'))] = dict(n,uf=uf)
                info['consultas'] += 1
                info['falhas'] += len(getattr(src, 'erros', [])) > erros_antes

    if modo == 'profunda':
        # A varredura estadual sozinha não basta: cada município entra
        # explicitamente em uma consulta, inclusive fora do rodízio do Reel.
        for uf in sorted({m['uf'] for m in monitorados}):
            info = {'municipios': 0, 'lotes': 0, 'falhas': 0}
            cobertura['por_uf'][uf] = info
            for lote, q in fontes.consultas_municipios(monitorados, uf):
                erros_antes = len(getattr(src, 'erros', []))
                noticias_lote = src.noticias(q)
                info['lotes'] += 1
                cobertura['lotes_rss'] += 1
                if len(getattr(src, 'erros', [])) > erros_antes:
                    info['falhas'] += 1
                    cobertura['lotes_com_falha'] += 1
                    continue
                info['municipios'] += len(lote)
                cobertura['municipios_consultados_rss'] += len(lote)
                for n in noticias_lote:
                    texto = config.norm(f"{n.get('titulo', '')} {n.get('trecho', '')}")
                    for municipio in lote:
                        nome_m = config.norm(municipio['nome'])
                        if re.search(rf'(?<![a-z]){re.escape(nome_m)}(?![a-z])', texto):
                            adicionar_pista(municipio, n)

    cand = juntar_candidatos(alertas, chuvas, regionais)
    historico = not isinstance(src, FontesAoVivo)
    backlog = ocorrencias.d.setdefault('fila_investigacao', {}) if not historico else {}
    # Guardar os candidatos com pistas reais ou alertas graves por 24h,
    # não descartar ao atingir o limite. Retomar primeiro os nunca analisados.
    if not historico:
        cutoff = agora.timestamp() - cfg['investigacao']['janela_recuperacao_horas'] * 3600
        for k, item in list(backlog.items()):
            if item['visto'] < cutoff:
                backlog.pop(k)
        for k, c in cand.items():
            if not c['pistas'] and not any(a.get('severidade') in ('Severe','Extreme') for a in c['alertas']):
                continue
            anterior = backlog.get(k, {})
            # Evita reiniciar o relógio de uma notícia velha a cada RSS.
            assinatura = armazem.chave(*sorted(str(e.get('url') or e.get('titulo')) for e in c['pistas']),
                                       *sorted(str(a.get('evento'))+str(a.get('fim')) for a in c['alertas']))
            if assinatura != anterior.get('assinatura'):
                backlog[k] = {'candidato': c, 'visto': agora.timestamp(), 'assinatura': assinatura,
                              'tentativa': 0}
            elif not anterior.get('candidato'):
                backlog[k] = {'candidato': c, 'visto': agora.timestamp(), 'assinatura': assinatura, 'tentativa': 0}
        for k, item in backlog.items():
            if k not in cand:
                cand[k] = item['candidato']
    def ordem(c):
        item = backlog.get(c['ibge'], {})
        # Não repetir matéria já pesquisada a cada quinze minutos;
        # ocorrências novas e fila ainda não inspecionada têm prioridade.
        return (not item.get('tentativa'), pontuar(c), -item.get('tentativa', 0))
    fila = sorted(cand.values(), key=ordem, reverse=True)
    if not historico:
        fila = [c for c in fila if (not backlog.get(c['ibge']) or
                  agora.timestamp() - backlog[c['ibge']].get('tentativa', 0) >= 3600)
                  and (modo != 'rapida' or c['pistas'] or any(a.get('severidade') in ('Severe','Extreme') for a in c['alertas']))]
    if modo == 'leve':
        vistos = ocorrencias.d.setdefault('alertas_vistos', {})
        for k in [k for k, quando in vistos.items() if quando < (agora.timestamp() - 3 * 86400)]:
            vistos.pop(k)

        def chave_alerta(c):
            return '|'.join(sorted(f"{c['ibge']}:{a.get('evento')}:{a.get('fim')}" for a in c['alertas']))
        novos_graves = [c for c in fila if any(a.get('severidade') in ('Severe', 'Extreme') for a in c['alertas'])
                        and chave_alerta(c) not in vistos]
        for c in novos_graves:
            vistos[chave_alerta(c)] = agora.timestamp()     # alerta grave novo: investiga UMA vez
        fila = novos_graves
        cotas.prioridade = bool(fila)
    else:
        cotas.prioridade = any(pontuar(c) >= 40 for c in fila)
    # Cotas pagas continuam limitadas separadamente. Distribuir a investigação
    # entre UFs evita uma ocorrência grande consumir toda a rodada nacional.
    if modo in ('profunda','rapida'):
        por_uf = {}
        for c in fila:
            por_uf.setdefault(c['uf'], []).append(c)
        fila = []
        while any(por_uf.values()):
            cabeceiras = sorted((v[0] for v in por_uf.values() if v), key=ordem, reverse=True)
            for c in cabeceiras:
                fila.append(por_uf[c['uf']].pop(0))
    limite = (cfg['investigacao']['max_aprofundados_por_execucao'] if modo == 'profunda'
              else cfg['investigacao']['max_rapida'] if modo == 'rapida' else 2)
    resultados, edicoes = [], edicoes_dc
    # Triagem gratuita em TODOS os títulos, antes de consumir a cota
    # de aprofundamento. Assim um caso evidente não fica atrás do limite.
    triados = 0
    for c in fila:
        p = noticias.prova(c, c['pistas'], agora) if not historico else None
        if p:
            triados += 1
            _edicao_noticia(c, p, ocorrencias, agora, saida, cfg, edicoes)
    for c in fila[:cfg['investigacao']['max_candidatos_por_execucao']]:
        if len(resultados) >= limite:
            break
        r = investigar(c, src, cotas, cache, agora, gratuito=modo == 'rapida')
        resultados.append(r)
        if c['ibge'] in backlog:
            backlog[c['ibge']]['tentativa'] = agora.timestamp()
        if not r['fatos']:
            continue
        prova = noticias.prova(c, r['evidencias'], agora) if not historico else None
        if prova:
            r['edicao'] = _edicao_noticia(c, prova, ocorrencias, agora, saida, cfg, edicoes)
            continue
        if not c.get('canal'):
            r['edicao'] = {'gerar': False, 'motivo': 'UF monitorada, sem canal liberado'}
            continue
        # A trilha antiga é exclusivamente prévia (não gerar dezenas de
        # vídeos em rodadas rápidas, nem tratar falta de cota como ausência).
        if modo == 'rapida':
            continue
        tipo = roteiro.tipo_principal(r['fatos'])
        oid = armazem.Ocorrencias.id_ocorrencia(c['ibge'], tipo, agora.astimezone(FUSO).date().isoformat())
        r['id'] = oid
        ultima = max((e.get('publicado', '') for e in r['evidencias']), default='') or agora.isoformat()
        anterior = ocorrencias.ativa(oid) or {}
        ocorrencias.atualizar(oid, {'cidade': c['cidade'], 'uf': c['uf'], 'canal': c['canal'], 'tipo': tipo,
                                    'status': r['classificacao']['status'], 'primeira_vez': anterior.get('primeira_vez', agora.isoformat()),
                                    'ultima_evidencia': ultima if 'T' in ultima else agora.isoformat(),
                                    'ultima_execucao': agora.isoformat()})
        fazer, motivo, novos = validacao.decisao_edicao(oid, r['fatos'], r['classificacao'], ocorrencias)
        r['edicao'] = {'gerar': fazer, 'motivo': motivo, 'fatos_novos': sorted(novos)}
        if fazer:
            canal = dict(cfg['canais'][c['canal']], nome=c['canal'])
            rot = roteiro.montar(c, r['fatos'], r['evidencias'], agora, canal)
            arq = saida / 'radar' / oid / 'comunicado.yaml'
            roteiro.gravar(rot, arq)
            r['edicao'].update(id=oid, arquivo=str(arq), canal=c['canal'], duracao_estimada_s=rot['_radar']['duracao_estimada_s'],
                               publicar=False)
            ocorrencias.registrar_pendente(oid, novos, str(arq), agora.isoformat())
            edicoes.append(r['edicao'])

    ocorrencias.encerrar_antigas(agora)
    for k, v in list(ocorrencias.d.get('noticias', {}).items()):
        if v.get('visto',0) < agora.timestamp()-7*86400:
            ocorrencias.d['noticias'].pop(k)
    relatorio = {
        'consultado_em': agora.isoformat(), 'modo_execucao': modo, 'modo_publicacao': config.modo(),
        'municipios_monitorados': len(monitorados),
        'canais': sorted(config.canais_ativos()),
        'alertas_oficiais': len(alertas), 'chuva_prevista': {'gatilhos': len(chuvas), **info_chuva},
        'pistas_regionais': len(regionais), 'candidatos': len(cand),
        'cobertura_rss': cobertura,
        'candidatos_nao_investigados': max(0, len(fila) - len(resultados)),
        'triagem_gratuita': triados, 'fila_persistente': len(backlog),
        'ufs_monitoradas': sorted(config.estados()),
        'pistas_estaduais_sem_municipio': list(estaduais.values()),
        'noticias_confirmadas': [x for x in ocorrencias.d.get('noticias', {}).values() if x.get('visto',0) >= agora.timestamp()-86400],
        'investigados': [_resumo(r) for r in resultados], 'edicoes': edicoes,
        'cotas': cotas.resumo(), 'cache_acertos': cache.acertos,
        'erros_de_fonte': getattr(src, 'erros', []),
        'ocorrencias_em_andamento': ocorrencias.d['ativas'],
        'edicoes_pendentes': sorted(ocorrencias.d.get('pendentes', {})), 'pendencias_resolvidas': pendencias,
    }
    saida.mkdir(parents=True, exist_ok=True)
    (saida / 'radar_regional.json').write_text(json.dumps(relatorio, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    (saida / 'radar_resumo.md').write_text(resumo_md(relatorio), encoding='utf-8')
    cache.salvar(); cotas.salvar(); ocorrencias.salvar()
    return relatorio


def _resumo(r):
    c = r['candidato']
    return {'id': r.get('id'), 'cidade': c['cidade'], 'uf': c['uf'], 'canal': c['canal'], 'motivos': c['motivos'][:5],
            'classificacao': r['classificacao'], 'tavily': r['tavily'], 'llm': r['llm'],
            'fatos': r['fatos'], 'descartadas': r['descartadas'],
            'fatos_descartados_por_falta_de_ancora': r.get('fatos_descartados_por_falta_de_ancora', []),
            'evidencias': [{k: e.get(k) for k in ('titulo', 'veiculo', 'dominio', 'publicado', 'url', 'oficial', 'origem')}
                           for e in r['evidencias']],
            'edicao': r.get('edicao')}


def resumo_md(rel: dict) -> str:
    L = [f"## Radar de ocorrências — {rel['consultado_em'][:16]} ({rel['modo_execucao']}, {rel['modo_publicacao']})",
         f"Municípios monitorados: {rel['municipios_monitorados']} · alertas oficiais: {rel['alertas_oficiais']} · "
         f"gatilhos de chuva prevista: {rel['chuva_prevista'].get('gatilhos', 0)} · candidatos: {rel['candidatos']}",
         f"Tavily: {rel['cotas']['tavily']['usado_mes']}/{rel['cotas']['tavily']['teto_mes']} no mês · "
         f"OpenRouter: {rel['cotas']['openrouter']['usado_dia']}/{rel['cotas']['openrouter']['teto_dia']} hoje · "
         f"acertos de cache: {rel['cache_acertos']}", '']
    cobertura = rel.get('cobertura_rss', {})
    if cobertura.get('estadual'):
        L.append(f"UFs consultadas: {len(cobertura['estadual'])}/27 · confirmação gratuita: {rel.get('triagem_gratuita',0)} · fila persistente: {rel.get('fila_persistente',0)}")
        for uf, dados in cobertura['estadual'].items():
            if dados['falhas']:
                L.append(f"- {uf}: {dados['falhas']} consultas estaduais falharam")
    for n in rel.get('pistas_estaduais_sem_municipio', [])[:80]:
        L.append(f"- PISTA ESTADUAL {n['uf']} (município ainda não validado): {n['titulo']} — {n.get('url','')}")
    for n in rel.get('noticias_confirmadas', []):
        L.append(f"- NOTÍCIA: {n['cidade']}/{n['uf']} — {n['tipo']} — {n['estado']}")
    if rel.get('modo_execucao') == 'profunda':
        L.append(f"RSS municipal: {cobertura.get('municipios_consultados_rss', 0)}/{rel['municipios_monitorados']} municípios; "
                 f"lotes com falha: {cobertura.get('lotes_com_falha', 0)}; "
                 f"candidatos não aprofundados: {rel.get('candidatos_nao_investigados', 0)}")
        for uf, dados in cobertura.get('por_uf', {}).items():
            L.append(f"- {uf}: {dados['municipios']} municípios consultados; {dados['falhas']} lotes com falha")
    for i in rel['investigados']:
        cl = i['classificacao']
        L.append(f"- **{i['cidade']}/{i['uf']}** → `{cl['status']}` (prioridade {cl['prioridade']}; "
                 f"oficiais {cl['fontes_oficiais']}, veículos {len(cl['veiculos_independentes'])}) — "
                 f"edição: {(i.get('edicao') or {}).get('motivo', '—')} · Tavily: {i['tavily']} · IA: {i['llm']}")
    if rel['erros_de_fonte']:
        L += ['', 'Fontes com falha (não significa ausência de ocorrência):']
        L += [f"- {e['fonte']}: {e['erro']}" for e in rel['erros_de_fonte']]
    return '\n'.join(L) + '\n'
