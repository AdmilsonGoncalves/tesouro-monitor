import tempfile
import unittest
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import Base, Lote, TituloMonitorado
from app.importer.import_lotes import _aplicar_resgate_fifo, import_pdf_lotes, parse_protocol_pdf


class TestImportLotes(unittest.TestCase):
    def test_parse_protocol_pdf_compra(self):
        pdf_compra = Path("lotes_import/processed/Protocolo (103385763) - Tesouro Direto.pdf")
        if not pdf_compra.exists():
            self.skipTest(f"Arquivo de teste não encontrado: {pdf_compra}")
        res = parse_protocol_pdf(pdf_compra)
        self.assertEqual(res["tipo_operacao"], "compra")
        self.assertEqual(res["protocolo_origem"], "103385763")
        self.assertEqual(res["titulo"], "Tesouro IPCA+ 2040")
        self.assertEqual(res["quantidade"], Decimal("1.00"))

    def test_parse_protocol_pdf_investimento_programado(self):
        pdf_prog = Path("lotes_import/processed/Protocolo (99058616) - Tesouro Direto.pdf")
        if not pdf_prog.exists():
            self.skipTest(f"Arquivo de teste não encontrado: {pdf_prog}")
        res = parse_protocol_pdf(pdf_prog)
        self.assertEqual(res["tipo_operacao"], "compra")
        self.assertEqual(res["protocolo_origem"], "99058616")

    def test_parse_protocol_pdf_resgate(self):
        pdf_resgate = Path(
            "/home/admilson/Documents/Protocolos Tesouro Direto/enviados/Protocolo (111458496) - Tesouro Direto.pdf"
        )
        if not pdf_resgate.exists():
            self.skipTest(f"Arquivo de teste não encontrado: {pdf_resgate}")
        res = parse_protocol_pdf(pdf_resgate)
        self.assertEqual(res["tipo_operacao"], "resgate")
        self.assertEqual(res["protocolo_origem"], "111458496")
        self.assertEqual(res["titulo"], "Tesouro IPCA+ 2040")
        self.assertEqual(res["data_compra"], date(2026, 12, 7))
        self.assertEqual(res["quantidade"], Decimal("3.43"))
        self.assertEqual(res["pu_compra"], Decimal("1838.76"))
        self.assertEqual(res["taxa_contratada"], Decimal("7.28"))
        self.assertEqual(res["valor_investido"], Decimal("6296.33"))

    def test_aplicar_resgate_fifo_e_limpeza_lote_incorreto(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)

        with Session(engine) as session:
            titulo = "Tesouro IPCA+ 2040"
            session.add(TituloMonitorado(titulo=titulo, data_vencimento=date(2040, 8, 15), ativo=True))
            session.add_all([
                Lote(
                    titulo=titulo,
                    data_compra=date(2026, 1, 10),
                    quantidade=Decimal("2.000000"),
                    pu_compra=Decimal("1500.000000"),
                    taxa_contratada=Decimal("7.0000"),
                    valor_investido=Decimal("3000.00"),
                    status="aberto",
                    protocolo_origem="1001",
                ),
                Lote(
                    titulo=titulo,
                    data_compra=date(2026, 2, 10),
                    quantidade=Decimal("2.000000"),
                    pu_compra=Decimal("1600.000000"),
                    taxa_contratada=Decimal("7.1000"),
                    valor_investido=Decimal("3200.00"),
                    status="aberto",
                    protocolo_origem="1002",
                ),
                # Lote cadastrado erroneamente como compra pelo bug antigo
                Lote(
                    titulo=titulo,
                    data_compra=date(2026, 12, 7),
                    quantidade=Decimal("3.430000"),
                    pu_compra=Decimal("1838.760000"),
                    taxa_contratada=Decimal("7.2800"),
                    valor_investido=Decimal("6296.33"),
                    status="aberto",
                    protocolo_origem="111458496",
                ),
            ])
            session.commit()

            dados_resgate = {
                "protocolo_origem": "111458496",
                "tipo_operacao": "resgate",
                "data_compra": date(2026, 12, 7),
                "titulo": titulo,
                "quantidade": Decimal("3.43"),
                "pu_compra": Decimal("1838.76"),
                "taxa_contratada": Decimal("7.28"),
                "valor_investido": Decimal("6296.33"),
            }

            resultado = _aplicar_resgate_fifo(session, dados_resgate, "Protocolo (111458496) - Tesouro Direto.pdf")
            session.commit()
            self.assertEqual(resultado, "aplicado")

            # Lote incorreto deve ter sido removido
            lote_errado = session.execute(
                select(Lote).where(Lote.protocolo_origem == "111458496")
            ).scalar_one_or_none()
            self.assertIsNone(lote_errado)

            # Lote 1001 (2.00) deve estar vendido
            lote_1001 = session.execute(select(Lote).where(Lote.protocolo_origem == "1001")).scalar_one()
            self.assertEqual(lote_1001.status, "vendido")
            self.assertEqual(lote_1001.data_venda, date(2026, 12, 7))
            self.assertEqual(lote_1001.pu_venda, Decimal("1838.760000"))

            # Lote 1002 (2.00 - 1.43 = 0.57) deve continuar aberto com saldo proporcional
            lote_1002 = session.execute(select(Lote).where(Lote.protocolo_origem == "1002")).scalar_one()
            self.assertEqual(lote_1002.status, "aberto")
            self.assertEqual(lote_1002.quantidade, Decimal("0.570000"))
            self.assertEqual(lote_1002.valor_investido, Decimal("912.00"))

            # Reprocessar o mesmo resgate não deve duplicar
            resultado_dup = _aplicar_resgate_fifo(session, dados_resgate, "Protocolo (111458496) - Tesouro Direto.pdf")
            self.assertEqual(resultado_dup, "ignorado")

    def test_import_pdf_lotes_ordena_por_data(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)

        @contextmanager
        def mock_get_session():
            with Session(engine) as s:
                try:
                    yield s
                    s.commit()
                except Exception:
                    s.rollback()
                    raise

        with tempfile.TemporaryDirectory() as tmpdir:
            import_dir = Path(tmpdir)
            processed_dir = import_dir / "processed"
            # Nome do resgate ('111...') vem antes da compra ('938...') em ordem alfabética
            pdf_resgate = import_dir / "Protocolo (111458496) - Tesouro Direto.pdf"
            pdf_compra = import_dir / "Protocolo (93876810) - Tesouro Direto.pdf"
            pdf_resgate.write_bytes(b"resgate")
            pdf_compra.write_bytes(b"compra")

            dados_por_arquivo = {
                pdf_resgate.name: {
                    "protocolo_origem": "111458496",
                    "tipo_operacao": "resgate",
                    "data_compra": date(2026, 12, 7),
                    "titulo": "Tesouro IPCA+ 2040",
                    "quantidade": Decimal("1.00"),
                    "pu_compra": Decimal("1838.76"),
                    "taxa_contratada": Decimal("7.28"),
                    "valor_investido": Decimal("1838.76"),
                },
                pdf_compra.name: {
                    "protocolo_origem": "93876810",
                    "tipo_operacao": "compra",
                    "data_compra": date(2026, 1, 10),
                    "titulo": "Tesouro IPCA+ 2040",
                    "quantidade": Decimal("2.00"),
                    "pu_compra": Decimal("1500.00"),
                    "taxa_contratada": Decimal("7.00"),
                    "valor_investido": Decimal("3000.00"),
                },
            }

            with (
                patch("app.importer.import_lotes.LOTES_IMPORT_DIR", import_dir),
                patch("app.importer.import_lotes.LOTES_PROCESSED_DIR", processed_dir),
                patch("app.importer.import_lotes.get_session", mock_get_session),
                patch("app.importer.import_lotes.parse_protocol_pdf", side_effect=lambda p: dados_por_arquivo[p.name]),
            ):
                res = import_pdf_lotes()

            self.assertEqual(res["success_count"], 2)
            self.assertEqual(res["fail_count"], 0)
            self.assertEqual(res["total_lotes_abertos"], 1)
            self.assertEqual(res["total_quantidade"], Decimal("1.000000"))
            self.assertEqual(res["total_valor_investido"], Decimal("1500.00"))


if __name__ == "__main__":
    unittest.main()
