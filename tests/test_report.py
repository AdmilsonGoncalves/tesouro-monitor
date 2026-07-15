import io
from datetime import date
from decimal import Decimal
import unittest

import openpyxl
from sqlalchemy import select

from app.db.models import AlertaEnviado, EstadoCiclo, Lote, PrecoDiario, TituloMonitorado
from app.db.session import get_session
from app.report.grafico import gerar_grafico_curvas
from app.report.planilha import gerar_planilha_diaria


class TestReport(unittest.TestCase):
    def setUp(self):
        self.titulo = "TESTE_REPORT_2040"
        self.data_hoje = date(2026, 7, 14)
        self.tearDown()

        with get_session() as session:
            tit = session.get(TituloMonitorado, self.titulo)
            if not tit:
                tit = TituloMonitorado(titulo=self.titulo, data_vencimento=date(2040, 8, 15), ativo=True)
                session.add(tit)

            # Criar lote aberto
            lote = Lote(
                titulo=self.titulo,
                data_compra=date(2026, 1, 10),
                quantidade=Decimal("10.00"),
                pu_compra=Decimal("1000.00"),
                taxa_contratada=Decimal("7.00"),
                valor_investido=Decimal("10000.00"),
                status="aberto"
            )
            session.add(lote)

            # Criar histórico de cotações de fechamento
            for dias, pu in [(0, "1000.00"), (30, "1020.00"), (60, "1030.00"), (185, "1080.00")]:
                session.add(PrecoDiario(
                    titulo=self.titulo,
                    data_base=date(2026, 1, 10) + date.resolution * dias,
                    pu_venda=Decimal(pu),
                    fonte="teste"
                ))
            session.commit()

    def tearDown(self):
        with get_session() as session:
            for al in session.execute(select(AlertaEnviado).where(AlertaEnviado.titulo == self.titulo)).scalars().all():
                session.delete(al)
            for p in session.execute(select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)).scalars().all():
                session.delete(p)
            for l in session.execute(select(Lote).where(Lote.titulo == self.titulo)).scalars().all():
                session.delete(l)
            est = session.get(EstadoCiclo, self.titulo)
            if est:
                session.delete(est)
            tit = session.get(TituloMonitorado, self.titulo)
            if tit:
                session.delete(tit)
            session.commit()

    def test_gerar_grafico_curvas_png(self):
        png_bytes = gerar_grafico_curvas(self.titulo, data_ref=self.data_hoje)
        self.assertIsInstance(png_bytes, bytes)
        self.assertGreater(len(png_bytes), 100)
        # Assinatura mágica de arquivo PNG
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))

    def test_gerar_planilha_diaria_xlsx(self):
        xlsx_bytes = gerar_planilha_diaria(self.titulo, data_ref=self.data_hoje)
        self.assertIsInstance(xlsx_bytes, bytes)
        self.assertGreater(len(xlsx_bytes), 1000)
        # Assinatura mágica de arquivo ZIP (xlsx)
        self.assertTrue(xlsx_bytes.startswith(b"PK\x03\x04"))

        # Carregar na memória para checar estrutura das abas
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        self.assertEqual(wb.sheetnames, ["Posições", "Consolidado", "Histórico de Curva"])
        
        ws_pos = wb["Posições"]
        # Checar que o cabeçalho e pelo menos a linha do nosso lote estão presentes
        self.assertGreaterEqual(ws_pos.max_row, 2)
        wb.close()


if __name__ == "__main__":
    unittest.main()
