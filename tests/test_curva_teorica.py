from datetime import date
from decimal import Decimal
import unittest

from app.db.models import Lote
from app.engine.curva_teorica import calcular_pu_teorico, contar_dias_uteis, eh_dia_util


class TestCurvaTeorica(unittest.TestCase):
    def setUp(self):
        # Caso de teste real de regressão - Protocolo 93876810 (Tesouro IPCA+ 2040)
        self.lote_93876810 = Lote(
            titulo="Tesouro IPCA+ 2040",
            data_compra=date(2026, 1, 9),
            quantidade=Decimal("7.21"),
            pu_compra=Decimal("1664.89"),
            taxa_contratada=Decimal("7.23"),
            valor_investido=Decimal("12003.85"),
            protocolo_origem="93876810",
        )

    def test_dias_uteis_feriados_e_fins_de_semana(self):
        # Sábado (10/01/2026) e Domingo (11/01/2026) não são dias úteis
        self.assertFalse(eh_dia_util(date(2026, 1, 10)))
        self.assertFalse(eh_dia_util(date(2026, 1, 11)))
        # Sexta-feira 09/01/2026 é dia útil
        self.assertTrue(eh_dia_util(date(2026, 1, 9)))
        # Segunda-feira 12/01/2026 é dia útil
        self.assertTrue(eh_dia_util(date(2026, 1, 12)))
        
        # Entre 09/01/2026 (sexta) e 12/01/2026 (segunda), há 1 dia útil de intervalo (a própria segunda)
        du = contar_dias_uteis(date(2026, 1, 9), date(2026, 1, 12))
        self.assertEqual(du, 1)

    def test_pu_teorico_na_data_da_compra(self):
        # Na mesma data da compra (du = 0), o PU teórico deve ser igual ao PU de compra
        pu_0 = calcular_pu_teorico(self.lote_93876810, date(2026, 1, 9))
        self.assertEqual(pu_0, Decimal("1664.890000"))

    def test_pu_teorico_capitalizacao_taxa_contratada(self):
        # Em 252 dias úteis de carrego puro (sem alteração de VNA), o PU deve crescer exatamente pela taxa contratada (7.23%)
        # Simulando uma data que esteja exatamente a 252 dias úteis de distância ou testando com fator artificial
        # 1664.89 * 1.0723 = 1785.261547
        pu_base = float(self.lote_93876810.pu_compra) * (1 + float(self.lote_93876810.taxa_contratada) / 100)
        self.assertAlmostEqual(pu_base, 1785.261547, places=4)
        
        # Testando em 13/07/2026 (129 dias úteis)
        pu_129 = calcular_pu_teorico(self.lote_93876810, date(2026, 7, 13))
        self.assertEqual(pu_129, Decimal("1725.458849"))
        
    def test_pu_teorico_com_vna(self):
        # Se houver variação no fator VNA acumulado (ex: inflação acumulou 1.02)
        pu_com_vna = calcular_pu_teorico(
            self.lote_93876810,
            date(2026, 7, 13),
            fator_vna_acumulado=Decimal("1.02")
        )
        # 1725.458849 * 1.02 = 1759.968026
        self.assertEqual(pu_com_vna, Decimal("1759.968026"))


if __name__ == "__main__":
    unittest.main()
