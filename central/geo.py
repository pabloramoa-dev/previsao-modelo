"""Reconhecimento de municípios (catálogo IBGE) e bairros por perfil.

Regras de segurança da localização:
- município homônimo: usa a UF citada; senão, a UF do perfil se houver um só
  candidato nela; senão pergunta o estado (nunca escolhe às cegas);
- nome que é bairro da região do perfil E município de outro lugar
  (ex.: "Belo Horizonte", bairro de Volta Redonda) gera pergunta;
- palavras comuns que também são municípios ("Bonito", "Alegre"...) só valem
  depois de preposição (em/de/para/no/na) ou quando a mensagem é só o nome.
"""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz, process

DADOS = Path(__file__).with_name("dados")

UF_NOMES = {
    "AC": "acre", "AL": "alagoas", "AP": "amapa", "AM": "amazonas", "BA": "bahia",
    "CE": "ceara", "DF": "distrito federal", "ES": "espirito santo", "GO": "goias",
    "MA": "maranhao", "MT": "mato grosso", "MS": "mato grosso do sul",
    "MG": "minas gerais", "PA": "para", "PB": "paraiba", "PR": "parana",
    "PE": "pernambuco", "PI": "piaui", "RJ": "rio de janeiro",
    "RN": "rio grande do norte", "RS": "rio grande do sul", "RO": "rondonia",
    "RR": "roraima", "SC": "santa catarina", "SP": "sao paulo", "SE": "sergipe",
    "TO": "tocantins",
}

# Apelidos e abreviações -> (nome oficial, UF)
APELIDOS = {
    "vr": ("Volta Redonda", "RJ"), "v redonda": ("Volta Redonda", "RJ"),
    "bm": ("Barra Mansa", "RJ"), "b mansa": ("Barra Mansa", "RJ"),
    "bp": ("Barra do Piraí", "RJ"), "barra do pirai": ("Barra do Piraí", "RJ"),
    "rezende": ("Resende", "RJ"), "angra": ("Angra dos Reis", "RJ"),
    "parati": ("Paraty", "RJ"), "valenca rj": ("Valença", "RJ"),
    "bh": ("Belo Horizonte", "MG"), "beaga": ("Belo Horizonte", "MG"),
    "sampa": ("São Paulo", "SP"), "sp capital": ("São Paulo", "SP"),
    "poa": ("Porto Alegre", "RS"), "bsb": ("Brasília", "DF"),
    "rio de janeiro capital": ("Rio de Janeiro", "RJ"), "cidade do rio": ("Rio de Janeiro", "RJ"),
    "floripa": ("Florianópolis", "SC"), "cwb": ("Curitiba", "PR"),
    "ssa": ("Salvador", "BA"), "jf": ("Juiz de Fora", "MG"),
    # pontos de referência (evitam confundir com municípios homônimos)
    "serra das araras": ("Piraí", "RJ"), "serra da araras": ("Piraí", "RJ"),
    "represa do funil": ("Resende", "RJ"), "usina do funil": ("Resende", "RJ"),
    "represa de funil": ("Resende", "RJ"), "penedo": ("Itatiaia", "RJ"),
    "maringa rj": ("Itatiaia", "RJ"), "visconde de maua": ("Resende", "RJ"),
    "conservatoria": ("Valença", "RJ"), "ilha grande": ("Angra dos Reis", "RJ"),
    "trindade paraty": ("Paraty", "RJ"), "lidice": ("Rio Claro", "RJ"),
    # Pernambuco (@previsaope): variações comuns e praias
    "jaboatao": ("Jaboatão dos Guararapes", "PE"), "noronha": ("Fernando de Noronha", "PE"),
    "ilha de noronha": ("Fernando de Noronha", "PE"), "itamaraca": ("Ilha de Itamaracá", "PE"),
    "iguaraci": ("Iguaracy", "PE"), "porto de galinhas": ("Ipojuca", "PE"),
    "maracaipe": ("Ipojuca", "PE"), "praia dos carneiros": ("Tamandaré", "PE"),
    "boa viagem recife": ("Recife", "PE"), "maria farinha": ("Paulista", "PE"),
    "cabo de santo agostinho": ("Cabo de Santo Agostinho", "PE"),
    "sao caitano": ("São Caetano", "PE"), "gloria de goita": ("Glória do Goitá", "PE"),
}

