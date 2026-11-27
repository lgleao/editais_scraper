"""Testes unitários do conector FAPEAL com payloads simulados da WP REST API e fallback HTML."""

import unittest

from bs4 import BeautifulSoup

from scrapers.fapeal import FAPEALScraper


FAKE_CATEGORIES = [
    {"id": 46, "slug": "editais", "name": "Editais"},
    {"id": 61, "slug": "chamadas-abertas", "name": "Chamadas Abertas"},
    {"id": 48, "slug": "editais-vigentes", "name": "Editais Vigentes"},
    {"id": 47, "slug": "editais-encerrados", "name": "Editais Encerrados"},
    {"id": 1302, "slug": "internacional", "name": "Internacional"},
    {"id": 59, "slug": "resultados", "name": "Resultados"},
    {"id": 1083, "slug": "204", "name": "2024"},
    {"id": 1676, "slug": "2026", "name": "2026"},
]

FAKE_POSTS_ABERTAS = [
    {
        "id": 158933,
        "date": "2026-11-12T17:00:55",
        "modified": "2026-11-14T10:00:00",
        "link": "https://www.fapeal.br/2026/11/edital-centelha-3-al/",
        "categories": [1676, 61, 46, 48],
        "title": {"rendered": "Edital Nº 06/2026 &#8211; PNAGEI Centelha 3 Alagoas"},
        "excerpt": {"rendered": "<p>Programa Centelha 3 Alagoas</p>"},
        "content": {
            "rendered": """
            <p>Edital Nº 06/2026 – Programa Centelha 3 Alagoas.</p>
            <a href="https://www.fapeal.br/wp-content/uploads/2026/11/Resultado-Final-Fase-1.pdf">Resultado Final - Fase 1</a>
            <a href="https://www.fapeal.br/wp-content/uploads/2026/10/Edital-06-2026-2a-Retificacao.pdf">Retificação de Cronograma - 23/10/26</a>
            <a href="https://www.fapeal.br/wp-content/uploads/2026/05/Edital-06-2026-Original.pdf">Chamada original</a>
            """
        },
    },
    {
        "id": 160081,
        "date": "2026-09-29T17:00:53",
        "modified": "2026-09-29T17:00:53",
        "link": "https://www.fapeal.br/2026/09/resultado-preliminar-1-centelha/",
        "categories": [61, 46],
        "title": {"rendered": "Resultado Preliminar Fase 1 &#8211; Centelha"},
        "excerpt": {"rendered": ""},
        "content": {
            "rendered": '<a href="https://www.fapeal.br/wp-content/uploads/2026/09/Resultado.pdf">Resultado Preliminar</a>'
        },
    },
]

FAKE_POSTS_INTERNACIONAL = [
    {
        "id": 160500,
        "date": "2026-06-10T12:00:00",
        "modified": "2026-06-10T12:00:00",
        "link": "https://www.fapeal.br/2026/06/bolsas-doutorado-alemanha/",
        "categories": [1302, 46, 48],
        "title": {"rendered": "Bolsas para doutorandos na Alemanha DAAD/Confap"},
        "excerpt": {"rendered": "<p>Bolsas de mobilidade internacional.</p>"},
        "content": {"rendered": "<p>Submissão de propostas até 30/12/2026.</p>"},
    }
]

FAKE_HTML_FALLBACK = """
<html><body><main>
  <h3 class="widget-title">Chamadas Abertas</h3>
  <h3 class="sow-carousel-item-title">
    <a href="https://www.fapeal.br/2026/11/edital-centelha-3-al/">Edital Nº 06/2026 – Centelha 3 Alagoas</a>
  </h3>
  <h3 class="widget-title">Chamadas Internacionais</h3>
  <h3 class="sow-carousel-item-title">
    <a href="https://www.fapeal.br/2026/06/mobility-italy/">Mobility Confap Italy 2026</a>
  </h3>
</main></body></html>
"""


class FakeFAPEALScraper(FAPEALScraper):
    def __init__(self, fail_api: bool = False):
        super().__init__()
        self.fail_api = fail_api

    def get_json(self, url, params=None):
        if self.fail_api:
            raise RuntimeError("API indisponível")
        if url.endswith("/categories"):
            return FAKE_CATEGORIES, {"X-WP-TotalPages": "1"}
        cid = (params or {}).get("categories")
        if cid == 61:
            return FAKE_POSTS_ABERTAS, {"X-WP-TotalPages": "1"}
        if cid == 1302:
            return FAKE_POSTS_INTERNACIONAL, {"X-WP-TotalPages": "1"}
        return [], {"X-WP-TotalPages": "1"}

    def get_soup(self, url, params=None):
        return BeautifulSoup(FAKE_HTML_FALLBACK, "html.parser")


class TestFAPEALScraper(unittest.TestCase):
    def test_coleta_wp_api_e_priorizacao_pdfs(self):
        scraper = FakeFAPEALScraper()
        editais = scraper.coletar(include_closed=False)
        self.assertEqual(len(editais), 3)

        centelha = next(e for e in editais if "Centelha 3" in e.titulo)
        self.assertEqual(centelha.fonte, "FAPEAL")
        self.assertEqual(centelha.uf, "AL")
        self.assertEqual(centelha.status, "aberto")
        self.assertEqual(centelha.numero_edital, "06/2026")
        self.assertEqual(centelha.subtipo, "edital")
        self.assertEqual(len(centelha.anexos), 3)

        # Retificação deve ser priorizada antes do edital original, ignorando lista de resultado
        pdfs_prioritarios = FAPEALScraper.selecionar_pdfs_prioritarios(centelha)
        self.assertEqual(len(pdfs_prioritarios), 2)
        self.assertIn("2a-Retificacao", pdfs_prioritarios[0])
        self.assertIn("Original", pdfs_prioritarios[1])

        resultado = next(e for e in editais if "Resultado Preliminar" in e.titulo)
        self.assertEqual(resultado.subtipo, "resultado")
        self.assertIn("resultados", resultado.categorias)

        daad = next(e for e in editais if "DAAD" in e.titulo)
        self.assertEqual(daad.abrangencia, "internacional")
        self.assertIn("internacional", daad.categorias)
        self.assertEqual(daad.prazo_submissao, "2026-12-30")

    def test_fallback_html_quando_api_falha(self):
        scraper = FakeFAPEALScraper(fail_api=True)
        editais = scraper.coletar()
        self.assertEqual(len(editais), 2)
        self.assertEqual(editais[0].status, "aberto")
        self.assertEqual(editais[1].abrangencia, "internacional")


if __name__ == "__main__":
    unittest.main()
