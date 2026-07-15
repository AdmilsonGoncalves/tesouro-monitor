from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import patch

from sqlalchemy import select

from app.collector import intradia
from app.db.models import EstadoCiclo, PrecoDiario, PrecoIntradia, TituloMonitorado
from app.db.session import get_session


class TestIntradia(unittest.TestCase):
    def setUp(self):
        self.titulo = "TESTE_INTRADIA_2040"
        self.tearDown()

        with get_session() as session:
            tit = session.get(TituloMonitorado, self.titulo)
            if not tit:
                tit = TituloMonitorado(titulo=self.titulo, data_vencimento=date(2040, 8, 15), ativo=True)
                session.add(tit)
            session.commit()

        # Reseta contador global de falhas no módulo intradia
        intradia._falhas_consecutivas = 0

    def tearDown(self):
        with get_session() as session:
            for p in session.execute(select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)).scalars().all():
                session.delete(p)
            for pi in session.execute(select(PrecoIntradia).where(PrecoIntradia.titulo == self.titulo)).scalars().all():
                session.delete(pi)
            est = session.get(EstadoCiclo, self.titulo)
            if est:
                session.delete(est)
            tit = session.get(TituloMonitorado, self.titulo)
            if tit:
                session.delete(tit)
            session.commit()

    @patch("app.collector.intradia._tentar_coleta_via_json")
    @patch("app.collector.intradia._tentar_coleta_via_html")
    def test_falha_consecutiva_gera_aviso_sem_quebrar(self, mock_html, mock_json):
        mock_json.return_value = {}
        mock_html.return_value = {}

        # 1ª e 2ª falha
        res1 = intradia.coletar_preco_intradia([self.titulo])
        self.assertEqual(res1["status"], "error")
        self.assertEqual(intradia._falhas_consecutivas, 1)

        res2 = intradia.coletar_preco_intradia([self.titulo])
        self.assertEqual(res2["status"], "error")
        self.assertEqual(intradia._falhas_consecutivas, 2)

        # 3ª falha aciona WARNING, mas retorna de forma controlada
        res3 = intradia.coletar_preco_intradia([self.titulo])
        self.assertEqual(res3["status"], "error")
        self.assertEqual(intradia._falhas_consecutivas, 3)

    @patch("app.collector.intradia._tentar_coleta_via_json")
    def test_coleta_sucesso_salva_intradia_e_diario(self, mock_json):
        mock_json.return_value = {
            self.titulo: (Decimal("7.15"), Decimal("1685.50"))
        }

        res = intradia.coletar_preco_intradia([self.titulo])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(intradia._falhas_consecutivas, 0)
        self.assertIn(self.titulo, res["coletados"])
        self.assertTrue(res["coletados"][self.titulo]["mudou"])

        with get_session() as session:
            pi = session.execute(
                select(PrecoIntradia).where(PrecoIntradia.titulo == self.titulo)
            ).scalar_one()
            self.assertEqual(pi.pu_venda, Decimal("1685.500000"))
            self.assertTrue(pi.mudou_desde_ultima_leitura)

            pd = session.execute(
                select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)
            ).scalar_one()
            self.assertEqual(pd.pu_venda, Decimal("1685.500000"))
            self.assertTrue(pd.fonte.startswith("intradia_"))

        # Testar deduplicação: se rodar de novo com o mesmo preço, mudou = False
        res2 = intradia.coletar_preco_intradia([self.titulo])
        self.assertFalse(res2["coletados"][self.titulo]["mudou"])


if __name__ == "__main__":
    unittest.main()
