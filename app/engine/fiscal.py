import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional

from sqlalchemy import select

from app.db.models import Lote, TituloMonitorado
from app.db.session import get_session
from app.engine.curva_teorica import contar_dias_uteis

logger = logging.getLogger("app.engine.fiscal")

# Tabela Regressiva do IOF (Decreto nº 6.306/2007, Anexo ao art. 32)
# Dias corridos da aplicação -> alíquota sobre o rendimento bruto
TABELA_IOF: Dict[int, Decimal] = {
    1: Decimal("0.96"),
    2: Decimal("0.93"),
    3: Decimal("0.90"),
    4: Decimal("0.86"),
    5: Decimal("0.83"),
    6: Decimal("0.80"),
    7: Decimal("0.76"),
    8: Decimal("0.73"),
    9: Decimal("0.70"),
    10: Decimal("0.66"),
    11: Decimal("0.63"),
    12: Decimal("0.60"),
    13: Decimal("0.56"),
    14: Decimal("0.53"),
    15: Decimal("0.50"),
    16: Decimal("0.46"),
    17: Decimal("0.43"),
    18: Decimal("0.40"),
    19: Decimal("0.36"),
    20: Decimal("0.33"),
    21: Decimal("0.30"),
    22: Decimal("0.26"),
    23: Decimal("0.23"),
    24: Decimal("0.20"),
    25: Decimal("0.16"),
    26: Decimal("0.13"),
    27: Decimal("0.10"),
    28: Decimal("0.06"),
    29: Decimal("0.03"),
}


def obter_aliquota_iof(dias_corridos: int) -> Decimal:
    """Retorna a alíquota de IOF para o número de dias corridos transcorridos desde a compra."""
    if dias_corridos <= 0:
        return Decimal("0.96")
    if dias_corridos >= 30:
        return Decimal("0.00")
    return TABELA_IOF.get(dias_corridos, Decimal("0.00"))


def obter_aliquota_ir(dias_corridos: int) -> Decimal:
    """
    Retorna a alíquota de IR regressivo conforme dias corridos desde a compra:
    - Até 180 dias: 22,5%
    - de 181 a 360 dias: 20,0%
    - de 361 a 720 dias: 17,5%
    - Acima de 720 dias: 15,0%
    """
    if dias_corridos <= 180:
        return Decimal("0.225")
    elif dias_corridos <= 360:
        return Decimal("0.20")
    elif dias_corridos <= 720:
        return Decimal("0.175")
    else:
        return Decimal("0.15")


