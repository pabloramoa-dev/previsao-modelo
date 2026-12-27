"""Vigia da rede: confere se o Reel do turno saiu em cada canal e chama o resgate.

Por que existe: o agendamento do GitHub chega a atrasar de 3 a 7 horas, e era
dele que o resgate dependia. Este vigia pega carona no disparo externo que o
cron-job.org já faz neste repositório a cada 30 min (event_type "avisos").

O vigia NÃO publica nada. Ele lê o registro público do canal e, se o turno
vigente está sem media_id, envia {"event_type":"resgate"} ao repositório dele.
Quem decide, trava duplicidade e publica continua sendo o resgate do canal.

    python scripts/rede/vigia_resgate.py             # confere e aciona
    python scripts/rede/vigia_resgate.py --simular   # só mostra
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from scripts import resgate_publicacao as R  # noqa: E402

DONO = "pabloramoa-dev"
MANHA, NOITE = "reel_manha.yml", "reel_noite.yml"
RESGATE = "resgate_publicacao.yml"
# adaptador = como o canal registra a publicação; ver scripts/resgate_publicacao.py
CANAIS = {
    "previsao-rs": {},
    "previsao-rj": {},
    "previsao-pr": {"resgate": "resgate_publicacao_pr.yml"},
    "previsaomg": {},
    "previsaobahia": {},
    "previsao-pe": {},
    "previsao-sc": {},
    "previsao-se": {},
    "previsao-es": {},
    "previsao-ce": {},
    # Em pausa de 96 h após conectar o Instagram: antes da data, não há o que cobrar.
    "previsao-pa": {"a_partir_de": "2026-12-30T18:00:00-03:00"},
    "previsao-ma": {"a_partir_de": "2026-12-30T18:00:00-03:00"},
    "previsao-pb": {"a_partir_de": "2026-12-31T18:00:00-03:00"},
    # Amazonas publica às 6h e 18h de Manaus (7h e 19h em Brasília).
    "previsao-am": {"a_partir_de": "2026-12-31T07:00:00-03:00",
                    "vigiar_desde": {"manha": time(7, 20), "noite": time(19, 20)}},
    "previsao-bsb": {"adaptador": "turnos_por_data"},
    "o-tempo-sp": {"adaptador": "arquivo_por_edicao", "manha": "reels.yml", "noite": "reels.yml"},
    "previsao-sul-fluminense": {"adaptador": "registro_formatos",
                                "manha": "juarez.yml", "noite": "card_amanha.yml"},
}
# Começa depois do horário normal (06h/18h) e termina dentro da janela mais
# curta da rede; cada canal ainda aplica a própria janela.
VIGIA = {"manha": (time(6, 20), time(11, 30)), "noite": (time(18, 20), time(22, 40))}
MAX_CHAMADAS = 3   # por canal e turno: depois disso é caso de olhar, não de insistir


def turno_vigiado(agora: datetime) -> str | None:
    hora = agora.astimezone(R.FUSO).time()
    return next((t for t, (ini, fim) in VIGIA.items() if ini <= hora <= fim), None)


def chamadas_no_turno(repo: str, workflow: str, agora: datetime, turno: str) -> int:
    dados = json.loads(R._gh("api", f"repos/{repo}/actions/workflows/{workflow}/runs"
                                    "?event=repository_dispatch&per_page=20"))
    abertura = VIGIA[turno][0]
    n = 0
    for run in dados.get("workflow_runs", []):
        t = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")).astimezone(R.FUSO)
        n += t.date() == agora.date() and t.time() >= abertura
    return n


def acionar(repo: str, evento: str = "resgate") -> None:
    """Usa o token da rede (o mesmo da entrega do radar) só neste disparo."""
    token = os.environ.get("REDE_TOKEN", "")
    if not token:
        raise RuntimeError("RADAR_REDE_TOKEN ausente")
    subprocess.run(["gh", "api", f"repos/{repo}/dispatches", "-f", f"event_type={evento}"],
                   check=True, capture_output=True, text=True, env=dict(os.environ, GH_TOKEN=token))


def conferir(canal: str, cfg: dict, turno: str, agora: datetime, simular: bool) -> tuple[str, bool]:
    """(situação, precisa de atenção)"""
    inicio = cfg.get("a_partir_de")
    if inicio and agora < datetime.fromisoformat(inicio):
        return f"em pausa até {datetime.fromisoformat(inicio):%d/%m %H:%M}", False
    desde = (cfg.get("vigiar_desde") or {}).get(turno)
    if desde and agora.astimezone(R.FUSO).time() < desde:
        return f"ainda não é a hora deste canal (vigia a partir de {desde:%H:%M})", False
    repo = f"{DONO}/{canal}"
    os.environ["ADAPTADOR"] = cfg.get("adaptador", "fila")
    feito = R.publicado_no_canal(repo, turno, agora.date().isoformat())
    if feito:
        return f"publicado `{feito['media_id']}`", False
    if R.em_andamento(repo, cfg.get(turno) or {"manha": MANHA, "noite": NOITE}[turno]):
        return "Reel em produção agora", False
    resgate = cfg.get("resgate", RESGATE)
    if R.em_andamento(repo, resgate):
        return "resgate em andamento", False
    if chamadas_no_turno(repo, resgate, agora, turno) >= MAX_CHAMADAS:
        return f"**SEM publicação** após {MAX_CHAMADAS} resgates: verificar", True
    if simular:
        return "pendente (simulação: resgate não acionado)", False
    acionar(repo)
    return "pendente → resgate acionado", False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--simular", action="store_true")
    ap.add_argument("--turno", choices=("manha", "noite"), help="só com --simular")
    ap.add_argument("--testar-token", action="store_true",
                    help="envia a cada canal um evento que nenhum workflow escuta")
    a = ap.parse_args(argv)
    if a.testar_token:
        falhas = 0
        for canal in CANAIS:
            try:
                acionar(f"{DONO}/{canal}", "vigia_teste")
                print(f"{canal}: acesso ok")
            except (subprocess.CalledProcessError, RuntimeError) as exc:
                falhas += 1
                print(f"::error title={canal}::sem acesso para acionar: {(getattr(exc, 'stderr', '') or str(exc)).strip()[:160]}")
        return 1 if falhas else 0
    agora = datetime.now(tz=R.FUSO)
    turno = (a.turno if a.simular else None) or turno_vigiado(agora)
    if turno is None:
        print(f"{agora:%H:%M}: fora do horário de vigia; nada a conferir.")
        return 0
    linhas, atencao = [], False
    for canal, cfg in CANAIS.items():
        try:
            texto, alerta = conferir(canal, cfg, turno, agora, a.simular)
        except (subprocess.CalledProcessError, RuntimeError, ValueError) as exc:
            detalhe = (getattr(exc, "stderr", "") or str(exc)).strip().splitlines()[-1:]
            texto, alerta = f"erro ao conferir/acionar: {''.join(detalhe)[:160]}", True
        linhas.append(f"| {canal} | {texto} |")
        atencao |= alerta
        if alerta:
            print(f"::error title={canal}::{texto}")
    R.resumo(f"### Vigia do turno {turno} — {agora:%d/%m %H:%M}\n\n| canal | situação |\n|---|---|\n" + "\n".join(linhas))
    return 1 if atencao else 0


if __name__ == "__main__":
    sys.exit(main())
