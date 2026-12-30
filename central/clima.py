"""Previsão por município com cache compartilhado e fonte de reserva.

Ordem: Open-Meteo (tem probabilidade de chuva e rajadas) -> MET Norway
(reserva; não tem probabilidade nem rajadas no endpoint compact). Se as duas
falharem, usa cache vencido de até 6 h informando a hora real dos dados; nunca
inventa número.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
MET_NO = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
TTL = 30 * 60
TTL_EMERGENCIA = 6 * 3600


class FonteIndisponivel(Exception):
    pass


class Clima:
    def __init__(self, banco, user_agent: str | None = None, sessao=None):
        self.banco = banco
        self.ua = user_agent or os.getenv("MET_USER_AGENT") or \
            "previsao-central/1.0 github.com/pabloramoa-dev/previsao-modelo"
        self.http = sessao or requests.Session()
        self._travas = [threading.Lock() for _ in range(16)]
        self._bloqueio_open_meteo = 0.0

    def previsao(self, municipio, coord=None) -> dict:
        if coord:
            from dataclasses import replace
            municipio = replace(municipio, lat=coord[0], lon=coord[1])
            chave = f"prev:{municipio.ibge}:{coord[0]:.3f},{coord[1]:.3f}"
        else:
            chave = f"prev:{municipio.ibge}"
        with self._travas[hash(chave) % 16]:
            achado = self.banco.cache_ler(chave)
            if achado:
                return achado[0]
            erros = []
            for nome, func in (("open-meteo", self._open_meteo), ("met-norway", self._met_no)):
                if nome == "open-meteo" and time.time() < self._bloqueio_open_meteo:
                    erros.append("open-meteo: em pausa após 429")
                    continue
                try:
                    dados = func(municipio)
                    self.banco.fonte(nome, True)
                    self.banco.cache_gravar(chave, dados, TTL)
                    return dados
                except Exception as exc:  # noqa: BLE001 - registrar e tentar a próxima
                    self.banco.fonte(nome, False, type(exc).__name__ + ": " + str(exc)[:120])
                    erros.append(f"{nome}: {type(exc).__name__}")
            velho = self.banco.cache_ler(chave, aceitar_vencido=True)
            if velho and time.time() - velho[1] < TTL_EMERGENCIA:
                dados = dict(velho[0])
                dados["dados_antigos"] = True
                return dados
            raise FonteIndisponivel("; ".join(erros))

    # ------------------------------------------------------------------
    def _open_meteo(self, m) -> dict:
        r = self.http.get(OPEN_METEO, params={
            "latitude": m.lat, "longitude": m.lon, "timezone": m.fuso, "forecast_days": 7,
            "hourly": "temperature_2m,precipitation_probability,precipitation,"
                      "wind_speed_10m,wind_gusts_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,apparent_temperature_max,precipitation_sum,"
                     "precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max,"
                     "weather_code,uv_index_max",
            "wind_speed_unit": "kmh"}, timeout=12)
        if r.status_code == 429:
            self._bloqueio_open_meteo = time.time() + 600
        r.raise_for_status()
        j = r.json()
        h, d = j["hourly"], j["daily"]
        horas = [dict(t=t, temp=h["temperature_2m"][i], prob=h["precipitation_probability"][i],
                      mm=h["precipitation"][i], vento=h["wind_speed_10m"][i],
                      rajada=h["wind_gusts_10m"][i], cod=h["weather_code"][i])
                 for i, t in enumerate(h["time"])]
        dias = {}
        for i, dia in enumerate(d["time"]):
            dias[dia] = dict(tmin=d["temperature_2m_min"][i], tmax=d["temperature_2m_max"][i],
                             mm=d["precipitation_sum"][i], prob=d["precipitation_probability_max"][i],
                             vento=d["wind_speed_10m_max"][i], rajada=d["wind_gusts_10m_max"][i],
                             sens=(d.get("apparent_temperature_max") or [None] * 99)[i],
                             cod=d["weather_code"][i], uv=d.get("uv_index_max", [None] * 99)[i])
        return dict(fonte="Open-Meteo", licenca="CC BY 4.0", fuso=m.fuso,
                    atualizado=datetime.now(ZoneInfo(m.fuso)).isoformat(timespec="minutes"),
                    dias=dias, horas=horas)

    def _met_no(self, m) -> dict:
        r = self.http.get(MET_NO, params={"lat": round(m.lat, 4), "lon": round(m.lon, 4)},
                          headers={"User-Agent": self.ua}, timeout=12)
        r.raise_for_status()
        j = r.json()
        fuso = ZoneInfo(m.fuso)
        horas, dias = [], {}
        for p in j["properties"]["timeseries"]:
            t = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(fuso)
            det = p["data"]["instant"]["details"]
            um = p["data"].get("next_1_hours") or {}
            seis = p["data"].get("next_6_hours") or {}
            mm = (um.get("details") or {}).get("precipitation_amount")
            item = dict(t=t.strftime("%Y-%m-%dT%H:%M"), temp=det.get("air_temperature"), prob=None,
                        mm=mm, vento=round((det.get("wind_speed") or 0) * 3.6, 1), rajada=None,
                        cod=None, mm6=(seis.get("details") or {}).get("precipitation_amount"))
            horas.append(item)
        for item in horas:
            dia = item["t"][:10]
            x = dias.setdefault(dia, dict(temps=[], mm=0.0, vento=0.0, tem_hora=0))
            if item["temp"] is not None:
                x["temps"].append(item["temp"])
            if item["mm"] is not None:
                x["mm"] += item["mm"]
                x["tem_hora"] += 1
            x["vento"] = max(x["vento"], item["vento"] or 0)
        saida = {}
        for dia, x in dias.items():
            if len(x["temps"]) < 4:
                continue
            saida[dia] = dict(tmin=min(x["temps"]), tmax=max(x["temps"]),
                              mm=round(x["mm"], 1) if x["tem_hora"] >= 12 else None,
                              prob=None, vento=x["vento"], rajada=None, cod=None, uv=None)
        return dict(fonte="MET Norway", licenca="CC BY 4.0", fuso=m.fuso,
                    atualizado=datetime.now(fuso).isoformat(timespec="minutes"),
                    dias=saida, horas=horas)


def horas_do_dia(prev: dict, dia: str, a_partir: datetime | None = None):
    horas = [h for h in prev["horas"] if h["t"][:10] == dia]
    if a_partir is not None:
        corte = a_partir.strftime("%Y-%m-%dT%H:00")
        horas = [h for h in horas if h["t"] >= corte]
    return horas


def ceu_do_dia(d: dict, horas: list[dict]) -> int | None:
    """Código do tempo que representa o dia. O código diário das fontes é o mais severo
    de uma hora só: "neblina" num dia de 38° ou "garoa" com 5% de chance confundiam."""
    cod = d.get("cod")
    claras = [h["cod"] for h in horas if h.get("cod") is not None and 7 <= int(h["t"][11:13]) <= 18]
    seco = (d.get("prob") or 0) < 30 and (d.get("mm") or 0) < 0.5
    if claras and (cod in {45, 48} or (cod is not None and cod >= 51 and seco)):
        secos = [c for c in claras if c < 45] or ([] if cod >= 51 else claras)
        if secos:
            return max(sorted(set(secos)), key=secos.count)
        return None
    return cod


def janela_chuva(horas) -> str | None:
    """Faixa de horas com maior chance de chuva (prob >= 40% ou mm >= 0,5)."""
    marcadas = [h for h in horas if (h.get("prob") or 0) >= 40 or (h.get("mm") or 0) >= 0.5]
    if not marcadas:
        return None
    pico = max(marcadas, key=lambda h: ((h.get("prob") or 0), h.get("mm") or 0))
    idx = horas.index(pico)
    ini = fim = idx
    while ini > 0 and horas[ini - 1] in marcadas:
        ini -= 1
    while fim < len(horas) - 1 and horas[fim + 1] in marcadas:
        fim += 1
    h0 = int(horas[ini]["t"][11:13])
    h1 = int(horas[fim]["t"][11:13]) + 1
    if ini == 0 and fim == len(horas) - 1 and len(horas) >= 20:
        return "ao longo de todo o dia"
    if h1 >= 24:
        return f"a partir das {h0}h até a meia-noite" if h0 else "até a meia-noite"
    return f"entre {h0}h e {h1}h"


DESCRICAO_WMO = {0: "céu limpo", 1: "poucas nuvens", 2: "parcialmente nublado", 3: "nublado",
                 45: "neblina", 48: "neblina", 51: "garoa fraca", 53: "garoa", 55: "garoa forte",
                 61: "chuva fraca", 63: "chuva moderada", 65: "chuva forte", 80: "pancadas fracas",
                 81: "pancadas de chuva", 82: "pancadas fortes", 95: "trovoadas",
                 96: "trovoadas com granizo", 99: "trovoadas com granizo"}


def amanha(data_iso: str) -> str:
    d = datetime.fromisoformat(data_iso) + timedelta(days=1)
    return d.strftime("%Y-%m-%d")
