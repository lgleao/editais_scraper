"""Conectores para FAPs do Nordeste (FAPESB-BA, FAPEMA-MA, FAPITEC-SE, FAPESQ-PB)."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from .base import BaseScraper, WordPressFAPScraper
from .classifier import (
    classificar_anexo,
    classificar_categorias,
    classificar_subtipo,
    extrair_modalidades,
    extrair_numero_edital,
    normalizar_espacos,
    remover_acentos,
)
from .models import Anexo, Edital, gerar_id
from .pdf_extractor import extrair_metadados_texto_pdf


class FAPESBScraper(WordPressFAPScraper):
    """Coletor da FAPESB (Bahia) via WordPress REST API."""

    slug = "fapesb"
    fonte = "FAPESB"
    orgao = "Fundação de Amparo à Pesquisa do Estado da Bahia (FAPESB)"
    uf = "BA"
    tipo = "fomento"
    base_url = "https://www.fapesb.ba.gov.br"

    category_status_map = {
        "aberto": "aberto",
        "edital": "vigente",
        "bolsa": "vigente",
    }
    results_slugs = {"resultado-edital"}
    per_page = 25
    max_pages_active = 1
    max_pages_closed = 1


class FAPEMAScraper(WordPressFAPScraper):
    """Coletor da FAPEMA (Maranhão) via WordPress REST API."""

    slug = "fapema"
    fonte = "FAPEMA"
    orgao = "Fundação de Amparo à Pesquisa e ao Desenvolvimento Científico e Tecnológico do Maranhão (FAPEMA)"
    uf = "MA"
    tipo = "fomento"
    base_url = "https://www.fapema.br"

    category_status_map = {
        "editais-em-aberto": "aberto",
        "editais-em-julgamento": "em_julgamento",
        "editais-encerrados": "encerrado",
    }
    per_page = 25
    max_pages_active = 1
    max_pages_closed = 1


class FAPITECScraper(BaseScraper):
    """Coletor da FAPITEC (Sergipe) via páginas HTML públicas de editais."""

    slug = "fapitec"
    fonte = "FAPITEC"
    orgao = "Fundação de Apoio à Pesquisa e à Inovação Tecnológica do Estado de Sergipe (FAPITEC/SE)"
    uf = "SE"
    tipo = "fomento"
    pages = [
        ("https://fapitec.se.gov.br/editais-abertos/", "aberto"),
        ("https://fapitec.se.gov.br/editais-em-andamento/", "vigente"),
    ]
    max_por_pagina = 15

    def _detalhar(self, url: str, titulo: str, status: str) -> Edital:
        anexos: list[Anexo] = []
        texto = titulo
        try:
            soup = self.get_soup(url)
            main = soup.find("main") or soup.find("article") or soup.body
            if main:
                texto = normalizar_espacos(main.get_text(" ")) or titulo
                vistos: set[str] = set()
                for a in main.find_all("a", href=True):
                    href = urljoin(url, a["href"].strip())
                    if ".pdf" not in href.lower() or href in vistos:
                        continue
                    vistos.add(href)
                    t_anexo = normalizar_espacos(a.get_text(" ")) or "Edital PDF"
                    anexos.append(Anexo(titulo=t_anexo[:120], url=href, tipo=classificar_anexo(t_anexo, href)))
        except Exception:
            pass

        meta = extrair_metadados_texto_pdf(f"{titulo}\n{texto}")
        subtipo = classificar_subtipo(titulo, tipo="fomento")
        abrangencia = "internacional" if "internacional" in remover_acentos(titulo) else "estadual"
        descricao = texto[:260] + ("..." if len(texto) > 260 else "")

        return Edital(
            id=gerar_id(self.fonte, url, titulo),
            titulo=titulo,
            descricao=descricao,
            link=url,
            uf=self.uf,
            categorias=classificar_categorias(
                f"{titulo} {texto[:800]}", tipo="fomento", subtipo=subtipo, abrangencia=abrangencia
            ),
            tipo="fomento",
            subtipo=subtipo,
            fonte=self.fonte,
            orgao=self.orgao,
            status=status,
            numero_edital=extrair_numero_edital(f"{titulo} {texto[:300]}"),
            prazo_submissao=meta.get("prazo_submissao"),
            valor_fomento=meta.get("valor_fomento"),
            elegibilidade=list(meta.get("elegibilidade") or []),
            modalidades=extrair_modalidades(f"{titulo} {texto[:800]}"),
            abrangencia=abrangencia,
            anexos=anexos,
        )

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        editais: list[Edital] = []
        vistos: set[str] = set()

        for page_url, status in self.pages:
            try:
                soup = self.get_soup(page_url)
            except Exception as exc:
                print(f"[FAPITEC] Erro ao acessar {page_url}: {exc}")
                continue

            main = soup.find("main") or soup.find("article") or soup.body
            if not main:
                continue

            coletados_pagina = 0
            for a in main.find_all("a", href=True):
                href = urljoin(page_url, a["href"].strip())
                titulo = normalizar_espacos(a.get_text(" "))
                if len(titulo) < 18 or href in vistos:
                    continue
                if not re.search(r"\b(edital|chamada|programa|selecao|bolsa)\b", remover_acentos(titulo)):
                    continue
                # Ignora links genéricos de menu
                if href.rstrip("/") in {p[0].rstrip("/") for p in self.pages}:
                    continue
                if "editais-e-ou-chamadas-de-instituicoes-parceiras" in href:
                    continue

                vistos.add(href)
                editais.append(self._detalhar(href, titulo, status))
                coletados_pagina += 1
                if coletados_pagina >= self.max_por_pagina:
                    break

        return editais


class FAPESQScraper(BaseScraper):
    """Coletor da FAPESQ (Paraíba) usando as rotas públicas do portal Plone."""

    slug = "fapesq"
    fonte = "FAPESQ"
    orgao = "Fundação de Apoio à Pesquisa do Estado da Paraíba (FAPESQ)"
    uf = "PB"
    tipo = "fomento"
    urls_publicas = [
        ("https://fapesq.rpp.br/noticias/editais-com-prazo-de-submissao-de-propostas-aberto", "aberto"),
        ("https://fapesq.rpp.br/editais/2026/editais-2026", "vigente"),
    ]
    max_itens = 25

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        editais: list[Edital] = []
        vistos: set[str] = set()

        for url_lista, status in self.urls_publicas:
            try:
                soup = self.get_soup(url_lista)
            except Exception as exc:
                print(f"[FAPESQ] Erro ao acessar {url_lista}: {exc}")
                continue

            main = soup.find(id="content") or soup.find("main") or soup.body
            if not main:
                continue

            for a in main.find_all("a", href=True):
                href = urljoin(url_lista, a["href"].strip())
                titulo = normalizar_espacos(a.get_text(" "))
                if len(titulo) < 15 or href in vistos:
                    continue
                if "require_login" in href or "acl_users" in href:
                    continue
                if not re.search(r"\b(edital|chamada|selecao|bolsa|programa)\b", remover_acentos(titulo)):
                    continue

                vistos.add(href)
                anexos: list[Anexo] = []
                if ".pdf" in href.lower():
                    anexos.append(Anexo(titulo=titulo[:120], url=href, tipo=classificar_anexo(titulo, href)))

                subtipo = classificar_subtipo(titulo, tipo="fomento")
                abrangencia = "internacional" if "internacional" in remover_acentos(titulo) else "estadual"
                editais.append(
                    Edital(
                        id=gerar_id(self.fonte, href, titulo),
                        titulo=titulo,
                        descricao=titulo,
                        link=href,
                        uf=self.uf,
                        categorias=classificar_categorias(
                            titulo, tipo="fomento", subtipo=subtipo, abrangencia=abrangencia
                        ),
                        tipo="fomento",
                        subtipo=subtipo,
                        fonte=self.fonte,
                        orgao=self.orgao,
                        status=status,
                        numero_edital=extrair_numero_edital(titulo),
                        modalidades=extrair_modalidades(titulo),
                        abrangencia=abrangencia,
                        anexos=anexos,
                    )
                )
                if len(editais) >= self.max_itens:
                    return editais

        return editais
