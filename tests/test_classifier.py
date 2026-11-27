"""Testes unitários do classificador, normalização sem acentos e extração de número de edital."""

import unittest

from scrapers.classifier import (
    classificar_anexo,
    classificar_categorias,
    classificar_subtipo,
    extrair_data_iso,
    extrair_modalidades,
    extrair_numero_edital,
    remover_acentos,
)


class TestClassifier(unittest.TestCase):
    def test_remover_acentos(self):
        self.assertEqual(remover_acentos("Inovação, Saúde e Educação"), "inovacao, saude e educacao")

    def test_extrair_numero_edital(self):
        self.assertEqual(
            extrair_numero_edital("Edital Nº 06/2026 – PNAGEI Centelha 3 Alagoas"),
            "06/2026",
        )
        self.assertEqual(
            extrair_numero_edital("Edital 01/2026 Edufal/Fapeal – Publicação de Teses"),
            "01/2026",
        )
        self.assertEqual(
            extrair_numero_edital("EDITAL FAPITEC/SE/SEMAC Nº 14/2026"),
            "14/2026",
        )
        self.assertIsNone(extrair_numero_edital("Chamada transnacional sem numeração"))

    def test_extrair_data_iso(self):
        self.assertEqual(extrair_data_iso("Inscrições até 25/11/2026"), "2026-11-25")
        self.assertEqual(extrair_data_iso("Retificação - 23/10/26"), "2026-10-23")
        self.assertIsNone(extrair_data_iso("Data inválida 32/13/2026"))

    def test_classificar_anexo(self):
        self.assertEqual(classificar_anexo("2ª Retificação de Cronograma", "ret.pdf"), "retificacao")
        self.assertEqual(classificar_anexo("Resultado Final - Fase 1", "lista.pdf"), "resultado")
        self.assertEqual(classificar_anexo("Chamada original", "edital-06-2026.pdf"), "edital")
        self.assertEqual(classificar_anexo("Formulário de Inscrição", "form.pdf"), "formulario")

    def test_classificar_subtipo_fapeal(self):
        self.assertEqual(
            classificar_subtipo("Resultado Preliminar Fase 1 – Centelha", ["chamadas-abertas"]),
            "resultado",
        )
        self.assertEqual(
            classificar_subtipo("Lista de Consultores AD HOC – Credenciados (Abril)", ["chamadas-abertas"]),
            "aviso",
        )
        self.assertEqual(
            classificar_subtipo("Edital Nº 06/2026 – PNAGEI Centelha 3 Alagoas", ["chamadas-abertas"]),
            "edital",
        )
        self.assertEqual(
            classificar_subtipo("Bolsas para doutorandos na Alemanha DAAD/Confap", ["internacional"]),
            "bolsa",
        )

    def test_categorias_com_acentos_concursos_e_fomento(self):
        cats_concurso = classificar_categorias(
            "Secretaria de Saúde abre concurso para Educação e Segurança", tipo="concurso"
        )
        self.assertIn("saude", cats_concurso)
        self.assertIn("educacao", cats_concurso)
        self.assertIn("seguranca", cats_concurso)

        cats_fomento = classificar_categorias(
            "Edital Centelha 3 - Inovação, Subvenção Econômica e Bolsas de Pesquisa",
            tipo="fomento",
            subtipo="edital",
            abrangencia="estadual",
        )
        self.assertIn("inovacao", cats_fomento)
        self.assertIn("bolsas", cats_fomento)
        self.assertIn("pesquisa", cats_fomento)

        modalidades = extrair_modalidades(
            "Programa Centelha 3 Alagoas - subvenção econômica e bolsas de extensão inovadora"
        )
        self.assertIn("Subvenção Econômica", modalidades)
        self.assertIn("Bolsa de Pesquisa / DTI", modalidades)


if __name__ == "__main__":
    unittest.main()
