from datetime import date, timedelta
from decimal import Decimal
import unittest

from sqlalchemy import select

from app.db.models import AlertaEnviado, EstadoCiclo, Lote, PrecoDiario, TituloMonitorado
from app.db.session import get_session
from app.engine.sinalizacao import verificar_sinalizacao_titulo


class TestSinalizacao(unittest.TestCase):
    def setUp(self):
        self.titulo = "TESTE_IPCA_2040"
        self.data_hoje = date(2026, 7, 14)
        
        # Limpar registros de teste
        with get_session() as session:
            stmt_alertas = select(AlertaEnviado).where(AlertaEnviado.titulo == self.titulo)
            for a in session.execute(stmt_alertas).scalars().all():
                session.delete(a)
            
            stmt_lotes = select(Lote).where(Lote.titulo == self.titulo)
            for l in session.execute(stmt_lotes).scalars().all():
                session.delete(l)
                
            stmt_precos = select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)
            for p in session.execute(stmt_precos).scalars().all():
                session.delete(p)
                
            est = session.get(EstadoCiclo, self.titulo)
            if est:
                session.delete(est)
                
            tit = session.get(TituloMonitorado, self.titulo)
            if not tit:
                tit = TituloMonitorado(titulo=self.titulo, data_vencimento=date(2040, 8, 15), ativo=True)
                session.add(tit)
            session.commit()

    def tearDown(self):
        with get_session() as session:
            for a in session.execute(select(AlertaEnviado).where(AlertaEnviado.titulo == self.titulo)).scalars().all():
                session.delete(a)
            for l in session.execute(select(Lote).where(Lote.titulo == self.titulo)).scalars().all():
                session.delete(l)
            for p in session.execute(select(PrecoDiario).where(PrecoDiario.titulo == self.titulo)).scalars().all():
                session.delete(p)
            est = session.get(EstadoCiclo, self.titulo)
            if est:
                session.delete(est)
            tit = session.get(TituloMonitorado, self.titulo)
            if tit:
                session.delete(tit)
            session.commit()

    def _criar_cenario(self, pu_real: Decimal, pu_compra: Decimal, dias_compra: int, modo: str = "acumulando"):
        with get_session() as session:
            # Estado
            est = session.get(EstadoCiclo, self.titulo)
            if not est:
                est = EstadoCiclo(titulo=self.titulo, modo=modo, desde=self.data_hoje)
                session.add(est)
            else:
                est.modo = modo
                
            # Lote
            lote = Lote(
                titulo=self.titulo,
                data_compra=self.data_hoje - timedelta(days=dias_compra),
                quantidade=Decimal("10.00"),
                pu_compra=pu_compra,
                taxa_contratada=Decimal("7.00"),
                valor_investido=pu_compra * Decimal("10.00"),
                status="aberto"
            )
            session.add(lote)
            
            # Preço real
            preco = PrecoDiario(
                titulo=self.titulo,
                data_base=self.data_hoje,
                pu_venda=pu_real,
                fonte="teste"
            )
            session.add(preco)
            session.commit()

    def test_cruzamento_favoravel_acima_30_dias(self):
        # Lote com 45 dias, PU Teórico ~ 1000 (pu_compra=990 crescendo para ~1000), PU Real = 1050 (acima do teórico)
        self._criar_cenario(pu_real=Decimal("1050.00"), pu_compra=Decimal("990.00"), dias_compra=45)
        res = verificar_sinalizacao_titulo(self.titulo, data_ref=self.data_hoje)
        self.assertEqual(res["alerta_gerado"], "cruzamento_favoravel")
        self.assertTrue(res["alerta_novo"])
        
        # Segunda chamada no mesmo dia não deve gerar alerta novo
        res_dup = verificar_sinalizacao_titulo(self.titulo, data_ref=self.data_hoje)
        self.assertEqual(res_dup["alerta_gerado"], "cruzamento_favoravel")
        self.assertFalse(res_dup["alerta_novo"])

    def test_cruzamento_aguardando_janela_abaixo_30_dias(self):
        # Lote com apenas 15 dias corridos
        self._criar_cenario(pu_real=Decimal("1050.00"), pu_compra=Decimal("990.00"), dias_compra=15)
        res = verificar_sinalizacao_titulo(self.titulo, data_ref=self.data_hoje)
        self.assertEqual(res["alerta_gerado"], "cruzamento_aguardando_janela")
        self.assertTrue(res["alerta_novo"])

    def test_oportunidade_reentrada(self):
        # Modo aguardando_reentrada e PU real (950) abaixo do PU teórico (~1000)
        self._criar_cenario(pu_real=Decimal("950.00"), pu_compra=Decimal("990.00"), dias_compra=45, modo="aguardando_reentrada")
        res = verificar_sinalizacao_titulo(self.titulo, data_ref=self.data_hoje)
        self.assertEqual(res["alerta_gerado"], "oportunidade_reentrada")
        self.assertTrue(res["alerta_novo"])


if __name__ == "__main__":
    unittest.main()
