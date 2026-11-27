"""Classes base para coletores HTTP e coletores genéricos de FAPs em WordPress."""

from __future__ import annotations

from abc import ABC, abstractmethod
import html
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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

STATUS_PRIORIDADE = {
    "aberto": 4,
    "vigente": 3,
    "em_julgamento": 2,
    "encerrado": 1,
    "nao_informado": 0,
}


def criar_sessao_http(retries: int = 3, backoff_factor: float = 0.6) -> requests.Session:
    """Cria sessão HTTP resiliente com retry exponencial para erros transitórios."""
    session = requests.Session()
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "HEAD"),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8",
        }
    )
    return session


class BaseScraper(ABC):
    """Interface padrão para qualquer fonte de editais (FAP, CONFAP ou concurso)."""

    slug: str = ""
    fonte: str = ""
    orgao: str = ""
    uf: str = "Nacional/Geral"
    tipo: str = "fomento"
    abrangencia_padrao: str = "estadual"

    def __init__(self, timeout: int = 18, session: requests.Session | None = None) -> None:
        self.timeout = timeout
        self.session = session or criar_sessao_http()

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> tuple[Any, dict[str, str]]:
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json(), dict(resp.headers)

    def get_soup(self, url: str, params: dict[str, Any] | None = None) -> BeautifulSoup:
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "html.parser")

    @abstractmethod
    def coletar(self, include_closed: bool = False) -> list[Edital]:
        """Executa a coleta e retorna lista normalizada de objetos Edital."""


