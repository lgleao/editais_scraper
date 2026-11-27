"""Testes do PCI Concursos, deduplicação global e pipeline stale-while-revalidate."""

import json
import os
import tempfile
import unittest

import scraper as orchestrator
from scrapers.base import BaseScraper
from scrapers.models import Edital, gerar_id
from scrapers.pci_concursos import extrair_metadados_pci
from scrapers.registry import resolver_fontes


class FakeOKScraper(BaseScraper):
    slug = "ok"
    fonte = "FAPEAL"
    orgao = "FAPEAL"
    uf = "AL"

    def coletar(self, include_closed: bool = False):
        link = "https://www.fapeal.br/2026/11/edital-1/"
        e1 = Edital(
            id=gerar_id("FAPEAL", link),
            titulo="Edital 01/2026 FAPEAL",
            descricao="Chamada de pesquisa",
            link=link,
            uf="AL",
            categorias=["pesquisa"],
            tipo="fomento",
            subtipo="edital",
            fonte="FAPEAL",
            orgao="FAPEAL",
            status="aberto",
        )
        # Duplicata proposital com trailing slash diferente
        e2 = Edital(
            id=gerar_id("FAPEAL", "https://www.fapeal.br/2026/11/edital-1"),
            titulo="Edital 01/2026 FAPEAL",
            descricao="Chamada de pesquisa",
            link="https://www.fapeal.br/2026/11/edital-1",
            uf="AL",
            categorias=["pesquisa"],
            tipo="fomento",
            subtipo="edital",
            fonte="FAPEAL",
            orgao="FAPEAL",
            status="vigente",
        )
        return [e1, e2]


class FakeFailingScraper(BaseScraper):
    slug = "fail"
    fonte = "CONFAP"
    orgao = "CONFAP"
    uf = "Nacional/Geral"

    def coletar(self, include_closed: bool = False):
        raise ConnectionError("Timeout simulado")


class TestPCIAndPipeline(unittest.TestCase):
    def test_pci_vagas_milhar_e_data(self):
        salario, vagas, prazo = extrair_metadados_pci(
            "27.279 vagas até R$ 4.370,00 Recenseador Fundamental \n 25/11/2026"
        )
        self.assertEqual(salario, "R$ 4.370,00")
        self.assertEqual(vagas, "27.279")
        self.assertEqual(prazo, "2026-11-25")

        salario2, vagas2, prazo2 = extrair_metadados_pci("Cadastro de reserva Vários Cargos")
        self.assertEqual(salario2, "Não informado")
        self.assertEqual(vagas2, "CR")
        self.assertIsNone(prazo2)

    def test_resolver_fontes_aliases(self):
        self.assertEqual(resolver_fontes("fapeal"), ["fapeal"])
        self.assertIn("fapeal", resolver_fontes("faps"))
        self.assertNotIn("pci", resolver_fontes("faps"))
        self.assertIn("pci", resolver_fontes("all"))
        with self.assertRaises(ValueError):
            resolver_fontes("inexistente")

    def test_pipeline_deduplicacao_e_stale_while_revalidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_json = os.path.join(tmp, "editais.json")
            meta_json = os.path.join(tmp, "meta.json")
            cache_json = os.path.join(tmp, "pdf_cache.json")

            # Pré-popula editais.json com 1 registro anterior da CONFAP (que vai falhar)
            confap_antigo = Edital(
                id=gerar_id("CONFAP", "https://confap.org.br/pt/editais/120/msca"),
                titulo="Chamada MSCA 2026",
                descricao="Apoio complementar",
                link="https://confap.org.br/pt/editais/120/msca",
                uf="Nacional/Geral",
                categorias=["internacional"],
                tipo="fomento",
                subtipo="chamada",
                fonte="CONFAP",
                orgao="CONFAP",
                status="aberto",
            )
            with open(out_json, "w", encoding="utf-8") as f:
                json.dump([confap_antigo.to_dict()], f)

            fake_reg = {"ok": FakeOKScraper, "fail": FakeFailingScraper}
            editais, meta = orchestrator.executar_pipeline(
                fontes=["ok", "fail"],
                output_path=out_json,
                meta_path=meta_json,
                pdf_cache_path=cache_json,
                no_pdf=True,
                registry=fake_reg,
            )

            # 1 FAPEAL (deduplicado) + 1 CONFAP (preservado via stale-while-revalidate)
            self.assertEqual(len(editais), 2)
            self.assertEqual(meta["por_fonte"]["FAPEAL"], 1)
            self.assertEqual(meta["por_fonte"]["CONFAP"], 1)
            self.assertEqual(meta["fontes_execucao"]["CONFAP"]["status"], "erro_cache_preservado")
            # FAPEAL aberta preservada no desempate de deduplicação
            fapeal = next(e for e in editais if e.fonte == "FAPEAL")
            self.assertEqual(fapeal.status, "aberto")


if __name__ == "__main__":
    unittest.main()
