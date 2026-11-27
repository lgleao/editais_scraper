"""Conector para chamadas nacionais e internacionais do CONFAP."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from .base import BaseScraper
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


class CONFAPScraper(BaseScraper):
    """Coletor das chamadas conjuntas publicadas em https://confap.org.br/pt/editais."""

    slug = "confap"
    fonte = "CONFAP"
    orgao = "Conselho Nacional das Fundações Estaduais de Amparo à Pesquisa (CONFAP)"
    uf = "Nacional/Geral"
    tipo = "fomento"
    abrangencia_padrao = "internacional"
    list_url = "https://confap.org.br/pt/editais"
    max_itens = 20

    def _enriquecer_detalhe(self, url: str, titulo_fallback: str) -> Edital:
        soup = self.get_soup(url)
        titulos_genericos = {"editais", "chamadas", "noticias", "cooperacao", "parceiros", "confap"}
        titulo = ""
        for tag in soup.find_all(["h2", "h1", "h3"]):
            cand = normalizar_espacos(tag.get_text(" "))
            if cand and len(cand) >= 12 and remover_acentos(cand) not in titulos_genericos:
                titulo = cand
                break
        if not titulo:
            titulo = titulo_fallback

        main = soup.find("main") or soup.find("article") or soup.body
        if main:
            # Remove header/nav/footer se presentes dentro do contêiner
            for lixo in main.find_all(["nav", "header", "footer"]):
                lixo.decompose()
            texto = normalizar_espacos(main.get_text(" "))
        else:
            texto = titulo
        if texto.lower().startswith("editais "):
            texto = texto[8:].strip()
        descricao = texto[:260] + ("..." if len(texto) > 260 else "")

        anexos: list[Anexo] = []
        vistos: set[str] = set()
        if main:
            for a in main.find_all("a", href=True):
                href = urljoin(url, a["href"].strip())
                if ".pdf" not in href.lower() or href in vistos:
                    continue
                vistos.add(href)
                t_anexo = normalizar_espacos(a.get_text(" ")) or "Documento da Chamada"
                anexos.append(Anexo(titulo=t_anexo[:120], url=href, tipo=classificar_anexo(t_anexo, href)))

        meta_pagina = extrair_metadados_texto_pdf(f"{titulo}\n{texto}")
        texto_norm = remover_acentos(f"{titulo} {texto[:800]}")
        status = "encerrado" if re.search(r"\b(encerrad[oa]|finalizad[oa]|closed)\b", texto_norm) else "aberto"
        abrangencia = (
            "internacional"
            if re.search(
                r"\b(transnacional|internacional|msca|horizon|europe|biodiversa|water4all|forest|bilateral|global|call)\b",
                texto_norm,
            )
            else "nacional"
        )
        subtipo = classificar_subtipo(titulo, tipo="fomento")

        return Edital(
            id=gerar_id(self.fonte, url, titulo),
            titulo=titulo,
            descricao=descricao,
            link=url,
            uf=self.uf,
            categorias=classificar_categorias(
                f"{titulo} {texto[:1000]}",
                tipo="fomento",
                subtipo=subtipo,
                abrangencia=abrangencia,
            ),
            tipo="fomento",
            subtipo=subtipo,
            fonte=self.fonte,
            orgao=self.orgao,
            status=status,
            numero_edital=extrair_numero_edital(f"{titulo} {texto[:300]}"),
            prazo_submissao=meta_pagina.get("prazo_submissao"),
            valor_fomento=meta_pagina.get("valor_fomento"),
            elegibilidade=list(meta_pagina.get("elegibilidade") or []),
            modalidades=extrair_modalidades(f"{titulo} {texto[:1000]}"),
            abrangencia=abrangencia,
            anexos=anexos,
        )

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        soup = self.get_soup(self.list_url)
        links: list[tuple[str, str]] = []
        vistos: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = urljoin(self.list_url, a["href"].strip())
            if not re.search(r"/pt/editais/\d+/", href):
                continue
            if href in vistos:
                continue
            vistos.add(href)

            # Tenta capturar o título no bloco pai caso o link seja "Ver detalhes"
            txt = normalizar_espacos(a.get_text(" "))
            if remover_acentos(txt) in {"ver detalhes", "saiba mais", "leia mais", ""}:
                parent = a.find_parent(["div", "article", "li"])
                heading = parent.find(["h2", "h3", "h4", "strong"]) if parent else None
                txt = normalizar_espacos(heading.get_text(" ")) if heading else href.split("/")[-1].replace("-", " ").title()
            links.append((href, txt))

        editais: list[Edital] = []
        for href, titulo_fallback in links[: self.max_itens]:
            try:
                edital = self._enriquecer_detalhe(href, titulo_fallback)
                if not include_closed and edital.status == "encerrado":
                    continue
                editais.append(edital)
            except Exception as exc:
                print(f"[CONFAP] Falha ao detalhar {href}: {exc}")
        return editais
