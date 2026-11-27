"""Testes unitários offline do extrator de metadados de PDFs de editais."""

from datetime import date
import unittest

from scrapers.pdf_extractor import extrair_metadados_texto_pdf


TEXTO_EDITAL_CENTELHA = """
Edital FAPEAL nº 06/2026
Programa Nacional de Apoio à Geração de Empreendimentos Inovadores
Programa Centelha 3 Alagoas - FAPEAL/SECTI-AL/SEBRAE-AL
2ª Retificação

3. RECURSOS FINANCEIROS
O valor global destinado a este Edital é de R$ 2.500.000,00 (dois milhões e quinhentos mil reais),
com limite por proposta de até R$
80.000,00 em subvenção econômica.

4. ELEGIBILIDADE E REQUISITOS DO PROPONENTE
Destina-se a empreendedores, startups e pesquisadores vinculados a ICT em Alagoas,
bem como micro e pequenas empresas sediadas no Estado.

9. CRONOGRAMA
Lançamento do Edital: 28/05/2026
Submissão de propostas (Fase 1): de 28/05/2026 a 17/08/2026
Submissão de propostas (Fase 2): de 13/11/2026 a 10/12/2026
Resultado Final: 29/01/2027
"""

TEXTO_EDITAL_FLUXO_CONTINUO = """
Edital de Apoio à Participação em Eventos Científicos
Recebimento em fluxo contínuo durante o exercício de 2026.
Valor da bolsa mensal de R$ 3.100,00/mês para doutorandos e mestrandos.
Elegibilidade: professores e docentes com título de doutor.
"""


class TestPDFExtractor(unittest.TestCase):
    def test_extracao_completa_edital_fapeal(self):
        meta = extrair_metadados_texto_pdf(
            TEXTO_EDITAL_CENTELHA,
            referencia_hoje=date(2026, 11, 20),
        )
        self.assertEqual(meta["prazo_submissao"], "2026-12-10")
        self.assertEqual(meta["valor_fomento"], "R$ 2.500.000,00")
        self.assertIn("Startups / Empreendedores", meta["elegibilidade"])
        self.assertIn("Pesquisadores (ICT)", meta["elegibilidade"])
        self.assertIn("Empresas / MEI", meta["elegibilidade"])

    def test_fluxo_continuo_e_bolsa_mensal(self):
        meta = extrair_metadados_texto_pdf(TEXTO_EDITAL_FLUXO_CONTINUO)
        self.assertEqual(meta["prazo_submissao"], "Fluxo contínuo")
        self.assertEqual(meta["valor_fomento"], "R$ 3.100,00/mês")
        self.assertIn("Doutores", meta["elegibilidade"])
        self.assertIn("Doutorandos", meta["elegibilidade"])
        self.assertIn("Docentes / Professores", meta["elegibilidade"])

    def test_quebra_de_linha_apos_cifrao(self):
        texto = "Apoio financeiro no teto de R$\n45.000,00 por projeto. Inscrições até 15 de outubro de 2026."
        meta = extrair_metadados_texto_pdf(texto, referencia_hoje=date(2026, 9, 1))
        self.assertEqual(meta["valor_fomento"], "R$ 45.000,00")
        self.assertEqual(meta["prazo_submissao"], "2026-10-15")


if __name__ == "__main__":
    unittest.main()