def calcular_taxa_custodia_b3(
    lote: Lote,
    data_ref: date,
    pu_referencia: Optional[Decimal] = None
) -> Decimal:
    """
    Estima a provisão pro-rata diária da taxa de custódia B3 (0,20% a.a.)
    acumulada desde a data da compra.
    Fórmula: valor_base * ((1 + 0.0020) ^ (du / 252) - 1)
    """
    if data_ref <= lote.data_compra:
        return Decimal("0.00")

    du = contar_dias_uteis(lote.data_compra, data_ref)
    if du <= 0:
        return Decimal("0.00")

    valor_base = float(pu_referencia * lote.quantidade) if pu_referencia is not None else float(lote.valor_investido)
    
    # Capitalização diária de 0.20% a.a. na base 252
    fator_custodia = (1.0 + 0.0020) ** (du / 252.0) - 1.0
    
    taxa_estimada = valor_base * fator_custodia
    return Decimal(taxa_estimada).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def estimar_impostos_e_taxas(
    lote: Lote,
    pu_atual: Decimal,
    data_ref: Optional[date] = None
) -> Dict[str, Any]:
    """
    Calcula as estimativas de IR, IOF e Custódia B3 para um lote em aberto
    se for liquidado na data_ref ao pu_atual.
    """
    if data_ref is None:
        data_ref = date.today()

    dias_corridos = (data_ref - lote.data_compra).days
    dias_uteis = contar_dias_uteis(lote.data_compra, data_ref)

    valor_investido = Decimal(lote.valor_investido).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    valor_bruto_atual = (Decimal(lote.quantidade) * Decimal(pu_atual)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    
    ganho_bruto = valor_bruto_atual - valor_investido

    # 1. IOF Regressivo (somente sobre ganho positivo e se dias < 30)
    aliquota_iof = obter_aliquota_iof(dias_corridos)
    if ganho_bruto > Decimal("0.00") and dias_corridos < 30:
        valor_iof = (ganho_bruto * aliquota_iof).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        valor_iof = Decimal("0.00")

    # 2. IR Regressivo (sobre ganho líquido de IOF se positivo)
    base_ir = ganho_bruto - valor_iof
    aliquota_ir = obter_aliquota_ir(dias_corridos)
    if base_ir > Decimal("0.00"):
        valor_ir = (base_ir * aliquota_ir).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        valor_ir = Decimal("0.00")

    # 3. Taxa de Custódia B3 pro-rata
    valor_custodia_b3 = calcular_taxa_custodia_b3(lote, data_ref, pu_referencia=pu_atual)

    # 4. Valor Líquido Estimado
    valor_liquido_estimado = valor_bruto_atual - valor_iof - valor_ir - valor_custodia_b3

    return {
        "lote_id": lote.id,
        "titulo": lote.titulo,
        "data_compra": lote.data_compra,
        "data_ref": data_ref,
        "dias_corridos": dias_corridos,
        "dias_uteis": dias_uteis,
        "quantidade": Decimal(lote.quantidade),
        "pu_compra": Decimal(lote.pu_compra),
        "pu_atual": Decimal(pu_atual),
        "valor_investido": valor_investido,
        "valor_bruto_atual": valor_bruto_atual,
        "ganho_bruto": ganho_bruto,
        "aliquota_iof": aliquota_iof,
        "valor_iof": valor_iof,
        "aliquota_ir": aliquota_ir,
        "valor_ir": valor_ir,
        "valor_custodia_b3": valor_custodia_b3,
        "valor_liquido_estimado": valor_liquido_estimado,
    }


def calcular_resumo_fiscal_posicao(
    titulo: str,
    data_ref: Optional[date] = None
) -> Dict[str, Any]:
    """
    Carrega todos os lotes abertos do título e calcula a estimativa consolidada
    e detalhada (lote a lote) de IR, IOF, Custódia B3 e valor líquido na data_ref.
    """
    if data_ref is None:
        data_ref = date.today()

    from app.engine.sinalizacao import obter_pu_real_recente

    pu_info = obter_pu_real_recente(titulo, data_ref)
    pu_atual = pu_info[0] if pu_info else None
    fonte_real = pu_info[1] if pu_info else "indisponivel"

    with get_session() as session:
        stmt = select(Lote).where(Lote.titulo == titulo, Lote.status == "aberto").order_by(Lote.data_compra.asc())
        lotes = session.execute(stmt).scalars().all()

        if not lotes or pu_atual is None:
            return {
                "titulo": titulo,
                "data_ref": data_ref,
                "status": "sem_dados" if pu_atual is None else "sem_lotes",
                "pu_atual": pu_atual,
                "lotes_detalhe": [],
                "totais": {}
            }

        detalhes = [estimar_impostos_e_taxas(l, pu_atual, data_ref) for l in lotes]

    total_qtd = sum(d["quantidade"] for d in detalhes)
    total_investido = sum(d["valor_investido"] for d in detalhes)
    total_bruto = sum(d["valor_bruto_atual"] for d in detalhes)
    total_iof = sum(d["valor_iof"] for d in detalhes)
    total_ir = sum(d["valor_ir"] for d in detalhes)
    total_custodia = sum(d["valor_custodia_b3"] for d in detalhes)
    total_liquido = sum(d["valor_liquido_estimado"] for d in detalhes)

    return {
        "titulo": titulo,
        "data_ref": data_ref,
        "status": "ok",
        "pu_atual": pu_atual,
        "fonte_real": fonte_real,
        "lotes_detalhe": detalhes,
        "totais": {
            "quantidade_total": total_qtd,
            "valor_investido_total": total_investido,
            "valor_bruto_atual_total": total_bruto,
            "ganho_bruto_total": total_bruto - total_investido,
            "iof_total": total_iof,
            "ir_total": total_ir,
            "custodia_b3_total": total_custodia,
            "valor_liquido_estimado_total": total_liquido,
        }
    }