# Municípios cujo nome é palavra comum; exigem preposição ou mensagem isolada.
PALAVRAS_COMUNS = {
    "bonito", "alegre", "feliz", "esperanca", "formosa", "vitoria", "natal",
    "central", "palmas", "cristal", "paraiso", "liberdade", "amparo", "candido",
    "aurora", "bom jesus", "santa cruz", "boa vista", "sao paulo", "rio", "sol",
    "chuva", "agua boa", "mar", "tempo", "frei", "bananal", "pedra", "areia",
    "brejo", "campo", "cruz", "luz", "capela", "lagoa", "serra", "ilha",
    "barra", "porto", "uniao", "progresso", "guarda", "concordia", "triunfo",
    "jardim", "estrela", "vale", "marilia", "olinda", "salto", "piracicaba",
    "carmo", "palmeira", "independencia", "nova", "agua", "doutor", "mesquita",
}

PREPOSICOES = {"em", "de", "do", "da", "para", "pra", "pro", "no", "na", "sobre", "ate"}


def norm(texto: str) -> str:
    plano = unicodedata.normalize("NFKD", str(texto).casefold())
    sem = "".join(c for c in plano if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", sem))


@dataclass(frozen=True)
class Municipio:
    ibge: str
    nome: str
    uf: str
    lat: float
    lon: float
    fuso: str

    @property
    def rotulo(self) -> str:
        return f"{self.nome} ({self.uf})"


@dataclass
class Local:
    municipio: Municipio
    bairro: str | None = None
    coord: tuple[float, float] | None = None  # coordenada própria do bairro/ponto, se houver

    @property
    def rotulo(self) -> str:
        if self.bairro:
            return f"{self.bairro}, {self.municipio.nome} ({self.municipio.uf})"
        return self.municipio.rotulo


@dataclass
class Resultado:
    situacao: str  # "ok" | "ambiguo" | "nenhum"
    local: Local | None = None
    opcoes: list[str] = field(default_factory=list)
    pergunta: str = ""


class Catalogo:
    def __init__(self, caminho: Path | None = None):
        caminho = caminho or DADOS / "municipios.csv"
        self.por_ibge: dict[str, Municipio] = {}
        self.por_nome: dict[str, list[Municipio]] = {}
        with open(caminho, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                m = Municipio(r["ibge"], r["nome"], r["uf"], float(r["lat"]),
                              float(r["lon"]), r["fuso"])
                self.por_ibge[m.ibge] = m
                self.por_nome.setdefault(norm(m.nome), []).append(m)
        self.nomes = list(self.por_nome)
        self.max_tokens = max(len(n.split()) for n in self.nomes)
        self.bairros: dict[str, dict[str, list[str]]] = {}
        # Ambiguidades declaradas por perfil em perfis.json (hoje só @previsaope).
        self.ambiguos: dict[str, dict[str, list[str]]] = {}
        self.apelidos: dict[str, dict[str, list[str]]] = {}
        try:
            perfis = json.loads(Path(__file__).with_name("perfis.json").read_text(encoding="utf-8"))
            for nome, dados in perfis.items():
                if isinstance(dados, dict) and dados.get("ambiguos"):
                    self.ambiguos[nome] = {norm(k): list(v) for k, v in dados["ambiguos"].items()}
                if isinstance(dados, dict) and dados.get("apelidos"):
                    # nome curto -> cidade(s) do estado do perfil; mais de uma vira pergunta
                    tabela = {norm(k): [v] if isinstance(v, str) else list(v)
                              for k, v in dados["apelidos"].items()}
                    self.apelidos[nome] = tabela
                    self.ambiguos.setdefault(nome, {}).update(
                        {k: v for k, v in tabela.items() if len(v) > 1})
        except (OSError, ValueError):
            pass

    def __len__(self) -> int:
        return len(self.por_ibge)

    def carregar_bairros(self, perfil: str, arquivo: Path) -> None:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        indice: dict[str, list[str]] = {}
        nomes: dict[str, str] = {}
        coords: dict[str, tuple[float, float]] = {}
        for ibge, item in dados.items():
            rotulos = [(b, b) for b in item["bairros"]] + list((item.get("aliases") or {}).items())
            for rotulo, bairro in rotulos:
                chave = norm(rotulo)
                if (chave in {"centro"} and not item.get("coords")) or len(chave) < 3:
                    continue
                if ibge not in indice.setdefault(chave, []):
                    indice[chave].append(ibge)
                nomes[chave + "|" + ibge] = bairro
            for bairro, (lat, lon) in (item.get("coords") or {}).items():
                coords[bairro + "|" + ibge] = (float(lat), float(lon))
        self.bairros[perfil] = {"indice": indice, "nomes": nomes, "coords": coords}

    def _local_bairro(self, perfil, mun, bairro) -> Local:
        c = self.bairros.get(perfil, {}).get("coords", {}).get(bairro + "|" + mun.ibge)
        return Local(mun, bairro, c)

    def buscar_nome(self, nome: str, uf: str) -> Municipio | None:
        for m in self.por_nome.get(norm(nome), []):
            if m.uf == uf:
                return m
        return None

    # ------------------------------------------------------------------
    def resolver(self, texto: str, perfil: str | None = None,
                 uf_perfil: str | None = None,
                 ibges_regiao: set[str] | None = None) -> Resultado:
        limpo = norm(re.sub(r"@[\w.]+", " ", texto))
        tokens = limpo.split()
        if not tokens:
            return Resultado("nenhum")
        uf_citada = self._uf_citada(texto, limpo)
        # "Serra es" no canal do ES: a sigla do próprio estado no fim vale como UF.
        if not uf_citada and uf_perfil and len(tokens) > 1 and tokens[-1] == uf_perfil.lower():
            uf_citada = uf_perfil
        # "Bom Jesus do Tocantins" no canal do PA: o nome do outro estado faz parte da cidade.
        if uf_citada and uf_perfil and uf_citada != uf_perfil and any(
                m.uf == uf_perfil and re.search(r"(?<!\S)" + UF_NOMES[uf_citada] + r"$", nome)
                and re.search(r"(?<!\S)" + re.escape(nome) + r"(?!\S)", limpo)
                for nome in self._terminam_em(UF_NOMES[uf_citada]) for m in self.por_nome[nome]) \
                and not re.search(r"[/\-,(]\s*" + uf_citada + r"\)?\s*$", texto.strip()):
            uf_citada = None
        # "Santa Teresa espírito santo": no canal do ES é o estado, não Espírito Santo (RN).
        estado = self._estado_do_perfil(uf_perfil, uf_citada)
        # Cidades que terminam no nome do estado ("Alto Paraná", "Itaguaçu da Bahia") ficam inteiras.
        if estado and uf_citada in {None, uf_perfil} and re.search(r"\S " + estado + r"$", limpo) \
                and not any(" ".join(tokens[i:]) in self.por_nome
                            for i in range(len(tokens) - len(estado.split()))):
            uf_citada = uf_perfil
            tokens = tokens[:-len(estado.split())]
            limpo = " ".join(tokens)
        if estado and limpo == estado:
            return Resultado("nenhum")  # citou só o estado, sem cidade
        so_nome = len(tokens) <= 4

        candidatos: list[tuple[int, int, list[Municipio]]] = []
        # 1) apelidos
        for apelido, (nome, uf) in APELIDOS.items():
            for m in re.finditer(r"(?<![a-z0-9])" + re.escape(apelido) + r"(?![a-z0-9])", limpo):
                mun = self.buscar_nome(nome, uf)
                if mun:
                    ini = len(limpo[:m.start()].split())
                    candidatos.append((ini, ini + len(apelido.split()), [mun]))
        # nomes curtos do próprio estado, salvo se a pessoa citou outro ("Salinas MG")
        apelidos_perfil = self.apelidos.get(perfil or "", {}) if uf_citada in {None, uf_perfil} else {}
        # 2) n-gramas exatos
        for tam in range(min(self.max_tokens, len(tokens)), 0, -1):
            for ini in range(0, len(tokens) - tam + 1):
                frase = " ".join(tokens[ini:ini + tam])
                if frase in UF_NOMES.values() and frase not in self.por_nome:
                    continue
                if frase == estado:
                    continue
                lista = self.por_nome.get(frase)
                curto = apelidos_perfil.get(frase)
                if curto:
                    lista = [self.por_ibge[i] for i in curto]
                if not lista:
                    continue
                if (frase in PALAVRAS_COMUNS or len(frase) <= 3) and not (
                        (ini > 0 and tokens[ini - 1] in PREPOSICOES) or len(tokens) == tam
                        or (uf_citada and len(tokens) <= tam + 2
                            and any(m.uf == uf_citada for m in lista))):
                    continue
                candidatos.append((ini, ini + tam, lista))
        # 3) bairros do perfil
        achados_bairro: list[tuple[int, int, str, list[str]]] = []
        if perfil and perfil in self.bairros:
            idx = self.bairros[perfil]["indice"]
            for tam in range(min(5, len(tokens)), 0, -1):
                for ini in range(0, len(tokens) - tam + 1):
                    frase = " ".join(tokens[ini:ini + tam])
                    if frase in idx and len(frase) > 3:
                        achados_bairro.append((ini, ini + tam, frase, idx[frase]))
        # 4) tolerância a erro de digitação (só se nada exato apareceu)
        if not candidatos and not achados_bairro:
            candidatos.extend(self._aproximado(tokens, estado))

        candidatos = _maiores(candidatos)
        achados_bairro = _maiores_b(achados_bairro)
        # descarta município contido num bairro maior e vice-versa
        if candidatos and achados_bairro:
            candidatos = [c for c in candidatos if not any(
                b[0] <= c[0] and c[1] <= b[1] and (b[1] - b[0]) > (c[1] - c[0])
                for b in achados_bairro)]

        municipios_citados = {m.ibge for _, _, lista in candidatos for m in lista}

        # Bairro + cidade citados juntos: "Centro de Resende", "Retiro VR"
        if achados_bairro:
            ini, fim, chave, ibges = achados_bairro[0]
            nomes = self.bairros[perfil]["nomes"]
            junto = [i for i in ibges if i in municipios_citados]
            if len(junto) == 1:
                mun = self.por_ibge[junto[0]]
                return Resultado("ok", self._local_bairro(perfil, mun, nomes[chave + "|" + mun.ibge]))
            # Conflito bairro x município de outro lugar com o mesmo nome
            mesmo_trecho = [c for c in candidatos if c[0] == ini and c[1] == fim]
            coords_perfil = self.bairros[perfil].get("coords", {})
            curado = len(ibges) == 1 and (nomes[chave + "|" + ibges[0]] + "|" + ibges[0]) in coords_perfil
            if (curado and mesmo_trecho and not [c for c in candidatos if c not in mesmo_trecho]
                    and not (uf_citada and uf_citada != self.por_ibge[ibges[0]].uf)
                    and not any(m.uf == self.por_ibge[ibges[0]].uf for m in mesmo_trecho[0][2])):
                # bairro do cadastro editorial do perfil vence homônimo de outro estado
                mun = self.por_ibge[ibges[0]]
                return Resultado("ok", self._local_bairro(perfil, mun, nomes[chave + "|" + mun.ibge]))
            if mesmo_trecho and not [c for c in candidatos if c not in mesmo_trecho]:
                if uf_citada and any(m.uf == uf_citada for m in mesmo_trecho[0][2]) and \
                        not any(self.por_ibge[i].uf == uf_citada for i in ibges):
                    return self._escolher(mesmo_trecho[0][2], uf_citada, uf_perfil, ibges_regiao)
                # A própria resposta à pergunta decide: "cidade de X" ou "bairro X".
                antes = [w for w in tokens[max(0, ini - 2):ini] if w not in PREPOSICOES]
                if antes and antes[-1] in ("cidade", "municipio"):
                    return self._escolher(mesmo_trecho[0][2], uf_citada, uf_perfil, ibges_regiao)
                if antes and antes[-1] == "bairro" and len(ibges) == 1:
                    mun = self.por_ibge[ibges[0]]
                    return Resultado("ok", self._local_bairro(perfil, mun, nomes[chave + "|" + mun.ibge]))
                opcoes = [f"bairro {nomes[chave + '|' + i]} em {self.por_ibge[i].nome}" for i in ibges]
                opcoes += [f"cidade de {m.rotulo}" for m in mesmo_trecho[0][2]]
                return Resultado("ambiguo", opcoes=opcoes,
                                 pergunta="Você quer dizer " + _lista(opcoes) + "?")
            if not [c for c in candidatos if not (c[0] == ini and c[1] == fim)]:
                if len(ibges) == 1:
                    mun = self.por_ibge[ibges[0]]
                    return Resultado("ok", self._local_bairro(perfil, mun, nomes[chave + "|" + mun.ibge]))
                opcoes = [f"{nomes[chave + '|' + i]} em {self.por_ibge[i].nome}" for i in ibges]
                return Resultado("ambiguo", opcoes=opcoes,
                                 pergunta="Esse bairro existe em mais de uma cidade. Qual delas: "
                                 + _lista([self.por_ibge[i].nome for i in ibges]) + "?")

        if not candidatos:
            return Resultado("nenhum")
        # Mais de um município diferente citado: pergunta qual
        grupos = []
        for _, _, lista in sorted(candidatos, key=lambda c: (c[0], c[1])):
            if lista not in grupos:
                grupos.append(lista)
        if len(grupos) > 1:
            escolhidos = []
            for lista in grupos:
                r = self._escolher(lista, uf_citada, uf_perfil, ibges_regiao)
                if r.situacao == "ok":
                    escolhidos.append(r.local.municipio)
            # "Resende RJ" ou nome do estado coincidente não conta como 2 locais
            escolhidos = list({m.ibge: m for m in escolhidos}.values())
            if len(escolhidos) == 1:
                return Resultado("ok", Local(escolhidos[0]))
            nomes = [m.rotulo for m in escolhidos] or [g[0].nome for g in grupos]
            return Resultado("ambiguo", opcoes=nomes,
                             pergunta="Você citou mais de um lugar. Qual quer consultar: "
                             + _lista(nomes) + "?")
        # Ambiguidades declaradas pelo perfil (perfis.json -> "ambiguos"): o
        # trecho citado é exatamente um nome que serve a mais de um lugar da
        # área do perfil (ex.: "Santa Cruz" em PE) -> pergunta antes de responder.
        amb = self.ambiguos.get(perfil or "", {})
        if amb:
            ini, fim, _ = sorted(candidatos, key=lambda c: (c[0], c[1]))[0]
            chave = " ".join(tokens[ini:fim])
            if chave in amb and (not uf_citada or chave in apelidos_perfil):
                nomes = [self.por_ibge[i].nome for i in amb[chave] if i in self.por_ibge]
                return Resultado("ambiguo", opcoes=nomes,
                                 pergunta="Qual delas você quer consultar: " + _lista(nomes) + "?")
        return self._escolher(grupos[0], uf_citada, uf_perfil, ibges_regiao)

    def _escolher(self, lista, uf_citada, uf_perfil, ibges_regiao) -> Resultado:
        if len(lista) == 1:
            return Resultado("ok", Local(lista[0]))
        if uf_citada:
            achou = [m for m in lista if m.uf == uf_citada]
            if len(achou) == 1:
                return Resultado("ok", Local(achou[0]))
        if ibges_regiao:
            achou = [m for m in lista if m.ibge in ibges_regiao]
            if len(achou) == 1:
                return Resultado("ok", Local(achou[0]))
        if uf_perfil:
            achou = [m for m in lista if m.uf == uf_perfil]
            if len(achou) == 1:
                return Resultado("ok", Local(achou[0]))
        ufs = sorted({m.uf for m in lista})
        opcoes = [f"{lista[0].nome} ({uf})" for uf in ufs]
        return Resultado("ambiguo", opcoes=opcoes,
                         pergunta=f"Existe {lista[0].nome} em mais de um estado. "
                         f"Qual estado? {', '.join(ufs)}.")

    def _estado_do_perfil(self, uf_perfil: str | None, uf_citada: str | None) -> str | None:
        """Nome do estado do perfil, salvo se houver cidade com esse nome no próprio estado."""
        nome = UF_NOMES.get(uf_perfil or "")
        lista = self.por_nome.get(nome or "", [])
        if not nome or any(m.uf == uf_perfil for m in lista):
            return None
        if uf_citada and any(m.uf == uf_citada for m in lista):
            return None  # "Espírito Santo RN": a pessoa quer mesmo a outra cidade
        return nome

    def _terminam_em(self, estado: str) -> list[str]:
        return [n for n in self.nomes if n.endswith(" " + estado)]

    def _uf_citada(self, bruto: str, limpo: str) -> str | None:
        m = re.search(r"(?:[/\-,(]\s*|\b)([A-Z]{2})\)?\s*$|[/\-]\s*([A-Za-z]{2})\b", bruto.strip())
        for grupo in (m.groups() if m else ()):
            if grupo and grupo.upper() in UF_NOMES:
                return grupo.upper()
        for sigla, nome in UF_NOMES.items():
            if re.search(r"(?<![a-z])(?:estado d[eo] |d[eo] |no |na |em )" + nome + r"(?![a-z])", limpo):
                return sigla
        toks = limpo.split()
        if toks and toks[-1].upper() in UF_NOMES and len(toks) > 1 and toks[-1] not in {"to", "pa", "pi", "ma", "go", "se", "es", "al", "am", "ce", "ac"}:
            return toks[-1].upper()
        return None

    def _aproximado(self, tokens, estado):
        achados = []
        if estado:  # sem isto, "santo" de "Espírito Santo" viraria "Santos"
            tokens = re.sub(r"(?<!\S)" + estado + r"(?!\S)", "|", " ".join(tokens)).split()
        for tam in range(min(4, len(tokens)), 0, -1):
            for ini in range(0, len(tokens) - tam + 1):
                frase = " ".join(tokens[ini:ini + tam])
                if len(frase) < 5 or frase in PALAVRAS_COMUNS or frase == estado:
                    continue
                melhor = process.extractOne(frase, self.nomes, scorer=fuzz.ratio,
                                            score_cutoff=88)
                if melhor:
                    nome = melhor[0]
                    if abs(len(nome) - len(frase)) > 3:
                        continue
                    achados.append((ini, ini + tam, self.por_nome[nome]))
        return achados


def _maiores(cands):
    """Remove candidatos contidos em outro maior (Barra do Piraí > Piraí)."""
    saida = []
    for c in cands:
        if any(o[0] <= c[0] and c[1] <= o[1] and (o[1] - o[0]) > (c[1] - c[0]) for o in cands):
            continue
        if c not in saida:
            saida.append(c)
    return saida


def _maiores_b(achados):
    saida = []
    for c in sorted(achados, key=lambda a: (a[0], -(a[1] - a[0]))):
        if any(o[0] <= c[0] and c[1] <= o[1] and (o[1] - o[0]) > (c[1] - c[0]) for o in achados):
            continue
        saida.append(c)
    return saida


def _lista(itens):
    itens = list(itens)
    if len(itens) == 1:
        return itens[0]
    return ", ".join(itens[:-1]) + " ou " + itens[-1]
