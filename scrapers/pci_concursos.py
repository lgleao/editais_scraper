"""Conector refatorado do PCI Concursos com correção de vagas, datas e deduplicação."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import BaseScraper
from .classifier import (
    classificar_categorias,
    extrair_data_iso,
    normalizar_espacos,
)
from .models import Edital, gerar_id, normalizar_url

try:
    import cloudscraper  # type: ignore
except ImportError:  # pragma: no cover - fallback para requests.Session
    cloudscraper = None


UFS_BRASIL = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA",
    "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN",
    "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]
UFS_SET = set(UFS_BRASIL)


def extrair_metadados_pci(texto: str) -> tuple[str, str, str | None]:
    """Extrai salário, vagas (corrigindo separador de milhar) e prazo de inscrição."""
    limpo = normalizar_espacos(texto)

    salario_match = re.search(r"R\$\s*[\d\.,]+", limpo)
    salario = salario_match.group(0) if salario_match else "Não informado"

    # Corrige bug anterior que capturava '279' em '27.279 vagas'
    vagas_match = re.search(r"\b(\d+(?:\.\d{3})*)\s*vagas?\b", limpo, re.IGNORECASE)
    vagas = vagas_match.group(1) if vagas_match else "CR"

    prazo = extrair_data_iso(limpo)
    return salario, vagas, prazo


def extrair_uf_pci(bloco: BeautifulSoup, titulo: str) -> str:
    """Identifica a UF do concurso a partir das tags do card ou do título."""
    for tag in bloco.find_all(["div", "span"]):
        txt = tag.text.strip()
        if txt in UFS_SET:
            return txt

    match = re.search(r"\b(" + "|".join(UFS_BRASIL) + r")\b", titulo)
    if match:
        return match.group(1)

    return "Nacional/Geral"


class PCIConcursosScraper(BaseScraper):
    """Coletor de concursos públicos do portal PCI Concursos (todo o Brasil)."""

    slug = "pci"
    fonte = "PCI Concursos"
    orgao = "PCI Concursos"
    uf = "Nacional/Geral"
    tipo = "concurso"
    abrangencia_padrao = "nacional"

    urls = [
        "https://www.pciconcursos.com.br/concursos/nacional/",
        "https://www.pciconcursos.com.br/concursos/sudeste/",
        "https://www.pciconcursos.com.br/concursos/sul/",
        "https://www.pciconcursos.com.br/concursos/nordeste/",
        "https://www.pciconcursos.com.br/concursos/norte/",
        "https://www.pciconcursos.com.br/concursos/centrooeste/",
    ]

    def _obter_cliente(self):
        if cloudscraper is not None:
            return cloudscraper.create_scraper(
                browser={"browser": "chrome", "platform": "windows", "mobile": False}
            )
        return self.session

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        cliente = self._obter_cliente()
        concursos: list[Edital] = []
        links_vistos: set[str] = set()

        for url in self.urls:
            try:
                resposta = cliente.get(url, timeout=self.timeout)
                if resposta.status_code != 200:
                    print(f"[PCI] Falha ao carregar {url} (Status: {resposta.status_code})")
                    continue

                soup = BeautifulSoup(resposta.text, "html.parser")
                blocos = soup.find_all("div", class_=["ca", "na"])

                for bloco in blocos:
                    link_tag = bloco.find("a", href=True)
                    if not link_tag:
                        continue

                    link = str(link_tag.get("href", "")).strip()
                    link_norm = normalizar_url(link)
                    if not link_norm or link_norm in links_vistos:
                        continue
                    links_vistos.add(link_norm)

                    titulo = normalizar_espacos(link_tag.get_text(" "))
                    if not titulo:
                        continue

                    uf = extrair_uf_pci(bloco, titulo)
                    descricao_bruta = normalizar_espacos(
                        bloco.get_text(separator=" ").replace(titulo, "", 1)
                    )
                    salario, vagas, prazo = extrair_metadados_pci(descricao_bruta)
                    categorias = classificar_categorias(
                        f"{titulo} {descricao_bruta}",
                        tipo="concurso",
                    )

                    concursos.append(
                        Edital(
                            id=gerar_id(self.fonte, link, titulo),
                            titulo=titulo,
                            descricao=descricao_bruta[:180]
                            + ("..." if len(descricao_bruta) > 180 else ""),
                            link=link,
                            uf=uf,
                            categorias=categorias,
                            tipo="concurso",
                            subtipo="concurso",
                            fonte=self.fonte,
                            orgao=titulo,
                            status="aberto",
                            prazo_submissao=prazo,
                            abrangencia="nacional" if uf == "Nacional/Geral" else "estadual",
                            salario=salario,
                            vagas=vagas,
                        )
                    )
            except Exception as exc:
                print(f"[PCI] Erro ao processar {url}: {exc}")

        return concursos
