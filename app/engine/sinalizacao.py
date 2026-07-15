import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional, Tuple

from sqlalchemy import select, func

from app.db.models import AlertaEnviado, EstadoCiclo, Lote, PrecoDiario, PrecoIntradia, TituloMonitorado
from app.db.session import get_session
from app.engine.curva_teorica import calcular_pu_teorico

logger = logging.getLogger("app.engine.sinalizacao")


def obter_pu_real_recente(titulo: str, data_ref: date) -> Optional[Tuple[Decimal, str]]:
    """
    Busca o PU de venda real mais recente para o título.
    Retorna tupla (pu_venda, fonte) ou None.
    Prioriza cotações intradiárias do dia de referência, senão busca o último fechamento diário (D0).
    """
    with get_session() as session:
        # 1. Checar intradia no dia de referência
        stmt_intra = (
            select(PrecoIntradia)
            .where(
                PrecoIntradia.titulo == titulo,
                func.date(PrecoIntradia.coletado_em) == data_ref,
                PrecoIntradia.pu_venda.is_not(None)
            )
            .order_by(PrecoIntradia.coletado_em.desc())
            .limit(1)
        )
        intra = session.execute(stmt_intra).scalar_one_or_none()
        if intra and intra.pu_venda:
            return Decimal(intra.pu_venda), "intradia"

        # 2. Fechamento diário D0 mais recente (até a data_ref)
        stmt_diario = (
            select(PrecoDiario)
            .where(
                PrecoDiario.titulo == titulo,
                PrecoDiario.data_base <= data_ref,
                PrecoDiario.pu_venda.is_not(None)
            )
            .order_by(PrecoDiario.data_base.desc())
            .limit(1)
        )
        diario = session.execute(stmt_diario).scalar_one_or_none()
        if diario and diario.pu_venda:
            return Decimal(diario.pu_venda), f"diario_{diario.data_base.strftime('%Y%m%d')}"

    return None


def verificar_sinalizacao_titulo(titulo: str, data_ref: Optional[date] = None) -> Dict[str, Any]:
    """
    Compara o PU real do título contra a curva teórica ponderada dos lotes abertos,
    avalia o modo do ciclo e dispara alertas se aplicável.
    """
    if data_ref is None:
        data_ref = date.today()

    with get_session() as session:
        # Garantir ou carregar EstadoCiclo
        estado = session.get(EstadoCiclo, titulo)
        if not estado:
            estado = EstadoCiclo(titulo=titulo, modo="acumulando", desde=data_ref)
            session.add(estado)
            session.flush()
        modo_atual = estado.modo
        desde_data = estado.desde

        # Carregar lotes abertos do título
        stmt_lotes = select(Lote).where(Lote.titulo == titulo, Lote.status == "aberto")
        lotes_abertos = session.execute(stmt_lotes).scalars().all()

        if not lotes_abertos:
            logger.info(f"[{titulo}] Nenhum lote aberto para comparar em {data_ref}.")
            return {
                "titulo": titulo,
                "data_ref": data_ref,
                "status": "sem_lotes",
                "modo_atual": modo_atual,
            }

        # Calcular PU teórico ponderado pela quantidade
        total_qtd = sum(l.quantidade for l in lotes_abertos)
        if total_qtd <= 0:
            return {
                "titulo": titulo,
                "data_ref": data_ref,
                "status": "quantidade_zero",
                "modo_atual": modo_atual,
            }

        soma_teorico_qtd = sum(
            calcular_pu_teorico(l, data_ref) * Decimal(l.quantidade)
            for l in lotes_abertos
        )
        pu_teorico_medio = (soma_teorico_qtd / Decimal(total_qtd)).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP
        )

        # Identificar o lote aberto mais recente e dias corridos
        lote_recente = max(lotes_abertos, key=lambda l: l.data_compra)
        idade_lote_recente = (data_ref - lote_recente.data_compra).days

    # Buscar PU real mais recente (fora ou dentro da sessão, aqui já temos conexão independente via helper)
    pu_info = obter_pu_real_recente(titulo, data_ref)
    if not pu_info:
        logger.warning(f"[{titulo}] Nenhum PU de venda real encontrado em/até {data_ref}.")
        return {
            "titulo": titulo,
            "data_ref": data_ref,
            "status": "sem_pu_real",
            "pu_teorico": pu_teorico_medio,
            "modo_atual": modo_atual,
        }

    pu_real, fonte_real = pu_info
    spread_pct = ((pu_real - pu_teorico_medio) / pu_teorico_medio * Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    alerta_gerado: Optional[str] = None
    if spread_pct > 0 and modo_atual == "acumulando":
        if idade_lote_recente >= 30:
            alerta_gerado = "cruzamento_favoravel"
        else:
            alerta_gerado = "cruzamento_aguardando_janela"
    elif spread_pct < 0 and modo_atual == "aguardando_reentrada":
        alerta_gerado = "oportunidade_reentrada"

    alerta_novo = False
    if alerta_gerado:
        with get_session() as session:
            stmt_check = select(AlertaEnviado).where(
                AlertaEnviado.titulo == titulo,
                AlertaEnviado.data_envio == data_ref,
                AlertaEnviado.tipo_alerta == alerta_gerado,
            )
            existente = session.execute(stmt_check).scalar_one_or_none()
            if not existente:
                novo_alerta = AlertaEnviado(
                    titulo=titulo,
                    data_envio=data_ref,
                    tipo_alerta=alerta_gerado,
                )
                session.add(novo_alerta)
                alerta_novo = True
                logger.info(
                    f"[{titulo}] Novo alerta gerado em {data_ref}: {alerta_gerado} (Spread: +{spread_pct}%)"
                )
            else:
                logger.debug(f"[{titulo}] Alerta {alerta_gerado} já registrado em {data_ref}.")

    return {
        "titulo": titulo,
        "data_ref": data_ref,
        "status": "ok",
        "pu_real": pu_real,
        "fonte_real": fonte_real,
        "pu_teorico": pu_teorico_medio,
        "spread_pct": spread_pct,
        "modo_atual": modo_atual,
        "idade_lote_recente_dias": idade_lote_recente,
        "alerta_gerado": alerta_gerado,
        "alerta_novo": alerta_novo,
    }


def executar_motor_sinalizacao(data_ref: Optional[date] = None) -> List[Dict[str, Any]]:
    """Executa a checagem de sinalização para todos os títulos monitorados ativos no banco."""
    if data_ref is None:
        data_ref = date.today()

    with get_session() as session:
        stmt = select(TituloMonitorado.titulo).where(TituloMonitorado.ativo == True)
        titulos = session.execute(stmt).scalars().all()

    resultados = []
    for t in titulos:
        res = verificar_sinalizacao_titulo(t, data_ref=data_ref)
        resultados.append(res)
    return resultados
