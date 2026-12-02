"""Teste de carga local: N pedidos/dia comprimidos + pico simultâneo no webhook."""
import sys, time, tempfile, pathlib, threading, statistics, random, resource
sys.path.insert(0, '.')
from central.tests.test_central import *
from central.monitor import memoria_mb

def rodada(n, pico):
    tmp = pathlib.Path(tempfile.mkdtemp())
    reg = {}
    conta = Conta(handle="previsaosulflu", nome="x", api="instagram", uf="RJ", regiao_ibge={"3304201"},
                  assinatura="a", trava_seguidor=False, ativo=True, bairros="bairros_sulflu.json",
                  access_token="t", app_secret="segredo", verify_token="v", instagram_id="17841400000000001")
    app = create_app(Ajustes(dados=tmp, sal="s", monitor=False, limite_hora_pessoa=99, limite_dia_pessoa=99),
                     {"previsaosulflu": conta}, iniciar_threads=False,
                     cliente_fabrica=lambda c: MetaFalsa(c, reg), sessao_http=SessaoFalsa())
    ctx = app.extensions["central"]
    ctx["mon"].alertas.atualizar_inmet(); ctx["mon"].alertas.atualizar_idap()
    textos = ["Resende", "Vai chover hoje em Volta Redonda?", "Tem alerta em Barra Mansa?", "Aterrado",
              "Qual o acumulado em Piraí amanhã?", "Salvador", "Porto Alegre fim de semana", "obrigado!"]
    lat = []
    def enviar(i):
        corpo = dm(f"m{i}", random.choice(textos), autor=str(1000 + i % 300)) if i % 3 else \
            comentario(f"c{i}", random.choice(textos), autor=str(1000 + i % 300))
        bruto, sig = assinar(corpo)
        t = time.perf_counter()
        r = app.test_client().post("/webhook/previsaosulflu", data=bruto,
                                   headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"})
        lat.append((time.perf_counter() - t) * 1000)
        assert r.status_code == 200
    t0 = time.perf_counter()
    ths = [threading.Thread(target=enviar, args=(i,)) for i in range(pico)]
    [t.start() for t in ths]; [t.join() for t in ths]
    for i in range(pico, n):
        enviar(i)
    t1 = time.perf_counter()
    while ctx["banco"].proximos_eventos(limite=1) or ctx["banco"].proximas_saidas(limite=1):
        rodar(ctx, 1)
    t2 = time.perf_counter()
    with ctx["banco"].conexao() as c:
        ev = dict(c.execute("SELECT status, COUNT(*) FROM eventos GROUP BY status").fetchall())
    print(f"{n:5} pedidos (pico {pico} simultâneos): webhook p50={statistics.median(lat):.1f}ms "
          f"p95={sorted(lat)[int(len(lat)*.95)]:.1f}ms | processamento total {t2-t1:.1f}s "
          f"({(t2-t1)/n*1000:.1f} ms/pedido) | eventos={ev} | RAM processo={memoria_mb()} MB | "
          f"banco={os.path.getsize(ctx['banco'].caminho)/1024:.0f} KB")

import os
for n, pico in ((100, 20), (500, 50), (1000, 100)):
    rodada(n, pico)
print("pico RAM (maxrss):", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB")