class WordPressFAPScraper(BaseScraper):
    """Base reutilizável para FAPs brasileiras com WordPress REST API aberta."""

    base_url: str = ""
    # Mapeamento slug -> status normalizado ("aberto", "vigente", "em_julgamento", "encerrado")
    category_status_map: dict[str, str] = {}
    # Slugs extras úteis (ex.: internacional, bolsas, resultados)
    international_slugs: set[str] = set()
    results_slugs: set[str] = set()
    per_page: int = 30
    max_pages_active: int = 2
    max_pages_closed: int = 1

    def _carregar_categorias_wp(self) -> dict[int, dict[str, Any]]:
        """Carrega todas as categorias da WP REST API mapeadas por ID."""
        categorias: dict[int, dict[str, Any]] = {}
        page = 1
        while page <= 5:
            data, headers = self.get_json(
                f"{self.base_url.rstrip('/')}/wp-json/wp/v2/categories",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(data, list) or not data:
                break
            for cat in data:
                categorias[int(cat["id"])] = cat
            total_pages = int(headers.get("X-WP-TotalPages", headers.get("x-wp-totalpages", 1)))
            if page >= total_pages:
                break
            page += 1
        return categorias

    def _buscar_posts_categoria(self, category_id: int, max_pages: int) -> list[dict[str, Any]]:
        """Busca posts de uma categoria WP paginando até max_pages."""
        posts: list[dict[str, Any]] = []
        page = 1
        while page <= max_pages:
            data, headers = self.get_json(
                f"{self.base_url.rstrip('/')}/wp-json/wp/v2/posts",
                params={
                    "categories": category_id,
                    "per_page": self.per_page,
                    "page": page,
                    "orderby": "date",
                    "order": "desc",
                },
            )
            if not isinstance(data, list) or not data:
                break
            posts.extend(data)
            total_pages = int(headers.get("X-WP-TotalPages", headers.get("x-wp-totalpages", 1)))
            if page >= total_pages:
                break
            page += 1
        return posts

    def _extrair_anexos_html(self, soup: BeautifulSoup, page_url: str) -> list[Anexo]:
        """Extrai links de PDFs e documentos relevantes do corpo HTML do post."""
        anexos: list[Anexo] = []
        vistos: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = urljoin(page_url, a["href"].strip())
            href_lower = href.lower()
            is_doc = any(href_lower.endswith(ext) or f"{ext}?" in href_lower for ext in (".pdf", ".doc", ".docx", ".xls", ".xlsx"))
            if not is_doc:
                continue
            if href in vistos:
                continue
            vistos.add(href)
            titulo = normalizar_espacos(a.get_text(" "))
            if not titulo or len(titulo) < 3:
                nome_arquivo = href.split("/")[-1].split("?")[0]
                titulo = re.sub(r"[-_]+", " ", nome_arquivo.rsplit(".", 1)[0])[:80] or "Documento PDF"
            anexos.append(
                Anexo(
                    titulo=titulo[:120],
                    url=href,
                    tipo=classificar_anexo(titulo, href),
                )
            )
        return anexos

    def _resolver_status(self, slugs: list[str], status_coleta: str) -> str:
        melhor = status_coleta
        for slug in slugs:
            st = self.category_status_map.get(slug)
            if st and STATUS_PRIORIDADE.get(st, 0) > STATUS_PRIORIDADE.get(melhor, 0):
                melhor = st
        return melhor

    def _converter_post(
        self,
        post: dict[str, Any],
        categorias_by_id: dict[int, dict[str, Any]],
        status_coleta: str,
    ) -> Edital:
        titulo_raw = post.get("title", {}).get("rendered", "")
        if "<" in titulo_raw and ">" in titulo_raw:
            titulo_limpo = BeautifulSoup(titulo_raw, "html.parser").get_text(" ")
        else:
            titulo_limpo = titulo_raw
        titulo = normalizar_espacos(html.unescape(titulo_limpo))
        link = str(post.get("link", "")).strip()

        content_html = post.get("content", {}).get("rendered", "") or ""
        excerpt_html = post.get("excerpt", {}).get("rendered", "") or ""
        soup = BeautifulSoup(content_html, "html.parser")
        texto_completo = normalizar_espacos(soup.get_text(" "))
        texto_excerpt = normalizar_espacos(BeautifulSoup(excerpt_html, "html.parser").get_text(" "))

        descricao_base = texto_completo or texto_excerpt or titulo
        descricao = descricao_base[:260] + ("..." if len(descricao_base) > 260 else "")

        cat_ids = [int(c) for c in (post.get("categories") or [])]
        cat_slugs = [
            str(categorias_by_id[cid].get("slug", "")).lower()
            for cid in cat_ids
            if cid in categorias_by_id
        ]

        status = self._resolver_status(cat_slugs, status_coleta)
        abrangencia = self.abrangencia_padrao
        if any(s in self.international_slugs for s in cat_slugs) or re.search(
            r"\b(internacional|transnacional|confap|mobility|mobilidade|europa|alemanha|italy|daad|msca)\b",
            remover_acentos(titulo),
        ):
            abrangencia = "internacional"

        subtipo = classificar_subtipo(titulo, categorias_slugs=cat_slugs, tipo="fomento")
        texto_classificacao = f"{titulo} {texto_completo[:1200]} {' '.join(cat_slugs)}"
        categorias = classificar_categorias(
            texto_classificacao,
            tipo="fomento",
            subtipo=subtipo,
            abrangencia=abrangencia,
        )
        modalidades = extrair_modalidades(f"{titulo} {texto_completo[:1200]}")
        numero_edital = extrair_numero_edital(f"{titulo} {texto_completo[:300]}")
        anexos = self._extrair_anexos_html(soup, link)

        # Extração preliminar de metadados direto do texto da página HTML (antes do PDF)
        meta_pagina = extrair_metadados_texto_pdf(f"{titulo}\n{texto_completo}")

        data_pub = str(post.get("date", ""))[:10] or None
        data_mod = str(post.get("modified", ""))[:10] or None

        return Edital(
            id=gerar_id(self.fonte, link, titulo),
            titulo=titulo,
            descricao=descricao,
            link=link,
            uf=self.uf,
            categorias=categorias,
            tipo="fomento",
            subtipo=subtipo,
            fonte=self.fonte,
            orgao=self.orgao,
            status=status,
            numero_edital=numero_edital,
            data_publicacao=data_pub,
            data_atualizacao=data_mod,
            prazo_submissao=meta_pagina.get("prazo_submissao"),
            valor_fomento=meta_pagina.get("valor_fomento"),
            elegibilidade=list(meta_pagina.get("elegibilidade") or []),
            modalidades=modalidades,
            abrangencia=abrangencia,
            anexos=anexos,
            pdf_extraido=False,
        )

    def coletar(self, include_closed: bool = False) -> list[Edital]:
        categorias_by_id = self._carregar_categorias_wp()
        slug_to_id = {
            str(cat.get("slug", "")).lower(): cid
            for cid, cat in categorias_by_id.items()
        }

        posts_por_id: dict[int, tuple[dict[str, Any], str]] = {}

        # Coleta primeiro categorias ativas (maior prioridade) e depois encerradas (se solicitado)
        itens_ordenados = sorted(
            self.category_status_map.items(),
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

        editais = [
            self._converter_post(post, categorias_by_id, status_coleta)
            for post, status_coleta in posts_por_id.values()
        ]
        editais.sort(key=lambda e: e.data_publicacao or "", reverse=True)
        return editais
