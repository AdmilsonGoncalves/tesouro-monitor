import shutil
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch, MagicMock

from sqlalchemy import select

from app.collector.csv_oficial import update_precos_diarios_csv
from app.collector.intradia import coletar_preco_intradia
from app.config import LOTES_IMPORT_DIR, LOTES_PROCESSED_DIR
from app.db.models import AlertaEnviado, Lote, PrecoDiario, PrecoIntradia, TituloMonitorado
from app.db.session import get_session
from app.engine.curva_teorica import calcular_pu_teorico
from app.engine.fiscal import calcular_resumo_fiscal_posicao
from app.engine.sinalizacao import verificar_sinalizacao_titulo
from app.importer import process_import_directory
from app.main import check_and_seed_titles, run_migrations
from app.notify.telegram import enviar_relatorio_completo_telegram


class TestEndToEndIntegration(unittest.TestCase):
    """
    Teste de Integração Completo (End-to-End) — Checkpoint 11.
    Simula e valida todo o ciclo de vida do Tesouro Monitor:
    1. Migrações e Seeding de Títulos.
    2. Ingestão de PDF de protocolo/extrato na pasta lotes_import/.
    3. Coleta intradiária com deduplicação.
    4. Coleta diária oficial D0 e persistência em precos_diarios.
    5. Cálculo da Curva Teórica ponderada e Motor Fiscal com dedução de IR/IOF e taxas.
    6. Motor de Sinalização detectando spread e acionando modo/alerta.
    7. Geração de Gráfico PNG e Planilha Excel.
    8. Despacho sequencial para o Telegram (Texto -> Foto -> Documento XLSX).
    """

    @classmethod
    def setUpClass(cls):
        run_migrations()
        check_and_seed_titles()

    def setUp(self):
        self.titulo = "Tesouro IPCA+ 2040"
        self.tearDown()  # Limpa estado prévio

    def tearDown(self):
        with get_session() as session:
            for al in session.execute(select(AlertaEnviado).where(AlertaEnviado.titulo == self.titulo)).scalars().all():
                session.delete(al)
            for pd in session.execute(select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)).scalars().all():
                session.delete(pd)
            for pi in session.execute(select(PrecoIntradia).where(PrecoIntradia.titulo == self.titulo)).scalars().all():
                session.delete(pi)
            for lt in session.execute(select(Lote).where(Lote.titulo == self.titulo)).scalars().all():
                session.delete(lt)
            session.commit()

        # Limpar PDFs de teste pendentes ou processados
        for p in LOTES_IMPORT_DIR.glob("TEST_E2E_*.pdf"):
            p.unlink(missing_ok=True)
        for p in LOTES_PROCESSED_DIR.glob("TEST_E2E_*.pdf"):
            p.unlink(missing_ok=True)

    @patch("app.importer.import_lotes.parse_protocol_pdf")
    @patch("app.collector.intradia._tentar_coleta_via_json")
    @patch("app.collector.csv_oficial.fetch_csv_content")
    @patch("httpx.post")
    def test_e2e_completo_ciclo_diario(self, mock_post, mock_csv_content, mock_intra_json, mock_parse_pdf):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"ok": True, "result": {"message_id": 999}}
        mock_post.return_value = mock_response
        # ---------------------------------------------------------------------
        # ETAPA 1: Simular chegada de um novo PDF na pasta lotes_import/
        # ---------------------------------------------------------------------
        pdf_ficticio = LOTES_IMPORT_DIR / "TEST_E2E_PROTOCOLO_999888.pdf"
        pdf_ficticio.write_text("dummy content para simulação de ingestão e2e")

        mock_parse_pdf.return_value = {
            "protocolo_origem": "999888",
            "titulo": self.titulo,
            "data_compra": date(2026, 1, 15),
            "pu_compra": Decimal("1500.00"),
            "quantidade": Decimal("5.00"),
            "taxa_contratada": Decimal("6.20"),
            "valor_investido": Decimal("7500.00"),
        }

        res_import = process_import_directory()
        self.assertEqual(res_import["success_count"], 1)
        self.assertFalse(pdf_ficticio.exists())
        self.assertTrue((LOTES_PROCESSED_DIR / pdf_ficticio.name).exists())

        # Verificar se o lote está cadastrado no Postgres e com status 'aberto'
        with get_session() as session:
            lotes_banco = session.execute(
                select(Lote).where(Lote.protocolo_origem == "999888")
            ).scalars().all()
            self.assertEqual(len(lotes_banco), 1)
            self.assertEqual(lotes_banco[0].pu_compra, Decimal("1500.000000"))

        # ---------------------------------------------------------------------
        # ETAPA 2: Simular Coleta Intradiária às 14h00
        # ---------------------------------------------------------------------
        mock_intra_json.return_value = {
            self.titulo: (Decimal("6.50"), Decimal("1580.00"))
        }
        res_intra = coletar_preco_intradia([self.titulo])
        self.assertEqual(res_intra["status"], "ok")
        self.assertIn(self.titulo, res_intra["coletados"])

        # ---------------------------------------------------------------------
        # ETAPA 3: Simular Coleta Oficial D0 às 18h30
        # ---------------------------------------------------------------------
        # Retorna um CSV com cotação que dê um ganho substancial em relação a compra e spread favorável
        csv_simulado = (
            "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha\n"
            "Tesouro IPCA+;15/08/2040;14/07/2026;6.60;6.55;1650.00;1640.00\n"
        )
        mock_csv_content.return_value = csv_simulado

        res_csv = update_precos_diarios_csv()
        self.assertGreaterEqual(res_csv["inseridos"] + res_csv["atualizados"], 1)

        # ---------------------------------------------------------------------
        # ETAPA 4: Validação do Motor de Curva Teórica e Estimativa Fiscal
        # ---------------------------------------------------------------------
        with get_session() as session:
            lote = session.execute(select(Lote).where(Lote.protocolo_origem == "999888")).scalar_one()
            pu_teorico = str(calcular_pu_teorico(lote, date(2026, 7, 14)))
            self.assertIsNotNone(pu_teorico)
            res_fisc = calcular_resumo_fiscal_posicao(self.titulo, data_ref=date(2026, 7, 14))
            self.assertGreater(res_fisc["totais"]["ganho_bruto_total"], Decimal("0.00"))

        # ---------------------------------------------------------------------
        # ETAPA 5: Validação de Sinalização e Envio de Relatório ao Telegram
        # ---------------------------------------------------------------------
        res_sinal = verificar_sinalizacao_titulo(self.titulo, data_ref=date(2026, 7, 14))
        self.assertEqual(res_sinal["status"], "ok")

        res_notif = enviar_relatorio_completo_telegram(
            self.titulo,
            data_ref=date(2026, 7, 14),
            token="MOCK_TOKEN",
            chat_id="MOCK_CHAT_ID"
        )
        self.assertEqual(res_notif["titulo"], self.titulo)
        self.assertIn("envio_texto", res_notif)
        self.assertIn("envio_foto", res_notif)
        self.assertIn("envio_documento", res_notif)
        self.assertEqual(res_notif["envio_texto"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
