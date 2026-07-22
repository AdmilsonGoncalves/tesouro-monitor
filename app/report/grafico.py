import io
import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")  # Backend não-interativo para rodar em container/servidor
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from sqlalchemy import select

from app.db.models import Lote, PrecoDiario
from app.db.session import get_session
from app.engine.curva_teorica import calcular_pu_teorico

logger = logging.getLogger("app.report.grafico")


def obter_serie_historica_curvas(titulo: str, data_ref: Optional[date] = None) -> List[Dict[str, Any]]:
    """
    Constrói a série temporal diária combinando o PU de fechamento real (mercado)
    e o PU teórico médio ponderado dos lotes em aberto até a data_ref.
    """
    if data_ref is None:
        data_ref = date.today()

    with get_session() as session:
        # Carregar todos os lotes do título (para reconstruir a carteira em cada data)
        stmt_lotes = select(Lote).where(Lote.titulo == titulo).order_by(Lote.data_compra.asc())
        todos_lotes = session.execute(stmt_lotes).scalars().all()

        if not todos_lotes:
            return []

        # Data da primeira compra
        primeira_compra = min(l.data_compra for l in todos_lotes)

        # Carregar série de preços diários de fechamento no intervalo [primeira_compra, data_ref]
        stmt_precos = (
            select(PrecoDiario)
            .where(
                PrecoDiario.titulo == titulo,
                PrecoDiario.data_base >= primeira_compra,
                PrecoDiario.data_base <= data_ref,
                PrecoDiario.pu_venda.is_not(None)
            )
            .order_by(PrecoDiario.data_base.asc())
        )
        precos = session.execute(stmt_precos).scalars().all()

        serie = []
        for p in precos:
            d = p.data_base
            pu_real = Decimal(p.pu_venda)

            # Identificar quais lotes estavam abertos/ativos na data d
            lotes_ativos_na_data = [
                l for l in todos_lotes
                if l.data_compra <= d and (l.data_venda is None or l.data_venda > d)
            ]

            if not lotes_ativos_na_data:
                continue

            total_qtd = sum(l.quantidade for l in lotes_ativos_na_data)
            if total_qtd <= Decimal("0.00"):
                continue

            soma_teorico = sum(
                calcular_pu_teorico(l, d) * Decimal(l.quantidade)
                for l in lotes_ativos_na_data
            )
            pu_teorico_medio = (soma_teorico / Decimal(total_qtd)).quantize(
                Decimal("0.000001"), rounding=ROUND_HALF_UP
            )

            spread_pct = ((pu_real - pu_teorico_medio) / pu_teorico_medio * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

            serie.append({
                "data_base": d,
                "pu_real": pu_real,
                "pu_teorico": pu_teorico_medio,
                "spread_pct": spread_pct
            })

        return serie


def gerar_grafico_curvas(
    titulo: str,
    data_ref: Optional[date] = None,
    filepath_saida: Optional[str] = None
) -> bytes:
    """
    Gera o gráfico comparativo entre a Curva de Mercado (PU Real) e a Curva Teórica (Taxa Contratada).
    Retorna os bytes em formato PNG (e salva no disco se filepath_saida for informado).
    """
    if data_ref is None:
        data_ref = date.today()

    serie = obter_serie_historica_curvas(titulo, data_ref=data_ref)
    if not serie:
        logger.warning(f"[{titulo}] Série histórica vazia para gerar gráfico até {data_ref}.")
        # Gerar um gráfico vazio de aviso para não quebrar envio
        fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)
        ax.text(0.5, 0.5, f"Sem dados históricos suficientes para\n{titulo}",
                horizontalalignment="center", verticalalignment="center", fontsize=14, color="gray")
        ax.set_axis_off()
    else:
        datas = [item["data_base"] for item in serie]
        pu_reais = [float(item["pu_real"]) for item in serie]
        pu_teoricos = [float(item["pu_teorico"]) for item in serie]

        fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)

        # Plotar as duas linhas principais
        ax.plot(datas, pu_teoricos, label="PU Teórico (Taxa Contratada Ponderada)",
                color="#1E3A8A", linestyle="--", linewidth=2.0, alpha=0.9)
        ax.plot(datas, pu_reais, label="PU Real Mercado (Venda - Tesouro Direto)",
                color="#0D9488", linestyle="-", linewidth=2.2)

        # Preenchimento visual das áreas (Verde se Real > Teórico, Vermelho se Real < Teórico)
        ax.fill_between(datas, pu_reais, pu_teoricos, where=[r >= t for r, t in zip(pu_reais, pu_teoricos)],
                        interpolate=True, color="#10B981", alpha=0.18, label="Acima da Curva (Atenção/Venda)")
        ax.fill_between(datas, pu_reais, pu_teoricos, where=[r < t for r, t in zip(pu_reais, pu_teoricos)],
                        interpolate=True, color="#F43F5E", alpha=0.15, label="Abaixo da Curva (Acumulando/DCA)")

        # Buscar e plotar os lotes (compras) no gráfico
        with get_session() as session:
            stmt_lotes = (
                select(Lote)
                .where(Lote.titulo == titulo, Lote.data_compra <= data_ref)
                .order_by(Lote.data_compra.asc())
            )
            lotes_comprados = session.execute(stmt_lotes).scalars().all()
            # Extrair atributos escalares enquanto a sessão está aberta para evitar DetachedInstanceError
            dados_lotes = [(l.data_compra, float(l.pu_compra), float(l.quantidade)) for l in lotes_comprados]

        if dados_lotes:
            datas_compra = [d[0] for d in dados_lotes]
            pus_compra = [d[1] for d in dados_lotes]

            ax.scatter(datas_compra, pus_compra, label="Aportes / Compras",
                       color="#F59E0B", edgecolor="#78350F", s=85, marker="^", zorder=6)

            # Exibir minietiquetas à direita de cada triângulo: somente +qtd, fonte menor (6.5pt), sem borda e sem background
            for i, (dt, pu, qtd) in enumerate(dados_lotes):
                qtd_fmt = f"+{qtd:,.2f}".translate(str.maketrans(",.", ".,"))
                # Alternar ligeiramente o offset vertical (-3 pt vs +3 pt) para evitar colisão entre aportes em datas muito próximas
                offset_y = -3 if i % 2 == 0 else 3
                ax.annotate(
                    qtd_fmt,
                    (dt, pu),
                    xytext=(6, offset_y), textcoords="offset points",
                    ha="left", va="center", fontsize=6.5, fontweight="bold",
                    color="#78350F",
                    zorder=7
                )

        # Formatação e estilo
        ax.set_title(f"Monitor de Curva — {titulo}\n(Posição desde {datas[0].strftime('%d/%m/%Y')} até {datas[-1].strftime('%d/%m/%Y')})",
                     fontsize=13, fontweight="bold", pad=12, color="#1E293B")
        
        ax.set_xlabel("Data", fontsize=10, fontweight="bold", color="#475569")
        ax.set_ylabel("Preço Unitário (R$)", fontsize=10, fontweight="bold", color="#475569")

        # Grade e eixos adaptativos para datas (ex: de 5 em 5 dias se intervalo <= 100 dias)
        total_dias = (datas[-1] - datas[0]).days if len(datas) > 1 else 1
        if total_dias <= 30:
            intervalo = 2
        elif total_dias <= 100:
            intervalo = 5
        elif total_dias <= 200:
            intervalo = 10
        elif total_dias <= 365:
            intervalo = 15
        else:
            intervalo = max(30, total_dias // 18)

        ax.grid(True, linestyle=":", alpha=0.6, color="#CBD5E1")
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=intervalo))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m/%Y"))
        ax.tick_params(axis="x", labelsize=9)
        fig.autofmt_xdate(rotation=35)

        # Legenda limpa
        ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=9.5)

        # Ajuste de bordas
        for spine in ["top", "right"]:
            ax.spines[spine].set_visible(False)
        for spine in ["left", "bottom"]:
            ax.spines[spine].set_color("#94A3B8")

        plt.tight_layout()

    # Exportar para buffer em memória
    buf = io.BytesIO()
    plt.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    png_bytes = buf.read()

    if filepath_saida:
        with open(filepath_saida, "wb") as f:
            f.write(png_bytes)
        logger.info(f"Gráfico gerado salvo em {filepath_saida} ({len(png_bytes)} bytes)")

    return png_bytes
