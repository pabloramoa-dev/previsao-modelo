"""Publica no Instagram de UM canal a edição extraordinária feita pelo radar.

Roda no repositório do canal (workflow publicar_radar.yml), com os secrets do
próprio canal (IG_USER_ID, IG_ACCESS_TOKEN). O vídeo vem de um Release
público do previsao-modelo; nenhum outro endereço é aceito.

Travas:
- a conta do token tem de ser exatamente o @ do canal pedido;
- sem --publicar é só conferência (dry-run): nada é criado na Meta;
- se um post recente tem a mesma legenda, não repete; fatos novos podem sair.

    python publicar.py --video-url URL --legenda LEGENDA.txt --handle previsaosulflu [--capa-url URL] [--publicar]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ORIGEM = '/pabloramoa-dev/previsao-modelo/releases/download/'


def _req(url: str, dados: dict | None = None) -> dict:
    corpo = urlencode(dados).encode() if dados is not None else None
    try:
        with urlopen(Request(url, data=corpo, method='POST' if corpo else 'GET'), timeout=60) as r:
            return json.loads(r.read() or b'{}')
    except HTTPError as e:   # mostra o erro da Meta sem o token (vai no corpo, não na URL de erro)
        raise RuntimeError(f'Meta HTTP {e.code}: {e.read().decode("utf-8", "replace")[:600]}') from None


def url_permitida(url: str) -> bool:
    u = urlparse(url)
    return (u.scheme == 'https' and u.netloc == 'github.com' and u.path.startswith(ORIGEM)
            and not u.query and not u.fragment)


def titulo(legenda: str) -> str:
    return next((l.strip() for l in legenda.splitlines() if l.strip()), '')[:120]


def aviso_oficial_avulso(legenda: str, video_url: str) -> bool:
    """Identifica avisos preventivos do radar, não notícias de fatos confirmados."""
    primeiro = titulo(legenda).casefold()
    caminho = urlparse(video_url).path.casefold()
    return ("aviso oficial da defesa civil" in primeiro
            or ("cemaden" in primeiro and ("aviso preventivo" in primeiro or "aviso de risco" in primeiro))
            or "/releases/download/radar-dc-" in caminho
            or "/releases/download/radar-cemaden-" in caminho
            or "/releases/download/radar-3d-cemaden-" in caminho)


def radar_liberado() -> bool:
    """Só True com `modo: publicacao` no radar.yml; na dúvida, não publica."""
    try:
        texto = (Path(__file__).resolve().parents[1] / 'radar.yml').read_text(encoding='utf-8')
    except OSError:
        return False
    return bool(re.search(r'(?m)^modo:\s*publicacao\b', texto))


def simepar_pr_liberado(handle: str, video_url: str, legenda: str) -> bool:
    """Exceção estreita: apenas saída do monitor primário PR."""
    try:
        cfg=(Path(__file__).resolve().parents[1]/'radar.yml').read_text(encoding='utf-8')
    except OSError:
        return False
    if not re.search(r'(?m)^publicacao_simepar_pr:\s*true\s*$',cfg): return False
    if handle.lstrip('@').casefold()!='previsaopr' or not url_permitida(video_url): return False
    if not re.fullmatch(r'/pabloramoa-dev/previsao-modelo/releases/download/radar-41\d{5}-simepar_(?:tornado|downburst|granizo|vendaval)-\d{4}-\d{2}-\d{2}-\d+/REEL\.mp4',urlparse(video_url).path):
        return False
    return ('CONFIRMADO PELO SIMEPAR' in titulo(legenda)
            and bool(re.search(r'https://www\.simepar\.br/simepar/post/\d+\b',legenda))
            and '@previsaopr' in legenda.casefold())

def sul_oficial_liberado(handle: str, video_url: str, legenda: str) -> bool:
    try:
        cfg=(Path(__file__).resolve().parents[1]/'radar.yml').read_text(encoding='utf-8')
    except OSError:
        return False
    if not re.search(r'(?m)^publicacao_oficial_sul:\s*true\s*$',cfg) or not url_permitida(video_url):return False
    h=handle.lstrip('@').casefold()
    if h not in ('previsaors','previsaosc'):return False
    uf=h[-2:];prefix='43' if uf=='rs' else '42'
    if not re.fullmatch(r'/pabloramoa-dev/previsao-modelo/releases/download/radar-'+prefix+r'\d{5}-oficial'+uf+r'_(?:tornado|downburst|granizo|vendaval)-\d{4}-\d{2}-\d{2}-\d+/REEL\.mp4',urlparse(video_url).path):return False
    hosts=(r'(?:www\.|www3\.)?defesacivil\.rs\.gov\.br' if uf=='rs' else r'(?:www\.)?defesacivil\.sc\.gov\.br')
    return 'CONFIRMADO PELA DEFESA CIVIL' in titulo(legenda) and bool(re.search(r'https://'+hosts+r'/[a-z0-9/-]+',legenda)) and '@'+h in legenda.casefold()

def noticia_confirmada_liberada(handle: str, video_url: str, legenda: str) -> bool:
    """Apenas saída da nova trilha, nunca alerta preventivo ou vídeo legado."""
    try:
        cfg = (Path(__file__).resolve().parents[1] / 'radar.yml').read_text(encoding='utf-8')
    except OSError:
        return False
    if not re.search(r'(?m)^publicacao_noticias_confirmadas:\s*true\s*$', cfg):
        return False
    if not url_permitida(video_url) or aviso_oficial_avulso(legenda, video_url):
        return False
    if not re.fullmatch(r'/pabloramoa-dev/previsao-modelo/releases/download/radar-\d{7}-noticia_(?:alagamento|vendaval|granizo|deslizamento|interdicao|energia|agua|cancelamento|calor_observado|nivel_rio|temporal)-\d{4}-\d{2}-\d{2}-\d+/REEL\.mp4', urlparse(video_url).path):
        return False
    h = handle.lstrip('@').casefold()
    return ('NOTÍCIA CONFIRMADA:' in titulo(legenda)
            and 'Fontes consultadas:' in legenda and bool(re.search(r'https://[^\s]+', legenda))
            and '@'+h in legenda.casefold())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--video-url', required=True)
    ap.add_argument('--legenda', required=True)
    ap.add_argument('--handle', required=True)
    ap.add_argument('--capa-url', default='')
    ap.add_argument('--publicar', action='store_true')
    a = ap.parse_args()

    texto = Path(a.legenda).read_text(encoding='utf-8')
    noticia = noticia_confirmada_liberada(a.handle, a.video_url, texto)
    sul = sul_oficial_liberado(a.handle,a.video_url,texto)
    pr = simepar_pr_liberado(a.handle,a.video_url,texto)
    if a.publicar and not (noticia or sul or pr or radar_liberado()):
        sys.exit('SUSPENSO: radar legado em simulação; só diagnósticos oficiais e notícias validadas.')
    if a.handle.lstrip('@').casefold() in {'previsaorj','previsaosulflu','previsaors'} and not (noticia or sul):
        if a.publicar:
            sys.exit('BLOQUEADO: apenas notícias validadas ou diagnóstico oficial autorizado.')
        print('Prévia ignorada: avisos avulsos bloqueados.')
        return

    if not url_permitida(a.video_url) or (a.capa_url and not url_permitida(a.capa_url)):
        sys.exit('BLOQUEADO: vídeo/capa só de Release público do previsao-modelo')
    legenda = open(a.legenda, encoding='utf-8').read().strip()[:2200]
    if aviso_oficial_avulso(legenda, a.video_url):
        msg = 'AVISO AVULSO BLOQUEADO: somente o resumo consolidado diário às 14h pode publicar avisos oficiais.'
        if a.publicar:
            sys.exit(msg)  # não permite que um workflow antigo grave recibo falso
        print(msg + ' Prévia mantida; nenhuma chamada à Meta.')
        return
    legenda = re.sub(r'(?<!\w)#[\w]+', '', legenda).strip()
    handle = a.handle.lstrip('@').casefold()
    if f'@{handle}' not in legenda.casefold():
        sys.exit(f'BLOQUEADO: a legenda não marca @{handle}')

    user = os.environ.get('IG_USER_ID', '').strip()
    token = os.environ.get('IG_ACCESS_TOKEN', '').strip()
    if not user or not token:
        sys.exit('IG_USER_ID/IG_ACCESS_TOKEN ausentes')
    host = 'graph.facebook.com' if token.startswith('EAA') else 'graph.instagram.com'
    base = f"https://{host}/{os.environ.get('META_GRAPH_VERSION') or 'v26.0'}"

    conta = _req(f'{base}/{user}?' + urlencode({'fields': 'id,username', 'access_token': token}))
    if (conta.get('username') or '').casefold() != handle:
        sys.exit(f"BLOQUEADO: token é de @{conta.get('username')}, pedido @{handle}")
    print('destino conferido: @' + handle)

    recentes = _req(f'{base}/{user}/media?' + urlencode({'fields': 'id,caption,permalink', 'limit': 100, 'access_token': token}))
    def normalizar(texto):
        return ' '.join((texto or '').split())
    duplicada = next((m for m in recentes.get('data', []) if normalizar(m.get('caption')) == normalizar(legenda)), None)
    if duplicada:
        mid = str(duplicada.get('id',''))
        if not mid.isdigit():
            sys.exit('Legenda duplicada sem ID Meta verificável')
        print('DUPLICADA media_id=' + mid)
        return

    print('legenda:\n' + legenda)
    if not a.publicar:
        print('CONFERÊNCIA (dry-run): nada foi publicado')
        return

    dados = {'media_type': 'REELS', 'video_url': a.video_url, 'caption': legenda,
             'share_to_feed': 'true', 'is_ai_generated': 'true', 'access_token': token}
    if a.capa_url:
        dados['cover_url'] = a.capa_url
    cid = _req(f'{base}/{user}/media', dados)['id']
    for _ in range(60):
        time.sleep(10)
        st = _req(f'{base}/{cid}?' + urlencode({'fields': 'status_code', 'access_token': token})).get('status_code')
        if st == 'FINISHED':
            break
        if st == 'ERROR':
            sys.exit('Meta recusou o vídeo (status ERROR)')
    else:
        sys.exit('vídeo não ficou pronto na Meta em 10 min')
    mid = _req(f'{base}/{user}/media_publish', {'creation_id': cid, 'access_token': token})['id']
    # O ID retornado pelo POST não basta: confirmar que é uma mídia legível
    # e pertence ao destino (legenda). Nunca criar recibo em caso de falha.
    if not str(mid).isdigit():
        sys.exit('Meta não retornou ID válido')
    for _ in range(5):
        try:
            m = _req(f'{base}/{mid}?' + urlencode({'fields':'id,caption,permalink','access_token':token}))
            if str(m.get('id')) == str(mid) and normalizar(m.get('caption')) == normalizar(legenda):
                print('PUBLICADO media_id=' + str(mid))
                return
        except RuntimeError:
            pass
        time.sleep(10)
    sys.exit('Publicação sem confirmação de leitura Meta; conferir antes de repetir')


if __name__ == '__main__':
    main()
