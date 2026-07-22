import logging
from datetime import date
from typing import Dict, Any, Optional, Tuple

import httpx

from app.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from app.engine.fiscal import calcular_resumo_fiscal_posicao
from app.engine.sinalizacao import verificar_sinalizacao_titulo
from app.report.grafico import gerar_grafico_curvas
from app.report.planilha import gerar_planilha_diaria

logger = logging.getLogger("app.notify.telegram")


def _fmt_brl(valor: float) -> str:
    return f"{valor:,.2f}".translate(str.maketrans(",.", ".,"))


def formatar_mensagem_resumo(titulo: str, data_ref: Optional[date] = None) -> str:
    """
    Constrói o texto resumido para envio no Telegram conforme seção 7 da especificação:
    PU real hoje, PU teórico, spread %, modo do ciclo, idade do lote mais recente e alerta do dia.
    """
    if data_ref is None:
        data_ref = date.today()

    sinal = verificar_sinalizacao_titulo(titulo, data_ref=data_ref)
    resumo = calcular_resumo_fiscal_posicao(titulo, data_ref=data_ref)
    totais = resumo.get("totais", {})

    pu_real = sinal.get("pu_real")
    pu_teorico = sinal.get("pu_teorico")
    spread_pct = sinal.get("spread_pct", "0.00")
    modo_atual = sinal.get("modo_atual", "acumulando")
    idade_recente = sinal.get("idade_lote_recente_dias", "-")
    alerta_gerado = sinal.get("alerta_gerado")

    # Formatar status do alerta
    if alerta_gerado == "cruzamento_favoravel":
        alerta_texto = "🚨 *CRUZAMENTO FAVORÁVEL!* PU Real acima do teórico (Janela > 30 dias). Avaliar venda."
    elif alerta_gerado == "cruzamento_aguardando_janela":
        alerta_texto = "⚠️ *ACIMA DA CURVA (Aguardando Janela)*: Lote mais recente tem menos de 30 dias."
    elif alerta_gerado == "oportunidade_reentrada":
        alerta_texto = "🟢 *OPORTUNIDADE DE REENTRADA!* PU Real abaixo do teórico em modo aguardando reentrada."
    else:
        alerta_texto = "✅ *Sem alerta no dia* (Em zona de acúmulo / DCA)."

    pu_real_str = f"R$ {_fmt_brl(float(pu_real))}" if pu_real is not None else "Indisponível"
    pu_teo_str = f"R$ {_fmt_brl(float(pu_teorico))}" if pu_teorico is not None else "Indisponível"

    qtd_total = float(totais.get("quantidade_total", 0.0))
    investido_total = float(totais.get("valor_investido_total", 0.0))
    bruto_total = float(totais.get("valor_bruto_atual_total", 0.0))
    liquido_total = float(totais.get("valor_liquido_estimado_total", 0.0))

    fonte_real_str = str(sinal.get("fonte_real", "-")).replace("_", "-")
    titulo_str = str(titulo)

    texto = (
        f"📊 *Monitor de Curva — {titulo_str}*\n"
        f"📅 Data de Referência: `{data_ref.strftime('%d/%m/%Y')}`\n\n"
        f"*Cotações do Dia:*\n"
        f"• *PU Real (Mercado)*: `{pu_real_str}` ({fonte_real_str})\n"
        f"• *PU Teórico Ponderado*: `{pu_teo_str}`\n"
        f"• *Spread (Distância)*: `{float(spread_pct):+.2f}%`\n\n"
        f"*Status do Ciclo:*\n"
        f"• *Modo Atual*: `{modo_atual.upper()}`\n"
        f"• *Idade Lote + Recente*: `{idade_recente} dias corridos`\n"
        f"• *Alerta*: {alerta_texto}\n\n"
        f"*Consolidado da Carteira (`{_fmt_brl(qtd_total)}` títulos):*\n"
        f"• *Valor Investido*: `R$ {_fmt_brl(investido_total)}`\n"
        f"• *Valor Bruto Atual*: `R$ {_fmt_brl(bruto_total)}`\n"
        f"• *Valor Líquido Estimado*: `R$ {_fmt_brl(liquido_total)}`"
    )
    return texto


def _obter_credenciais(
    token: Optional[str] = None,
    chat_id: Optional[str] = None
) -> Tuple[Optional[str], Optional[str]]:
    t = token if token is not None else TELEGRAM_BOT_TOKEN
    c = chat_id if chat_id is not None else TELEGRAM_CHAT_ID
    if not t or not c:
        logger.warning("Credenciais do Telegram (TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID) não configuradas.")
        return None, None
    return t, c


