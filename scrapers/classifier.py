"""Normalização textual, classificação semântica e extração de metadados básicos."""

from __future__ import annotations

from datetime import datetime
import re
import unicodedata


def remover_acentos(texto: str) -> str:
    """Remove acentos e converte para minúsculas para matching robusto em português."""
    if not texto:
        return ""
    normalizado = unicodedata.normalize("NFKD", texto)
    sem_acentos = "".join(ch for ch in normalizado if not unicodedata.combining(ch))
    return sem_acentos.lower()


def normalizar_espacos(texto: str) -> str:
    """Colapsa múltiplos espaços e quebras de linha em um único espaço."""
    return " ".join((texto or "").split())


def extrair_numero_edital(texto: str) -> str | None:
    """Extrai o número oficial de um edital/chamada (ex.: '06/2026', '01/2026')."""
    if not texto:
        return None
    limpo = normalizar_espacos(texto)
    padroes = [
        r"\b(?:edital|chamada(?:\s+publica|\s+conjunta|\s+internacional)?)\s+"
        r"(?:[a-zA-Z0-9/\-]{2,20}\s+){0,3}"
        r"(?:n[º°o\.]*\s*)?(\d{1,4}\s*/\s*20\d{2})\b",
        r"\bn[º°]\s*(\d{1,4}\s*/\s*20\d{2})\b",
    ]
    for padrao in padroes:
        match = re.search(padrao, limpo, re.IGNORECASE)
        if match:
            return re.sub(r"\s+", "", match.group(1))
    return None


def extrair_data_iso(texto: str) -> str | None:
    """Extrai primeira data válida DD/MM/AAAA ou DD/MM/AA no texto como YYYY-MM-DD."""
    if not texto:
        return None
    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", texto)
    if not match:
        return None
    dia, mes, ano = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if ano < 100:
        ano += 2000
    try:
        dt = datetime(ano, mes, dia)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def classificar_anexo(titulo: str, url: str = "") -> str:
    """Classifica um anexo/PDF em edital, retificacao, resultado, formulario ou anexo."""
    alvo = remover_acentos(f"{titulo} {url}")
    if any(k in alvo for k in ["resultado", "aprovad", "homologac", "classificac", "lista-final", "lista_final", "preliminar"]):
        return "resultado"
    if any(k in alvo for k in ["retificac", "errata", "adendo", "prorrogac", "cronograma"]):
        return "retificacao"
    if any(k in alvo for k in ["formulari", "modelo", "declarac", "termo-de-compromisso", "anexo"]):
        return "formulario"
    if any(k in alvo for k in ["edital", "chamada", "call", "orientac", "diretriz", "manual"]):
        return "edital"
    return "anexo"


def classificar_subtipo(
    titulo: str,
    categorias_slugs: list[str] | None = None,
    tipo: str = "fomento",
) -> str:
    """Determina o subtipo do item (separa resultados/listas/retificações de editais)."""
    if tipo == "concurso":
        return "concurso"

    t = remover_acentos(titulo)
    slugs = [remover_acentos(s) for s in (categorias_slugs or [])]

    # Avisos e resultados publicados dentro de categorias de editais
    if re.search(r"\b(resultado(\s+preliminar|\s+final)?|homologacao|lista\s+de\s+aprovados|lista\s+final)\b", t):
        return "resultado"
    if re.search(r"\b(lista\s+de\s+consultores|credenciados|comunicado|nota\s+tecnica|aviso|portaria)\b", t):
        return "aviso"
    if re.search(r"^\s*(retificacao|errata|prorrogacao)\b", t):
        return "retificacao"
    if any(s in {"resultados", "resultado-edital"} for s in slugs) and "edital" not in t and "chamada" not in t:
        return "resultado"

    if re.search(r"\bbolsas?\b", t) and "edital" not in t:
        return "bolsa"
    if re.search(r"\b(chamada|call|mobility|mobilidade|transnacional)\b", t):
        return "chamada"
    if re.search(r"\bedital\b", t):
        return "edital"
    if any("bolsa" in s for s in slugs):
        return "bolsa"
    return "chamada"


