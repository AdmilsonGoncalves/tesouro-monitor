from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import patch, MagicMock

from sqlalchemy import select

from app.db.models import AlertaEnviado, EstadoCiclo, Lote, PrecoDiario, TituloMonitorado
from app.db.session import get_session
from app.notify.telegram import (
    enviar_documento_telegram,
    enviar_foto_telegram,
    enviar_mensagem_telegram,
    enviar_relatorio_completo_telegram,
    formatar_mensagem_resumo,
)


class TestNotify(unittest.TestCase):
    def setUp(self):
        self.titulo = "TESTE_NOTIFY_2040"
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

            session.add(PrecoDiario(
                titulo=self.titulo,
                data_base=self.data_hoje,
                pu_venda=Decimal("1050.00"),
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

    def test_formatar_mensagem_resumo(self):
        texto = formatar_mensagem_resumo(self.titulo, data_ref=self.data_hoje)
        self.assertIn("Monitor de Curva", texto)
        self.assertIn(self.titulo, texto)
        self.assertIn("PU Real (Mercado)", texto)
        self.assertIn("Spread", texto)
        self.assertIn("Modo Atual", texto)

    def test_credenciais_ausentes_retornam_skipped(self):
        # Quando token e chat_id estão vazios ou None
        res_msg = enviar_mensagem_telegram("teste", token="", chat_id="")
        self.assertEqual(res_msg["status"], "skipped")

        res_foto = enviar_foto_telegram(b"png", token="", chat_id="")
        self.assertEqual(res_foto["status"], "skipped")

        res_doc = enviar_documento_telegram(b"xlsx", token="", chat_id="")
        self.assertEqual(res_doc["status"], "skipped")

    @patch("httpx.post")
    def test_enviar_relatorio_completo_ordem_e_mock(self, mock_post):
        # Configurar mock para retornar 200 OK
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"ok": True, "result": {"message_id": 123}}
        mock_post.return_value = mock_response

        res = enviar_relatorio_completo_telegram(
            self.titulo,
            data_ref=self.data_hoje,
            token="MOCK_TOKEN",
            chat_id="MOCK_CHAT_ID"
        )

        # Checar que os 3 envios retornaram ok
        self.assertEqual(res["envio_texto"]["status"], "ok")
        self.assertEqual(res["envio_foto"]["status"], "ok")
        self.assertEqual(res["envio_documento"]["status"], "ok")

        # Checar que httpx.post foi chamado exatamente 3 vezes na ordem: sendMessage, sendPhoto, sendDocument
        self.assertEqual(mock_post.call_count, 3)
        urls_chamadas = [call.args[0] for call in mock_post.call_args_list]
        self.assertEqual(urls_chamadas[0], "https://api.telegram.org/botMOCK_TOKEN/sendMessage")
        self.assertEqual(urls_chamadas[1], "https://api.telegram.org/botMOCK_TOKEN/sendPhoto")
        self.assertEqual(urls_chamadas[2], "https://api.telegram.org/botMOCK_TOKEN/sendDocument")


if __name__ == "__main__":
    unittest.main()
