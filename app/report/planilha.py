import io
import logging
from datetime import date
from decimal import Decimal
from typing import Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.engine.fiscal import calcular_resumo_fiscal_posicao
from app.report.grafico import obter_serie_historica_curvas

logger = logging.getLogger("app.report.planilha")


def gerar_planilha_diaria(
    titulo: str,
    data_ref: Optional[date] = None,
    filepath_saida: Optional[str] = None
) -> bytes:
    """
    Gera a planilha Excel (.xlsx) de acompanhamento com 3 abas:
    1. Posições: detalhamento lote a lote com impostos e ganho líquido.
    2. Consolidado: totais gerais da posição e status do ciclo.
    3. Histórico: série diária completa de PU Real x PU Teórico.
    """
    if data_ref is None:
        data_ref = date.today()

    resumo = calcular_resumo_fiscal_posicao(titulo, data_ref=data_ref)
    serie = obter_serie_historica_curvas(titulo, data_ref=data_ref)

    wb = openpyxl.Workbook()
    # Remover aba padrão Sheet ou renomear
    ws_pos = wb.active
    ws_pos.title = "Posições"
    ws_cons = wb.create_sheet(title="Consolidado")
    ws_hist = wb.create_sheet(title="Histórico de Curva")

    # Estilos de cabeçalho e borda
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    border_thin = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )
    align_center = Alignment(horizontal="center", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    # ==========================================
    # ABA 1: POSIÇÕES
    # ==========================================
    headers_pos = [
        "Lote ID", "Protocolo", "Data Compra", "Quantidade",
        "PU Compra (R$)", "Taxa Contratada (% a.a.)", "Valor Investido (R$)",
        "PU Atual (R$)", "Valor Bruto Atual (R$)", "Ganho Bruto (R$)",
        "Ganho (%)", "Dias Corridos", "Dias Úteis",
        "IOF Estimado (R$)", "Alíquota IR (%)", "IR Estimado (R$)",
        "Custódia B3 Pro-rata (R$)", "Valor Líquido Estimado (R$)"
    ]
    ws_pos.append(headers_pos)
    for col_num, cell in enumerate(ws_pos[1], 1):
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    row_idx = 2
    for item in resumo.get("lotes_detalhe", []):
        ganho_pct = float(item["ganho_bruto"] / item["valor_investido"]) if item["valor_investido"] > 0 else 0.0
        
        row_data = [
            item["lote_id"],
            item.get("protocolo_origem", "-"),
            item["data_compra"].strftime("%d/%m/%Y"),
            float(item["quantidade"]),
            float(item["pu_compra"]),
            float(item.get("taxa_contratada", 0.0)) / 100.0,
            float(item["valor_investido"]),
            float(item["pu_atual"]),
            float(item["valor_bruto_atual"]),
            float(item["ganho_bruto"]),
            ganho_pct,
            item["dias_corridos"],
            item["dias_uteis"],
            float(item["valor_iof"]),
            float(item["aliquota_ir"]),
            float(item["valor_ir"]),
            float(item["valor_custodia_b3"]),
            float(item["valor_liquido_estimado"]),
        ]
        ws_pos.append(row_data)

        # Formatação de células
        for c in range(1, len(row_data) + 1):
            cell = ws_pos.cell(row=row_idx, column=c)
            cell.border = border_thin
            if c in (4, 5, 8):  # Quantidade, PU Compra, PU Atual
                cell.number_format = "#,##0.000000" if c == 4 else "#,##0.00"
            elif c in (6, 11, 15):  # Taxa contratada, Ganho %, Alíquota IR %
                cell.number_format = "0.00%"
            elif c in (7, 9, 10, 14, 16, 17, 18):  # Valores em R$
                cell.number_format = '"R$" #,##0.00'
            elif c in (1, 2, 3, 12, 13):  # IDs, Datas e dias
                cell.alignment = align_center

        row_idx += 1

    # Ajustar largura de colunas na aba Posições
    for col in ws_pos.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws_pos.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # ==========================================
    # ABA 2: CONSOLIDADO
    # ==========================================
    totais = resumo.get("totais", {})
    headers_cons = ["Indicador / Métrica", "Valor Consolidado"]
    ws_cons.append(headers_cons)
    for cell in ws_cons[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    # Calcular spread médio ponderado se houver histórico recente ou pu_teorico
    pu_atual_val = resumo.get("pu_atual")
    spread_texto = "-"
    pu_teorico_texto = "-"
    if serie and pu_atual_val:
        ultimo_hist = serie[-1]
        pu_teorico_texto = f"R$ {float(ultimo_hist['pu_teorico']):,.2f}"
        spread_texto = f"{float(ultimo_hist['spread_pct']):+.2f}%"

    linhas_cons = [
        ("Título Monitorado", titulo),
        ("Data de Referência", data_ref.strftime("%d/%m/%Y")),
        ("Fonte do PU Real", resumo.get("fonte_real", "-")),
        ("PU Atual de Mercado", float(pu_atual_val) if pu_atual_val else "-"),
        ("PU Teórico Médio Ponderado", pu_teorico_texto),
        ("Spread Ponderado (%)", spread_texto),
        ("Quantidade Total de Títulos", float(totais.get("quantidade_total", 0.0))),
        ("Valor Investido Total (R$)", float(totais.get("valor_investido_total", 0.0))),
        ("Valor Bruto Atual Total (R$)", float(totais.get("valor_bruto_atual_total", 0.0))),
        ("Ganho Bruto Total (R$)", float(totais.get("ganho_bruto_total", 0.0))),
        ("IOF Estimado Total (R$)", float(totais.get("iof_total", 0.0))),
        ("IR Estimado Total (R$)", float(totais.get("ir_total", 0.0))),
        ("Custódia B3 Pro-rata Total (R$)", float(totais.get("custodia_b3_total", 0.0))),
        ("Valor Líquido Atual Estimado (R$)", float(totais.get("valor_liquido_estimado_total", 0.0))),
    ]

    for idx, (k, v) in enumerate(linhas_cons, 2):
        ws_cons.append([k, v])
        ws_cons.cell(row=idx, column=1).font = Font(bold=True)
        ws_cons.cell(row=idx, column=1).border = border_thin
        val_cell = ws_cons.cell(row=idx, column=2)
        val_cell.border = border_thin
        if isinstance(v, float):
            if "Quantidade" in k:
                val_cell.number_format = "#,##0.000000"
            elif "(R$)" in k or "PU Atual" in k:
                val_cell.number_format = '"R$" #,##0.00'

    ws_cons.column_dimensions["A"].width = 34
    ws_cons.column_dimensions["B"].width = 24

    # ==========================================
    # ABA 3: HISTÓRICO DE CURVA
    # ==========================================
    headers_hist = [
        "Data Base", "PU Real Mercado (R$)", "PU Teórico Ponderado (R$)", "Spread (%)"
    ]
    ws_hist.append(headers_hist)
    for cell in ws_hist[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    row_h = 2
    for item in serie:
        ws_hist.append([
            item["data_base"].strftime("%d/%m/%Y"),
            float(item["pu_real"]),
            float(item["pu_teorico"]),
            float(item["spread_pct"]) / 100.0,
        ])
        ws_hist.cell(row=row_h, column=1).alignment = align_center
        ws_hist.cell(row=row_h, column=2).number_format = '"R$" #,##0.00'
        ws_hist.cell(row=row_h, column=3).number_format = '"R$" #,##0.00'
        ws_hist.cell(row=row_h, column=4).number_format = "0.00%"
        for c in range(1, 5):
            ws_hist.cell(row=row_h, column=c).border = border_thin
        row_h += 1

    for col in ws_hist.columns:
        col_letter = get_column_letter(col[0].column)
        ws_hist.column_dimensions[col_letter].width = 24

    # Salvar para memória (BytesIO)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    buf.seek(0)
    xlsx_bytes = buf.read()

    if filepath_saida:
        with open(filepath_saida, "wb") as f:
            f.write(xlsx_bytes)
        logger.info(f"Planilha gerada salva em {filepath_saida} ({len(xlsx_bytes)} bytes)")

    return xlsx_bytes