def classificar_categorias(
    texto: str,
    tipo: str = "fomento",
    subtipo: str | None = None,
    abrangencia: str = "estadual",
) -> list[str]:
    """Classifica um edital em categorias normalizadas (sem acentos)."""
    base = remover_acentos(texto)
    categorias: list[str] = []

    if tipo == "concurso":
        regras_concurso = {
            "saude": [
                r"\bmedic[oa]s?\b", r"\benfermeir[oa]s?\b", r"\bsus\b",
                r"\bhospital", r"\bsaude\b", r"\bodontolog", r"\bfarmaceutic",
                r"\bfisioterap", r"\bpsicolog", r"\bnutricion",
            ],
            "tecnologia": [
                r"\bti\b", r"\bdesenvolvedor", r"\bsistemas?\b", r"\bcomputacao\b",
                r"\bdados\b", r"\bsoftware\b", r"\binformatica\b", r"\bprogramador",
            ],
            "educacao": [
                r"\bprofessor", r"\bufal\b", r"\bifal\b", r"\bdocente",
                r"\bpedagog", r"\bescola", r"\buniversidade\b", r"\beducacao\b",
            ],
            "seguranca": [
                r"\bpolicia", r"\bmilitar\b", r"\bbombeiro", r"\bguarda\b",
                r"\bseguranca\b", r"\bdelegad", r"\bperit[oa]\b",
            ],
        }
        for categoria, padroes in regras_concurso.items():
            if any(re.search(padrao, base) for padrao in padroes):
                categorias.append(categoria)
        return categorias if categorias else ["geral"]

    # Regras específicas para fomento à pesquisa / FAPs
    regras_fomento = {
        "bolsas": [
            r"\bbolsas?\b", r"\bpibic\b", r"\bpibiti\b", r"\bmestrado\b",
            r"\bdoutorado", r"\bpos-doutorado\b", r"\biniciacao cientifica\b",
            r"\bfixacao de doutores\b", r"\bprofix\b", r"\bdti\b",
        ],
        "inovacao": [
            r"\binovacao\b", r"\bcentelha\b", r"\bstartup", r"\bsubvencao\b",
            r"\bempreendedor", r"\btecnolog", r"\btecnova\b", r"\bpnagei\b",
            r"\bpitec\b", r"\bsebrae\b", r"\bfinep\b", r"\bpatente\b",
        ],
        "internacional": [
            r"\binternacional\b", r"\btransnacional\b", r"\bmobilidade\b",
            r"\bmobility\b", r"\bconfap\b", r"\bdaad\b", r"\bmsca\b",
            r"\bhorizon\b", r"\beuropa\b", r"\balemanha\b", r"\bitaly\b",
            r"\bitalia\b", r"\bcooperacao\b", r"\bwater4all\b", r"\bbiodiversa\b",
            r"\bcall\b",
        ],
        "publicacao_eventos": [
            r"\bpublicacao\b", r"\bteses?\b", r"\bdissertacoes\b", r"\bedufal\b",
            r"\blivros?\b", r"\beventos?\b", r"\bcongresso\b", r"\bsimposio\b",
            r"\bperiodico\b",
        ],
        "pesquisa": [
            r"\bpesquisa\b", r"\bcientific", r"\bauxilio\b", r"\bfomento\b",
            r"\bppsus\b", r"\buniversal\b", r"\bprojetos?\b", r"\bict\b",
            r"\blaboratorio\b", r"\brecursos hidricos\b", r"\bsustentavel\b",
            r"\bclimatic", r"\bamazonia\b",
        ],
        "saude": [r"\bsaude\b", r"\bppsus\b", r"\bsus\b", r"\bmedic", r"\bbiomedic"],
        "educacao": [r"\beducacao\b", r"\bdocente\b", r"\bescola\b", r"\bpos-graduacao\b"],
    }

    if subtipo == "resultado":
        categorias.append("resultados")
    if abrangencia == "internacional":
        categorias.append("internacional")

    for categoria, padroes in regras_fomento.items():
        if categoria in categorias:
            continue
        if any(re.search(padrao, base) for padrao in padroes):
            categorias.append(categoria)

    if not categorias:
        categorias.append("pesquisa")
    return categorias


def extrair_modalidades(texto: str) -> list[str]:
    """Identifica modalidades de fomento/bolsa a partir do texto do edital."""
    base = remover_acentos(texto)
    regras = [
        ("Subvenção Econômica", [r"\bsubvencao\b", r"\bcentelha\b", r"\btecnova\b"]),
        ("Inovação e Empreendedorismo", [r"\binovacao\b", r"\bstartup", r"\bempreendedor"]),
        ("Bolsa de Pós-Graduação", [r"\bmestrado\b", r"\bdoutorado", r"\bpos-doutorado\b"]),
        ("Iniciação Científica", [r"\bpibic\b", r"\bpibiti\b", r"\biniciacao cientifica\b"]),
        ("Bolsa de Pesquisa / DTI", [r"\bbolsas?\b", r"\bdti\b", r"\bextensao inovadora\b"]),
        ("Mobilidade Internacional", [r"\bmobilidade\b", r"\bmobility\b", r"\bdaad\b", r"\bmsca\b", r"\btransnacional\b"]),
        ("Publicação Científica", [r"\bpublicacao\b", r"\bteses?\b", r"\bdissertacoes\b", r"\bedufal\b"]),
        ("Auxílio à Pesquisa", [r"\bauxilio\b", r"\bppsus\b", r"\buniversal\b", r"\bfomento a pesquisa\b"]),
        ("Eventos Científicos", [r"\beventos?\b", r"\bcongresso\b", r"\bencontro cientifico\b"]),
    ]
    encontradas: list[str] = []
    for label, padroes in regras:
        if any(re.search(p, base) for p in padroes):
            encontradas.append(label)
    return encontradas[:4]
