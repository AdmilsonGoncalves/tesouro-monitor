from datetime import date, timedelta
from decimal import Decimal
import unittest

from app.db.models import Lote
from app.engine.fiscal import (
    obter_aliquota_ir,
    obter_aliquota_iof,
    estimar_impostos_e_taxas,
)


class TestFiscal(unittest.TestCase):
    def test_aliquotas_ir(self):
        self.assertEqual(obter_aliquota_ir(10), Decimal("0.225"))
        self.assertEqual(obter_aliquota_ir(180), Decimal("0.225"))
        self.assertEqual(obter_aliquota_ir(181), Decimal("0.20"))
        self.assertEqual(obter_aliquota_ir(360), Decimal("0.20"))
        self.assertEqual(obter_aliquota_ir(361), Decimal("0.175"))
        self.assertEqual(obter_aliquota_ir(720), Decimal("0.175"))
        self.assertEqual(obter_aliquota_ir(721), Decimal("0.15"))
        self.assertEqual(obter_aliquota_ir(1000), Decimal("0.15"))

    def test_aliquotas_iof(self):
        self.assertEqual(obter_aliquota_iof(1), Decimal("0.96"))
        self.assertEqual(obter_aliquota_iof(15), Decimal("0.50"))
        self.assertEqual(obter_aliquota_iof(29), Decimal("0.03"))
        self.assertEqual(obter_aliquota_iof(30), Decimal("0.00"))
        self.assertEqual(obter_aliquota_iof(45), Decimal("0.00"))

    def test_estimativa_impostos_lote_com_iof_e_ir(self):
        # Lote comprado há 15 dias corridos (IOF = 50%, IR = 22.5%)
        # Quantidade = 10, PU compra = 1000 -> Investido = 10.000
        # PU atual = 1100 -> Bruto atual = 11.000 -> Ganho bruto = 1.000
        data_compra = date(2026, 6, 29)
        data_ref = date(2026, 7, 14)  # 15 dias corridos
        
        lote = Lote(
            titulo="IPCA+ 2040",
            data_compra=data_compra,
            quantidade=Decimal("10.00"),
            pu_compra=Decimal("1000.00"),
            taxa_contratada=Decimal("7.00"),
            valor_investido=Decimal("10000.00"),
            status="aberto"
        )
        
        res = estimar_impostos_e_taxas(lote, pu_atual=Decimal("1100.00"), data_ref=data_ref)
        
        self.assertEqual(res["dias_corridos"], 15)
        self.assertEqual(res["valor_bruto_atual"], Decimal("11000.00"))
        self.assertEqual(res["ganho_bruto"], Decimal("1000.00"))
        
        # IOF: 50% de 1.000 = 500,00
        self.assertEqual(res["valor_iof"], Decimal("500.00"))
        
        # Base IR: 1.000 - 500 = 500. IR 22.5% de 500 = 112,50
        self.assertEqual(res["valor_ir"], Decimal("112.50"))
        
        # Custódia B3: valor base 11.000 * ((1 + 0.0020)^(du/252) - 1) -> du é aprox 11 dias úteis
        # Deve ser pequena mas positiva (> 0)
        self.assertGreaterEqual(res["valor_custodia_b3"], Decimal("0.00"))
        
        # Líquido estimado deve ser bruto - iof - ir - custodia
        esperado_liquido = res["valor_bruto_atual"] - res["valor_iof"] - res["valor_ir"] - res["valor_custodia_b3"]
        self.assertEqual(res["valor_liquido_estimado"], esperado_liquido)

    def test_estimativa_sem_ganho(self):
        # Lote em prejuízo ou zero ganho (pu_atual < pu_compra)
        lote = Lote(
            titulo="IPCA+ 2040",
            data_compra=date(2026, 1, 1),
            quantidade=Decimal("5.00"),
            pu_compra=Decimal("1500.00"),
            taxa_contratada=Decimal("7.00"),
            valor_investido=Decimal("7500.00"),
            status="aberto"
        )
        res = estimar_impostos_e_taxas(lote, pu_atual=Decimal("1400.00"), data_ref=date(2026, 7, 14))
        self.assertLess(res["ganho_bruto"], Decimal("0.00"))
        self.assertEqual(res["valor_iof"], Decimal("0.00"))
        self.assertEqual(res["valor_ir"], Decimal("0.00"))


if __name__ == "__main__":
    unittest.main()
