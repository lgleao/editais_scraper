"""Modelos de dados unificados para editais de fomento (FAPs) e concursos públicos."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
from typing import Any
from urllib.parse import urlparse, urlunparse


def normalizar_url(url: str) -> str:
    """Normaliza uma URL para deduplicação consistente."""
    url = (url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def gerar_id(fonte: str, link: str, titulo: str = "") -> str:
    """Gera identificador determinístico curto baseado em fonte e URL canônica."""
    base = f"{fonte.strip().lower()}|{normalizar_url(link) or titulo.strip().lower()}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


@dataclass
class Anexo:
    """Documento ou arquivo associado a um edital (PDF, retificação, resultado)."""

    titulo: str
    url: str
    tipo: str = "anexo"  # edital | retificacao | resultado | formulario | anexo

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Anexo":
        return cls(
            titulo=str(data.get("titulo", "Documento")),
            url=str(data.get("url", "")),
            tipo=str(data.get("tipo", "anexo")),
        )


@dataclass
class Edital:
    """Representação unificada de um edital de pesquisa/fomento ou concurso público."""

    id: str
    titulo: str
    descricao: str
    link: str
    uf: str
    categorias: list[str]
    tipo: str  # "fomento" | "concurso"
    subtipo: str  # "edital" | "chamada" | "bolsa" | "resultado" | "retificacao" | "aviso" | "concurso"
    fonte: str  # "FAPEAL", "CONFAP", "FAPESB", "FAPEMA", "FAPITEC", "FAPESQ", "PCI Concursos"
    orgao: str
    status: str = "nao_informado"  # "aberto" | "vigente" | "em_julgamento" | "encerrado" | "nao_informado"
    numero_edital: str | None = None
    data_publicacao: str | None = None  # YYYY-MM-DD
    data_atualizacao: str | None = None  # YYYY-MM-DD
    prazo_submissao: str | None = None  # YYYY-MM-DD ou texto curto ("Fluxo contínuo")
    valor_fomento: str | None = None
    elegibilidade: list[str] = field(default_factory=list)
    modalidades: list[str] = field(default_factory=list)
    abrangencia: str = "estadual"  # "estadual" | "nacional" | "internacional"
    anexos: list[Anexo] = field(default_factory=list)
    pdf_extraido: bool = False
    # Campos mantidos para retrocompatibilidade com concursos públicos (PCI)
    salario: str | None = None
    vagas: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["anexos"] = [a.to_dict() for a in self.anexos]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Edital":
        anexos_raw = data.get("anexos") or []
        anexos = [
            Anexo.from_dict(a) if isinstance(a, dict) else a
            for a in anexos_raw
        ]
        fonte = str(data.get("fonte", "PCI Concursos"))
        link = str(data.get("link", ""))
        titulo = str(data.get("titulo", ""))
        return cls(
            id=str(data.get("id") or gerar_id(fonte, link, titulo)),
            titulo=titulo,
            descricao=str(data.get("descricao", "")),
            link=link,
            uf=str(data.get("uf", "Nacional/Geral")),
            categorias=list(data.get("categorias") or ["geral"]),
            tipo=str(data.get("tipo", "concurso")),
            subtipo=str(data.get("subtipo", "concurso")),
            fonte=fonte,
            orgao=str(data.get("orgao", titulo or fonte)),
            status=str(data.get("status", "nao_informado")),
            numero_edital=data.get("numero_edital"),
            data_publicacao=data.get("data_publicacao"),
            data_atualizacao=data.get("data_atualizacao"),
            prazo_submissao=data.get("prazo_submissao"),
            valor_fomento=data.get("valor_fomento"),
            elegibilidade=list(data.get("elegibilidade") or []),
            modalidades=list(data.get("modalidades") or []),
            abrangencia=str(data.get("abrangencia", "nacional")),
            anexos=anexos,
            pdf_extraido=bool(data.get("pdf_extraido", False)),
            salario=data.get("salario"),
            vagas=data.get("vagas"),
        )