def enviar_mensagem_telegram(
    texto: str,
    token: Optional[str] = None,
    chat_id: Optional[str] = None
) -> Dict[str, Any]:
    """Envia mensagem de texto via Telegram Bot API (sendMessage)."""
    t, c = _obter_credenciais(token, chat_id)
    if not t or not c:
        return {"status": "skipped", "reason": "Credenciais não configuradas"}

    url = f"https://api.telegram.org/bot{t}/sendMessage"
    payload = {
        "chat_id": c,
        "text": texto,
        "parse_mode": "Markdown"
    }
    try:
        r = httpx.post(url, json=payload, timeout=30.0)
        if r.status_code == 400 and ("parse" in r.text.lower() or "entity" in r.text.lower()):
            logger.warning(f"Telegram recusou formatação Markdown ({r.text}). Reenviando em modo texto plano como fallback...")
            payload_fallback = {"chat_id": c, "text": texto}
            r = httpx.post(url, json=payload_fallback, timeout=30.0)

        if r.status_code == 200:
            data = r.json()
            logger.info(f"Mensagem enviada com sucesso ao chat {c}.")
            return {"status": "ok", "response": data}
        else:
            logger.error(f"Erro ao enviar mensagem Telegram: {r.status_code} {r.text}")
            return {"status": "error", "status_code": r.status_code, "detail": r.text}
    except Exception as e:
        logger.exception(f"Falha na requisição sendMessage: {e}")
        return {"status": "error", "detail": str(e)}


def enviar_foto_telegram(
    png_bytes: bytes,
    filename: str = "grafico_curva.png",
    token: Optional[str] = None,
    chat_id: Optional[str] = None
) -> Dict[str, Any]:
    """Envia imagem PNG via Telegram Bot API (sendPhoto)."""
    t, c = _obter_credenciais(token, chat_id)
    if not t or not c:
        return {"status": "skipped", "reason": "Credenciais não configuradas"}

    url = f"https://api.telegram.org/bot{t}/sendPhoto"
    data = {"chat_id": c}
    files = {"photo": (filename, png_bytes, "image/png")}
    try:
        r = httpx.post(url, data=data, files=files, timeout=45.0)
        if r.status_code == 200:
            resp = r.json()
            logger.info(f"Gráfico PNG enviado com sucesso ao chat {c}.")
            return {"status": "ok", "response": resp}
        else:
            logger.error(f"Erro ao enviar foto Telegram: {r.status_code} {r.text}")
            return {"status": "error", "status_code": r.status_code, "detail": r.text}
    except Exception as e:
        logger.exception(f"Falha na requisição sendPhoto: {e}")
        return {"status": "error", "detail": str(e)}


def enviar_documento_telegram(
    xlsx_bytes: bytes,
    filename: str = "relatorio_diario.xlsx",
    token: Optional[str] = None,
    chat_id: Optional[str] = None
) -> Dict[str, Any]:
    """Envia arquivo/planilha via Telegram Bot API (sendDocument)."""
    t, c = _obter_credenciais(token, chat_id)
    if not t or not c:
        return {"status": "skipped", "reason": "Credenciais não configuradas"}

    url = f"https://api.telegram.org/bot{t}/sendDocument"
    data = {"chat_id": c}
    files = {"document": (filename, xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    try:
        r = httpx.post(url, data=data, files=files, timeout=45.0)
        if r.status_code == 200:
            resp = r.json()
            logger.info(f"Documento XLSX enviado com sucesso ao chat {c}.")
            return {"status": "ok", "response": resp}
        else:
            logger.error(f"Erro ao enviar documento Telegram: {r.status_code} {r.text}")
            return {"status": "error", "status_code": r.status_code, "detail": r.text}
    except Exception as e:
        logger.exception(f"Falha na requisição sendDocument: {e}")
        return {"status": "error", "detail": str(e)}


def enviar_relatorio_completo_telegram(
    titulo: str,
    data_ref: Optional[date] = None,
    token: Optional[str] = None,
    chat_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Envia o relatório diário completo na ordem estrita exigida pela seção 8:
    1. Mensagem de texto (resumo)
    2. Imagem PNG (gráfico de curvas)
    3. Documento (.xlsx com 3 abas)
    """
    if data_ref is None:
        data_ref = date.today()

    logger.info(f"[{titulo}] Iniciando envio do relatório diário para o Telegram (Data: {data_ref})...")

    # 1. Texto (resumo)
    texto = formatar_mensagem_resumo(titulo, data_ref=data_ref)
    res_texto = enviar_mensagem_telegram(texto, token=token, chat_id=chat_id)

    # 2. Foto (gráfico PNG)
    png_bytes = gerar_grafico_curvas(titulo, data_ref=data_ref)
    nome_png = f"grafico_{titulo.replace(' ', '_')}_{data_ref.strftime('%Y%m%d')}.png"
    res_foto = enviar_foto_telegram(png_bytes, filename=nome_png, token=token, chat_id=chat_id)

    # 3. Documento (.xlsx)
    xlsx_bytes = gerar_planilha_diaria(titulo, data_ref=data_ref)
    nome_xlsx = f"relatorio_{titulo.replace(' ', '_')}_{data_ref.strftime('%Y%m%d')}.xlsx"
    res_doc = enviar_documento_telegram(xlsx_bytes, filename=nome_xlsx, token=token, chat_id=chat_id)

    logger.info(f"[{titulo}] Envio ao Telegram finalizado.")
    return {
        "titulo": titulo,
        "data_ref": data_ref,
        "envio_texto": res_texto,
        "envio_foto": res_foto,
        "envio_documento": res_doc,
    }
