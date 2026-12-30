"""Reconhecimento de municípios (catálogo IBGE) e bairros por perfil.

Regra principal: quem comenta num perfil estadual está falando do estado dele.
- a pessoa só sai do estado do perfil se citar outra UF ("Valença BA") ou se a
  mensagem for só o nome de um lugar que não existe no estado ("Juiz de Fora");
- cidade ou bairro do estado vence homônimo de fora; "Maricá, Rio de Janeiro" é
  Maricá, porque ali o Rio é o estado;
- nome curto procura primeiro as cidades do estado ("São Pedro" -> São Pedro da
  Aldeia); só há pergunta quando sobram dois lugares possíveis no estado;
- capital de outro estado que também é bairro da região ("Belo Horizonte", bairro
  de Volta Redonda) continua gerando pergunta;
- erro de digitação só é corrigido para lugar do estado e quando a mensagem é
  praticamente só o nome ("mantenha" não vira Mantena, "odeio" não vira Rodeio);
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
    # desabafos comuns nos comentários
    "socorro", "picos", "mata", "vera", "placas", "descanso", "estacao", "graca",
    "batalha", "combinado", "ventania", "barro", "saudades", "areal", "natividade",
    "sumidouro", "macuco", "mendes", "cordeiro", "conceicao", "generoso", "anta",
    "sombrio", "planalto", "floresta", "cachoeira", "jesus", "penha", "tigre", "bora", "sao pedro",
}

# Bairros cujo nome é palavra comum: no meio de uma frase só valem com "bairro"
# antes ou com a cidade/estado citados junto.
BAIRROS_COMUNS = {
    "saude", "gloria", "paciencia", "piedade", "mare", "encantado", "colegio", "vila",
    "tanque", "barca", "barcas", "rocha", "caju", "lagoa", "ilha", "centro", "pontal",
    "cosmos", "anil", "recanto do sol", "liberdade", "alegria", "paraiso", "saudade",
    "conforto", "retiro", "independencia", "represa", "comercial", "elite", "roma",
    "falcao", "pombal", "quimica", "carvao", "cantao", "roseira", "cabral", "bom jesus",
    "sao pedro", "sao jose", "sao joao", "santa maria", "santo antonio", "santa barbara",
    "bonfim", "frade", "belem", "assuncao", "formoso", "monumento", "colorado", "marinas",
    "esplanada", "varginha", "pantanal", "chale", "chalet", "sessenta", "mangueira",
    "nova esperanca", "jardim esperanca", "boa sorte", "boa vista", "manejo", "santa clara",
    "nossa senhora aparecida", "santa rita", "sao judas tadeu", "sao sebastiao", "barreto",
    "abelhas", "barbara", "balneario", "posse", "rocio", "austin", "inga",
}

# Palavras que cercam o nome do lugar sem mudar o pedido.
ENCHIMENTO = set("""a o as os e ou em no na nos nas de do da dos das para pra pro pras por ate
sobre com amanha amanhan hoje agora depois previsao previsoes tempo clima temperatura graus
favor porfavor pf pfv pfvr plis bairro cidade municipio estado regiao interior distrito aqui la
bom boa dia dias tarde noite manha oi ola oie quero queria gostaria saber qual quais como sera
fica vai estar esta ta tem me fala fale diga manda mande por meu minha moro sou zona norte sul
leste oeste sudoeste segunda terca quarta quinta sexta sabado domingo feira semana fim final
proxima proximo essa esse nessa nesse rj zn zo zs chuva calor maxima minima gente voces vcs vc
reveillon virada ano novo obrigado obrigada tb tbm tambem que""".split())

# Palavras soltas que nunca devem virar cidade por semelhança ou por pedaço do nome.
NUNCA_LUGAR = set("""jesus deus senhor senhora gracas socorro luz sol mar paz amor fogo inferno
sarney odeio verao matar mantenha ventania caraio bebedouro moreno assar novo nova velho velha
grande pequeno verde branco branca preto preta negro negra alto alta baixo baixa bom boa bela belo
alegre feliz triste santo santa sao rio lagoa serra campo porto barro agua pedra monte ponte vale
morro mata milagres esperanca liberdade paraiso cruz jose joao maria pedro paulo antonio francisco
sebastiao domingos miguel central dentro fora cima meio todos misericordia vitoria natal aurora
mundo povo casa capela gloria piedade saude""".split())

CAPITAIS = {"rio branco", "maceio", "macapa", "manaus", "salvador", "fortaleza", "brasilia",
            "vitoria", "goiania", "sao luis", "cuiaba", "campo grande", "belo horizonte", "belem",
            "joao pessoa", "curitiba", "recife", "teresina", "rio de janeiro", "natal",
            "porto alegre", "porto velho", "boa vista", "florianopolis", "sao paulo", "aracaju",
            "palmas"}

PEDE_PREVISAO = re.compile(
    r"\b(previsao|temperatura|alerta|aviso|chover|chove|chuva|tempo|clima|vento|granizo|"
    r"como (?:vai|sera|fica|esta|ta)|quantos graus|vai fazer)\b")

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
    situacao: str  # "ok" | "ambiguo" | "nenhum" | "varios"
    local: Local | None = None
    opcoes: list[str] = field(default_factory=list)
    pergunta: str = ""
    dica: str = ""  # como pedir o homônimo que não foi o escolhido
    locais: list[Local] = field(default_factory=list)  # situacao "varios": até 3 lugares do estado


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
        self.cidade_vence: set[str] = set()  # perfis em que a cidade ganha do bairro homônimo
        try:
            perfis = json.loads(Path(__file__).with_name("perfis.json").read_text(encoding="utf-8"))
            for nome, dados in perfis.items():
                if isinstance(dados, dict) and dados.get("cidade_vence_bairro"):
                    self.cidade_vence.add(nome)
                if isinstance(dados, dict) and dados.get("ambiguos"):
                    self.ambiguos[nome] = {norm(k): list(v) for k, v in dados["ambiguos"].items()}
                if isinstance(dados, dict) and dados.get("apelidos"):
                    # nome curto -> cidade(s) do estado do perfil; mais de uma vira pergunta
                    tabela = {norm(k): [v] if isinstance(v, str) else list(v)
                              for k, v in dados["apelidos"].items()}
                    self.apelidos[nome] = tabela
                    duplos = {k: v for k, v in tabela.items() if len(v) > 1}
                    if duplos:
                        self.ambiguos.setdefault(nome, {}).update(duplos)
        except (OSError, ValueError):
            pass

    def __len__(self) -> int:
        return len(self.por_ibge)

    def carregar_bairros(self, perfil: str, arquivo: Path) -> None:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        indice: dict[str, list[str]] = {}
        nomes: dict[str, str] = {}
        coords: dict[str, tuple[float, float]] = {}
        # Regiões ("Zona Oeste", "Região dos Lagos"): respondidas por um ponto de referência.
        regioes = {}
        for nome, r in (dados.pop("_regioes", None) or {}).items():
            coords[r["rotulo"] + "|" + r["ibge"]] = tuple(r["coord"])
            for chave in [nome, *r.get("aliases", [])]:
                regioes[norm(chave)] = (r["ibge"], r["rotulo"])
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
        self.bairros[perfil] = {"indice": indice, "nomes": nomes, "coords": coords,
                                "regioes": regioes}

    def somar_bairros_do_estado(self, perfil: str, arquivo: Path) -> None:
        """Bairros de fora da região (ex.: Rio capital no Sul Flu): só entram os nomes que
        a região ainda não usa, para nunca passar na frente de um bairro local."""
        regional = self.bairros[perfil]
        self.carregar_bairros("_extra", arquivo)
        extra = self.bairros.pop("_extra")
        for chave, ibges in extra["indice"].items():
            if chave in regional["indice"] or chave in {"barra", "ilha", "vila", "penha", "barcas", "barca"}:
                continue
            regional["indice"][chave] = ibges
            for i in ibges:
                regional["nomes"][chave + "|" + i] = extra["nomes"][chave + "|" + i]
        regional["coords"] = {**extra["coords"], **regional["coords"]}
        regional["regioes"] = {**extra["regioes"], **regional["regioes"]}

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
        texto = re.sub(r"@[\w.]+", " ", texto)
        # "Mesquita R.J" -> "Mesquita RJ"
        texto = re.sub(r"(?<!\w)([A-Za-z])\.\s?([A-Za-z])(?!\w)\.?", lambda m: (m[1] + m[2])
                       if (m[1] + m[2]).upper() in UF_NOMES else m[0], texto)
        limpo = norm(texto)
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
        nucleo = [i for i, t in enumerate(tokens) if t not in ENCHIMENTO
                  and t.upper() not in UF_NOMES and not re.fullmatch(r"k{2,}|(?:ha){2,}h?|(?:rs){1,}", t)
                  and not (t.isdigit() and len(t) < 5)]

        def sozinho(ini, fim, sobra=0):
            """O trecho é praticamente a mensagem inteira (fora palavras de enchimento)."""
            return len([i for i in nucleo if not ini <= i < fim]) <= sobra

        fora = bool(uf_citada and uf_perfil and uf_citada != uf_perfil)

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
                        (ini > 0 and tokens[ini - 1] in PREPOSICOES and (
                            # "queda de luz", "comida de graça": só com "em/para" ou frase curta
                            tokens[ini - 1] in {"em", "para", "pra"} or sozinho(ini, ini + tam, 3)) and not (
                            frase == "natal" and tokens[ini - 1] in {"no", "de", "do"}))
                        or sozinho(ini, ini + tam)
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
                    if frase in idx and len(frase) > 3 and (
                            frase not in BAIRROS_COMUNS or sozinho(ini, ini + tam, 1)
                            or tokens[max(0, ini - 1)] == "bairro" or uf_citada
                            or any(self.por_ibge[i].ibge in {m.ibge for _, _, l in candidatos for m in l}
                                   for i in idx[frase])):
                        achados_bairro.append((ini, ini + tam, frase, idx[frase]))
        candidatos = _maiores(candidatos)
        achados_bairro = _maiores_b(achados_bairro)
        # "Rua Barão de Mesquita" é endereço, não a cidade
        candidatos = [c for c in candidatos if not (
            set(tokens[max(0, c[0] - 3):c[0]]) & {"rua", "avenida", "av", "estrada", "rodovia"})]
        if uf_perfil:
            r = self._priorizar_estado(tokens, limpo, nucleo, sozinho, candidatos, achados_bairro,
                                       uf_citada, uf_perfil, fora, perfil, ibges_regiao)
            if isinstance(r, Resultado):
                return r
            candidatos, achados_bairro = r
        elif not candidatos and not achados_bairro:
            # sem perfil não há estado de casa: vale a tolerância geral
            candidatos = _maiores(self._aproximado(tokens, estado))
        # descarta município contido num bairro maior e vice-versa
        if candidatos and achados_bairro:
            candidatos = [c for c in candidatos if not any(
                b[0] <= c[0] and c[1] <= b[1] and (b[1] - b[0]) > (c[1] - c[0])
                for b in achados_bairro)]

        municipios_citados = {m.ibge for _, _, lista in candidatos for m in lista}

        # Bairro + cidade citados juntos: "Centro de Resende", "Retiro VR"
        if achados_bairro:
            achados_bairro.sort(key=lambda b: not any(i in municipios_citados for i in b[3]))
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
                do_estado = [m for m in mesmo_trecho[0][2] if m.uf == uf_perfil]
                if perfil in self.cidade_vence and len(do_estado) == 1 and len(mesmo_trecho[0][2]) == 1:
                    b, c0 = nomes[chave + "|" + ibges[0]], self.por_ibge[ibges[0]].nome
                    return Resultado("ok", Local(do_estado[0]),
                                     dica=f"Se era o bairro {b}, em {c0}, escreva \"{b}, {c0}\".")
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
            if uf_perfil and escolhidos and all(m.uf == uf_perfil for m in escolhidos):
                usados = {i for ini, fim, _ in candidatos for i in range(ini, fim)}
                if len(escolhidos) <= 3 and len([i for i in nucleo if i not in usados]) <= 3:
                    return Resultado("varios", locais=[Local(m) for m in escolhidos])
                return Resultado("ok", Local(escolhidos[0]))  # frase longa: vale a primeira citada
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

    def _priorizar_estado(self, tokens, limpo, nucleo, sozinho, candidatos, achados_bairro,
                          uf_citada, uf_perfil, fora, perfil, ibges_regiao):
        """Aplica a regra "o estado do perfil vem primeiro". Devolve (candidatos, bairros)
        já filtrados ou um Resultado pronto."""
        if fora:  # citou outra UF: vale só o que existe nela
            da_uf = [(a, b, [m for m in l if m.uf == uf_citada]) for a, b, l in candidatos]
            da_uf = [c for c in da_uf if c[2]]
            if da_uf:
                return da_uf, [b for b in achados_bairro if not any(
                    c[0] <= b[0] and b[1] <= c[1] for c in da_uf)]
            if not candidatos and not achados_bairro:
                nomes = [n for n, l in self.por_nome.items() if any(m.uf == uf_citada for m in l)]
                candidatos = [(a, b, [m for m in l if m.uf == uf_citada])
                              for a, b, l, _ in self._parecido(tokens, nucleo, sozinho, nomes)]
            return candidatos, achados_bairro

        def cidade_dita(c):
            return c[0] >= 2 and tokens[c[0] - 1] in {"de", "do", "da"} and \
                tokens[c[0] - 2] in {"cidade", "municipio"}

        reg = self.bairros.get(perfil or "", {})

        def da_regiao(sobra):
            """"Zona Oeste", "Baixada Fluminense", "Região dos Lagos"."""
            for chave in sorted(reg.get("regioes", {}), key=len, reverse=True):
                m = re.search(r"(?<!\S)" + re.escape(chave) + r"(?!\S)", limpo)
                if m:
                    a = len(limpo[:m.start()].split())
                    if sozinho(a, a + len(chave.split()), sobra):
                        ibge, rotulo = reg["regioes"][chave]
                        return a, a + len(chave.split()), Resultado(
                            "ok", self._local_bairro(perfil, self.por_ibge[ibge], rotulo))
            return None
        r = da_regiao(0)
        if r and not achados_bairro and all(r[0] <= c[0] and c[1] <= r[1] for c in candidatos):
            return r[2]

        casa = [(a, b, [m for m in l if m.uf == uf_perfil]) for a, b, l in candidatos]
        casa = [c for c in casa if c[2]]
        regiao = ibges_regiao or set()
        # "Rio das Flores" é cidade da região e também nome de bairro: vale a cidade
        achados_bairro = [b for b in achados_bairro if not any(
            c[0] == b[0] and c[1] == b[1] and len(c[2]) == 1 and c[2][0].ibge in regiao
            and c[2][0].ibge not in b[3] for c in casa)]
        # "Ribeirão das Neves" inteiro não é o bairro Neves
        maiores = [c for c in candidatos if sozinho(c[0], c[1]) and any(
            c[0] <= b[0] and b[1] <= c[1] and c[1] - c[0] > b[1] - b[0] for b in achados_bairro)]
        if maiores and not casa:
            return maiores, []
        if casa or achados_bairro:
            # capital famosa que também é bairro da região: mantém a pergunta
            extras = [c for c in candidatos if not any(c[0] == h[0] and c[1] == h[1] for h in casa)
                      and (cidade_dita(c) or (" ".join(tokens[c[0]:c[1]]) in CAPITAIS
                                              and any(b[0] == c[0] and b[1] == c[1] for b in achados_bairro)
                                              and not self._curado(perfil, tokens, c)))]
            # "Maricá, Rio de Janeiro": a capital homônima do estado ali é o estado
            nome_estado = UF_NOMES.get(uf_perfil)
            capital = [c for c in casa if len(c[2]) == 1 and norm(c[2][0].nome) == nome_estado]
            if capital:
                ibge = capital[0][2][0].ibge
                if len(casa) > len(capital) or any(ibge not in b[3] for b in achados_bairro):
                    if not any(ibge in b[3] for b in achados_bairro):
                        casa = [c for c in casa if c not in capital]
            return casa + extras, achados_bairro

        # Nada do estado escrito por extenso: nome curto e erro de digitação, só no estado.
        r = da_regiao(1)
        if r:
            return r[2]
        curtos = self._nome_curto(tokens, nucleo, uf_perfil, regiao)
        if len(curtos) == 1:
            return Resultado("ok", Local(curtos[0]))
        if curtos:
            nomes = [m.nome for m in curtos]
            return Resultado("ambiguo", opcoes=nomes,
                             pergunta="Qual delas você quer consultar: " + _lista(nomes) + "?")
        # Lugar de fora sem citar o estado: só se a mensagem for o nome ou um pedido claro.
        pedido = bool(PEDE_PREVISAO.search(limpo))
        def exclamacao(c):  # "Socorro!!" não é Socorro (SP)
            frase = " ".join(tokens[c[0]:c[1]])
            return frase in NUNCA_LUGAR and frase not in CAPITAIS
        de_fora = [c for c in candidatos if not exclamacao(c) and sozinho(c[0], c[1]) or (
            pedido and c[0] > 0 and tokens[c[0] - 1] in {"em", "para", "pra", "de"}
            and " ".join(tokens[c[0]:c[1]]) not in PALAVRAS_COMUNS and len(nucleo) <= 6)]
        if de_fora:
            return de_fora, []
        do_estado = [n for n, l in self.por_nome.items() if any(m.uf == uf_perfil for m in l)]
        achou = self._parecido(tokens, nucleo, sozinho, do_estado + list(reg.get("indice", {})))
        cid = [(a, b, [m for m in l if m.uf == uf_perfil]) for a, b, l, _ in achou if l]
        cid = [c for c in cid if c[2]]
        if cid:
            return cid, []
        for a, b, _, chave in achou:
            if chave in reg.get("indice", {}):
                return [], [(a, b, chave, reg["indice"][chave])]
        return [], []

    def _curado(self, perfil, tokens, c) -> bool:
        """Bairro único com coordenada própria no cadastro do perfil ("Campo Grande" no RJ)."""
        b = self.bairros.get(perfil or "", {})
        chave = " ".join(tokens[c[0]:c[1]])
        ibges = b.get("indice", {}).get(chave, [])
        return len(ibges) == 1 and (b["nomes"][chave + "|" + ibges[0]] + "|" + ibges[0]) in b["coords"]

    def _nome_curto(self, tokens, nucleo, uf, regiao) -> list[Municipio]:
        """"São Pedro" -> São Pedro da Aldeia; "Búzios" -> Armação dos Búzios (só no estado)."""
        if not nucleo:
            return []
        frase = " ".join(tokens[nucleo[0]:nucleo[-1] + 1])
        partes = frase.split()
        if len(partes) > 3 or len(frase) < 4 or frase in CAPITAIS or \
                (len(partes) == 1 and (frase in NUNCA_LUGAR or frase in PALAVRAS_COMUNS)):
            return []
        achou = [m for n, l in self.por_nome.items() for m in l
                 if m.uf == uf and (n.startswith(frase + " ") or n.endswith(" " + frase))]
        perto = [m for m in achou if m.ibge in regiao]
        achou = perto or achou
        return achou if len(achou) <= 4 else []

    def _parecido(self, tokens, nucleo, sozinho, nomes):
        """Erro de digitação: o trecho precisa ser quase a mensagem inteira."""
        melhor_nota, saida = 0, []
        for tam in range(min(5, len(tokens)), 0, -1):
            for ini in range(0, len(tokens) - tam + 1):
                frase = " ".join(tokens[ini:ini + tam])
                if len(frase) < 5 or not sozinho(ini, ini + tam) or \
                        (tam == 1 and (frase in NUNCA_LUGAR or frase in PALAVRAS_COMUNS
                                       or frase in ENCHIMENTO)):
                    continue
                m = process.extractOne(frase, nomes, scorer=fuzz.ratio,
                                       score_cutoff=88 if len(frase) < 7 else 85)
                if m and m[1] > melhor_nota and abs(len(m[0]) - len(frase)) <= 3:
                    melhor_nota = m[1]
                    saida = [(ini, ini + tam, self.por_nome.get(m[0], []), m[0])]
        return saida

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
        if bruto != bruto.upper():  # "Ouro Preto MG amanhã": sigla em maiúsculas no meio da frase
            for sigla in re.findall(r"(?<![\w])([A-Z]{2})(?![\w])", bruto):
                if sigla in UF_NOMES and sigla not in {"SE", "PA", "AM", "AL", "ES", "MA", "TO", "CE",
                                                       "AC", "GO", "PI", "AP"}:
                    return sigla
        for sigla, nome in UF_NOMES.items():
            if re.search(r"(?<![a-z])(?:estado d[eo] |d[eo] |no |na |em )" + nome + r"(?![a-z])", limpo):
                return sigla
        for sigla, nome in UF_NOMES.items():  # "Nova Fátima, bahia"
            if sigla != "PA" and re.search(r"\S " + nome + r"$", limpo):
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
