import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.db.models import Lote

logger = logging.getLogger("app.engine.curva_teorica")

# Tentativa de carregar calendário brasileiro para contagem precisa de dias úteis
try:
    from workalendar.america import Brazil
    _cal = Brazil()
except ImportError:
    try:
        import holidays
        _br_holidays = holidays.Brazil()
        _cal = None
    except ImportError:
        _cal = None
        _br_holidays = None


def eh_dia_util(d: date) -> bool:
    """Verifica se uma data é dia útil bancário no Brasil (seg a sex, não feriado)."""
    if d.weekday() >= 5:  # Sábado ou Domingo
        return False
    if _cal is not None:
        return _cal.is_working_day(d)
    if _br_holidays is not None:
        return d not in _br_holidays
    return True


def contar_dias_uteis(data_inicio: date, data_fim: date) -> int:
    """
    Conta o número de dias úteis entre data_inicio (inclusive se aplicável em contagem
    padrão ou exclusivo dependendo do referencial) e data_fim.
    No Tesouro Direto, a convenção de capitalização entre D_compra e D_ref conta os dias
    úteis no intervalo fechado/aberto (ou seja, número de dias úteis entre início e fim).
    Se data_fim <= data_inicio, retorna 0.
    """
    if data_fim <= data_inicio:
        return 0

    dias_uteis = 0
    if _cal is not None:
        # get_working_days_delta do workalendar retorna exatamente os dias úteis entre d1 e d2
        return _cal.get_working_days_delta(data_inicio, data_fim)
    
    # Fallback manual dia a dia
    from datetime import timedelta
    cur = data_inicio + timedelta(days=1)
    while cur <= data_fim:
        if eh_dia_util(cur):
            dias_uteis += 1
        cur += timedelta(days=1)
    return dias_uteis


def calcular_pu_teorico(
    lote: Lote,
    data_referencia: date,
    fator_vna_acumulado: Optional[Decimal] = None
) -> Decimal:
    """
    Calcula o PU teórico de um lote na data de referência com base na taxa contratada.
    
    Fórmula oficial base 252 dias úteis:
        PU_teorico = PU_compra * (1 + taxa_contratada / 100) ^ (du / 252) * fator_vna_acumulado
    
    Onde:
        - du = número de dias úteis entre lote.data_compra e data_referencia.
        - fator_vna_acumulado = VNA(data_referencia) / VNA(lote.data_compra). Se não
          informado, assume 1.0 (apenas carrego da taxa real contratada).
    """
    if data_referencia <= lote.data_compra:
        return Decimal(lote.pu_compra).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    du = contar_dias_uteis(lote.data_compra, data_referencia)
    taxa_fracao = float(lote.taxa_contratada) / 100.0
    
    # Capitalização exponencial na base 252
    fator_taxa = (1.0 + taxa_fracao) ** (du / 252.0)
    
    pu_base = float(lote.pu_compra) * fator_taxa
    
    if fator_vna_acumulado is not None:
        pu_base *= float(fator_vna_acumulado)
        
    return Decimal(pu_base).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
