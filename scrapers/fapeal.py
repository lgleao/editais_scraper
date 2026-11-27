"""Conector especializado para a FAPEAL (Fundação de Amparo à Pesquisa do Estado de Alagoas)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from .base import STATUS_PRIORIDADE, WordPressFAPScraper
from .classifier import (
    classificar_categorias,
    classificar_subtipo,
    extrair_modalidades,
    extrair_numero_edital,
    normalizar_espacos,
    remover_acentos,
)
from .models import Anexo, Edital, gerar_id


class FAPEALScraper(WordPressFAPScraper):
    """Coletor principal da FAPEAL via WP REST API com fallback HTML."""

    slug = "fapeal"
    fonte = "FAPEAL"
    orgao = "Fundação de Amparo à Pesquisa do Estado de Alagoas (FAPEAL)"
    uf = "AL"
    tipo = "fomento"
    abrangencia_padrao = "estadual"
    base_url = "https://www.fapeal.br"
    html_fallback_url = "https://www.fapeal.br/pesquisador/editais/"

    # Categorias verificadas na WP REST API da FAPEAL:
    # id=61 chamadas-abertas | id=48 editais-vigentes | id=47 editais-encerrados
    # id=1302/1303/1304 internacional | id=59 resultados | id=1083 slug="204" (ano 2024)
    category_status_map = {
        "chamadas-abertas": "aberto",
        "editais-vigentes": "vigente",
        "editais-encerrados": "encerrado",
    }
    extra_active_slugs = {
        "internacional": "vigente",
        "internacional-internacional": "vigente",
    }
    international_slugs = {
        "internacional",
        "internacional-internacional",
        "internacional-2",
        "chamada-internacional-encerrada",
    }
    results_slugs = {"resultados"}
    year_slug_fixes = {"204": "2024"}

    per_page = 40
    max_pages_active = 2
    max_pages_closed = 1

    def _coletar_via_wp_api(self, include_closed: bool = False) -> list[Edital]:
        categorias_by_id = self._carregar_categorias_wp()
        slug_to_id = {
            str(cat.get("slug", "")).lower(): cid
            for cid, cat in categorias_by_id.items()
        }

        posts_por_id: dict[int, tuple[dict[str, Any], str]] = {}

        # Mapa combinado de coleta: principais + chamadas internacionais
        mapa_coleta = dict(self.category_status_map)
        for slug, st in self.extra_active_slugs.items():
            mapa_coleta.setdefault(slug, st)

        itens_ordenados = sorted(
            mapa_coleta.items(),
            key=lambda kv: STATUS_PRIORIDADE.get(kv[1], 0),
            reverse=True,
        )

        for slug, status in itens_ordenados:
            if status == "encerrado" and not include_closed:
                continue
            cid = slug_to_id.get(slug)
            if not cid:
                continue
            max_p = self.max_pages_closed if status == "encerrado" else self.max_pages_active
            for post in self._buscar_posts_categoria(cid, max_pages=max_p):
                pid = int(post["id"])
                if pid not in posts_por_id:
                    posts_por_id[pid] = (post, status)
                else:
                    _, st_atual = posts_por_id[pid]
                    if STATUS_PRIORIDADE.get(status, 0) > STATUS_PRIORIDADE.get(st_atual, 0):
                        posts_por_id[pid] = (post, status)

        editais: list[Edital] = []
        for post, status_coleta in posts_por_id.values():
            edital = self._converter_post(post, categorias_by_id, status_coleta)
            # Se a categoria explícita de encerramento internacional estiver presente, ajusta status
            cat_ids = [int(c) for c in (post.get("categories") or [])]
            cat_slugs = {
                str(categorias_by_id[cid].get("slug", "")).lower()
                for cid in cat_ids
                if cid in categorias_by_id
            }
            if "chamada-internacional-encerrada" in cat_slugs:
                edital.status = "encerrado"
            elif "editais-encerrados" in cat_slugs and not (
                {"chamadas-abertas", "editais-vigentes"} & cat_slugs
            ):
                edital.status = "encerrado"

            # Ordena anexos destacando retificações e edital principal primeiro
            edital.anexos = self.ordenar_anexos(edital.anexos)
            editais.append(edital)

        editais.sort(
            key=lambda e: (STATUS_PRIORIDADE.get(e.status, 0), e.data_publicacao or ""),
            reverse=True,
        )
        return editais

    @staticmethod
    def ordenar_anexos(anexos: list[Anexo]) -> list[Anexo]:
        """Ordena anexos priorizando edital/retificação antes de resultados e formulários."""
        prioridade = {
            "retificacao": 4,
            "edital": 3,
            "resultado": 2,
            "formulario": 1,
            "anexo": 0,
        }
        return sorted(anexos, key=lambda a: prioridade.get(a.tipo, 0), reverse=True)

    @staticmethod
    def selecionar_pdfs_prioritarios(edital: Edital) -> list[str]:
        """Seleciona os melhores PDFs do edital da FAPEAL para extração de metadados.

        Prioriza retificações (cronograma atualizado) e o PDF da chamada/edital original
        (valores e elegibilidade), evitando desperdiçar requisições em listas nominais.
        """
        pdfs = [a for a in edital.anexos if ".pdf" in a.url.lower()]
        if not pdfs:
            return []

        retificacoes = [a.url for a in pdfs if a.tipo == "retificacao"]
        editais_orig = [a.url for a in pdfs if a.tipo == "edital"]
        outros = [a.url for a in pdfs if a.tipo in {"anexo", "formulario"}]

        selecionados: list[str] = []
        # 1 retificação mais recente + 1 edital original já cobrem cronograma + valor + elegibilidade
        if retificacoes:
            selecionados.append(retificacoes[0])
        if editais_orig:
            selecionados.append(editais_orig[0])
        if not selecionados and outros:
            selecionados.append(outros[0])
        return selecionados[:2]

    def _coletar_fallback_html(self) -> list[Edital]:
        """Fallback de raspagem HTML da página /pesquisador/editais/ caso a WP API falhe."""
        soup = self.get_soup(self.html_fallback_url)
        editais: list[Edital] = []
        vistos: set[str] = set()

        secao_atual = "vigente"
        abrangencia_atual = "estadual"

        for elem in soup.find_all(["h3"]):
            classes = elem.get("class") or []
            texto = normalizar_espacos(elem.get_text(" "))
            if not texto:
                continue

            if "widget-title" in classes:
                t_norm = remover_acentos(texto)
                if "chamadas abertas" in t_norm:
                    secao_atual = "aberto"
                    abrangencia_atual = "estadual"
                elif "internacionais" in t_norm:
                    secao_atual = "vigente"
                    abrangencia_atual = "internacional"
                elif "vigentes" in t_norm:
                    secao_atual = "vigente"
                    abrangencia_atual = "estadual"
                continue

            if "sow-carousel-item-title" in classes:
                a = elem.find("a", href=True)
                if not a:
                    continue
                link = urljoin(self.html_fallback_url, a["href"].strip())
                if link in vistos:
                    continue
                vistos.add(link)

                subtipo = classificar_subtipo(texto, tipo="fomento")
                abrangencia = abrangencia_atual
                if re.search(r"\b(internacional|transnacional|confap|daad|msca|italy|europa)\b", remover_acentos(texto)):
                    abrangencia = "internacional"

                editais.append(
                    Edital(
                        id=gerar_id(self.fonte, link, texto),
                        titulo=texto,
                        descricao=texto,
                        link=link,
                        uf=self.uf,
                        categorias=classificar_categorias(
                            texto, tipo="fomento", subtipo=subtipo, abrangencia=abrangencia
                        ),
                        tipo="fomento",
                        subtipo=subtipo,
                        fonte=self.fonte,
                        orgao=self.orgao,
                        status=secao_atual,
                        numero_edital=extrair_numero_edital(texto),
                        modalidades=extrair_modalidades(texto),
                        abrangencia=abrangencia,
                    )
                )

        return editais

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        try:
            editais = self._coletar_via_wp_api(include_closed=include_closed)
            if editais:
                return editais
        except Exception as exc:
            print(f"[FAPEAL] WP API indisponível ({exc}); ativando fallback HTML...")
        return self._coletar_fallback_html()
