import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Dict, Any, Optional, Tuple, List

from bs4 import BeautifulSoup
import httpx
from sqlalchemy import select

from app.config import TITULOS_MONITORADOS
from app.db.models import PrecoDiario, PrecoIntradia, TituloMonitorado
from app.db.session import get_session
from app.engine.sinalizacao import executar_motor_sinalizacao
from app.notify.telegram import enviar_mensagem_telegram

logger = logging.getLogger("app.collector.intradia")

# Variável em memória para rastrear falhas consecutivas e evitar spam ao usuário (Seção 6)
_falhas_consecutivas = 0
MAX_FALHAS_ANTES_DE_ALERTA_LOG = 3

# URLs conhecidas do portal do Tesouro Direto
URL_PAGINA_PRECOS = "https://www.tesourodireto.com.br/titulos/precos-e-taxas.htm"
URL_API_JSON_TAXAS = "https://www.tesourodireto.com.br/json/taxasindicativas/taxasindicativas.json"

# Headers simulando navegador moderno de forma realista (Estratégia para contornar proteções básicas)
HEADERS_NAVEGADOR = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Sec-Ch-Ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Linux"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
    "Connection": "keep-alive"
}


def _limpar_numero(texto: str) -> Optional[Decimal]:
    if not texto:
        return None
    # Remove símbolos de moeda, porcentagem e espaços, substitui ponto de milhar e vírgula decimal
    s = texto.replace("R$", "").replace("%", "").strip()
    s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


def _tentar_coleta_via_json() -> Dict[str, Tuple[Decimal, Decimal]]:
    """Tenta obter os dados via endpoint JSON indicativo do Tesouro Direto."""
    resultados = {}
    try:
        with httpx.Client(headers=HEADERS_NAVEGADOR, timeout=15.0, follow_redirects=True) as client:
            r = client.get(URL_API_JSON_TAXAS)
            if r.status_code != 200:
                return {}
            data = r.json()
            # Navegar na estrutura do JSON (que geralmente tem response -> TrsrBdTradgList)
            lista = data.get("response", {}).get("TrsrBdTradgList", [])
            for item in lista:
                bd = item.get("TrsrBd", {})
                nome = bd.get("nm")
                if not nome:
                    continue
                # Normalizar nome, ex: "Tesouro IPCA+ 2040"
                taxa = _limpar_numero(str(bd.get("anualInvstmtRate", "")))
                pu = _limpar_numero(str(bd.get("untrInvstmtVal", "")))
                if taxa is not None and pu is not None:
                    resultados[nome.strip()] = (taxa, pu)
    except Exception as e:
        logger.debug(f"Coleta via JSON indicativo falhou: {e}")
    return list(resultados.items()) if not resultados else resultados


def _tentar_coleta_via_html(titulos: Optional[List[str]] = None) -> Dict[str, Tuple[Decimal, Decimal]]:
    """Tenta fazer o scraping da tabela HTML na página principal de preços e taxas."""
    if titulos is None:
        titulos = TITULOS_MONITORADOS
    resultados = {}
    try:
        with httpx.Client(headers=HEADERS_NAVEGADOR, timeout=20.0, follow_redirects=True) as client:
            r = client.get(URL_PAGINA_PRECOS)
            if r.status_code != 200:
                logger.debug(f"Scraping HTML retornou status {r.status_code}")
                return {}
            soup = BeautifulSoup(r.text, "html.parser")
            # Procurar linhas de tabelas ou cards de títulos
            linhas = soup.find_all("tr", class_=re.compile(r"td-.*|.*row.*", re.I))
            if not lines_or_tables(soup, resultados, titulos):
                pass
    except Exception as e:
        logger.debug(f"Scraping via HTML falhou: {e}")
    return list(resultados.items()) if not list(resultados.items()) else resultados


def lines_or_tables(soup: BeautifulSoup, resultados: dict, titulos: List[str]) -> bool:
    # Busca genérica por células que contenham o título e valores
    tabelas = soup.find_all("table")
    encontrou = False
    for tabela in tabelas:
        for row in tabela.find_all("tr"):
            cols = [col.get_text(strip=True) for col in row.find_all(["td", "th"])]
            if len(cols) >= 3:
                for t_mon in titulos:
                    if t_mon.lower() in cols[0].lower():
                        taxa = _limpar_numero(cols[1])
                        pu = _limpar_numero(cols[2])
                        if taxa is not None and pu is not None:
                            resultados[t_mon] = (taxa, pu)
                            encontrou = True
    return encontrou


def coletar_preco_intradia(titulos: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Executa a coleta intradiária 'best effort'.
    Se falhar 3 vezes seguidas, emite log WARNING de acordo com a especificação (Seção 6),
    sem enviar notificações de erro ao usuário via Telegram, confiando no fallback D0 (18h00).
    """
    global _falhas_consecutivas

    if titulos is None:
        titulos = TITULOS_MONITORADOS

    logger.info("Iniciando coleta intradiária (scraping/JSON best-effort)...")

    # 1. Tentar primeiro pelo JSON, depois HTML
    dados_coletados = _tentar_coleta_via_json()
    if not dados_coletados:
        dados_coletados = _tentar_coleta_via_html(titulos)

    if not dados_coletados:
        _falhas_consecutivas += 1
        msg = f"Falha ao coletar dados intradiários do Tesouro Direto (Provável bloqueio WAF/Akamai ou indisponibilidade). Tentativa com falha nº {_falhas_consecutivas}."
        if _falhas_consecutivas >= MAX_FALHAS_ANTES_DE_ALERTA_LOG:
            logger.warning(msg + " [WARNING: Scraper intradiário falhou >= 3x. A cotação oficial D0 ao fim do dia cobrirá a lacuna.]")
        else:
            logger.info(msg)
        return {"status": "error", "falhas_consecutivas": _falhas_consecutivas, "coletados": {}}

    agora = datetime.now()
    fonte_intradia = f"intradia_{agora.strftime('%Y%m%d_%H%M')}"
    registros_salvos = {}

    with get_session() as session:
        for t_nome in titulos:
            if t_nome not in dados_coletados:
                # Tentar match parcial
                encontrado = False
                for k, (taxa, pu) in dados_coletados.items():
                    if t_nome.lower() in k.lower() or k.lower() in t_nome.lower():
                        dados_t = (taxa, pu)
                        encontrado = True
                        break
                if not encontrado:
                    continue
            else:
                dados_t = dados_coletados[t_nome]

            taxa_venda, pu_venda = dados_t

            # Verificar no banco se o título existe em titulos_monitorados
            tit = session.get(TituloMonitorado, t_nome)
            if not tit:
                continue

            # Checar última cotação intradiária registrada para verificar se houve mudança
            stmt_ut = (
                select(PrecoIntradia)
                .where(PrecoIntradia.titulo == t_nome)
                .order_by(PrecoIntradia.coletado_em.desc())
                .limit(1)
            )
            ult = session.execute(stmt_ut).scalar_one_or_none()
            mudou = True
            if ult and ult.pu_venda == pu_venda and ult.taxa_venda == taxa_venda:
                mudou = False

            # Inserir em precos_intradia
            novo_intra = PrecoIntradia(
                titulo=t_nome,
                coletado_em=agora,
                taxa_venda=taxa_venda,
                pu_venda=pu_venda,
                mudou_desde_ultima_leitura=mudou
            )
            session.add(novo_intra)

            # Só armazenar/atualizar em precos_diarios se mudou ou se ainda não tem registro intradiário hoje
            if mudou:
                stmt_pd = select(PrecoDiario).where(
                    PrecoDiario.titulo == t_nome,
                    PrecoDiario.data_base == agora.date(),
                    PrecoDiario.fonte == fonte_intradia
                )
                pd_existente = session.execute(stmt_pd).scalar_one_or_none()
                if not pd_existente:
                    novo_diario = PrecoDiario(
                        titulo=t_nome,
                        data_base=agora.date(),
                        taxa_venda=taxa_venda,
                        pu_venda=pu_venda,
                        fonte=fonte_intradia
                    )
                    session.add(novo_diario)
                else:
                    pd_existente.pu_venda = pu_venda
                    pd_existente.taxa_venda = taxa_venda

            registros_salvos[t_nome] = {"pu_venda": float(pu_venda), "taxa_venda": float(taxa_venda), "mudou": mudou}

        session.commit()

    if not registros_salvos:
        _falhas_consecutivas += 1
        msg = f"Nenhuma cotação encontrada para os títulos monitorados ({titulos}). Tentativa com falha nº {_falhas_consecutivas}."
        if _falhas_consecutivas >= MAX_FALHAS_ANTES_DE_ALERTA_LOG:
            logger.warning(msg)
        else:
            logger.info(msg)
        return {"status": "error", "falhas_consecutivas": _falhas_consecutivas, "coletados": {}}

    _falhas_consecutivas = 0
    logger.info(f"Coleta intradiária salva com sucesso: {registros_salvos}")

    # Rodar motor de sinalização para os títulos que tiveram alteração no preço ou nova leitura
    for t_nome, info in registros_salvos.items():
        if info["mudou"]:
            try:
                from app.engine.sinalizacao import verificar_sinalizacao_titulo
                res_sin = verificar_sinalizacao_titulo(t_nome, data_ref=agora.date())
                alerta = res_sin.get("alerta_gerado")
                if alerta:
                    # Disparar notificação Telegram de alerta intradiário se um novo alerta foi gerado
                    from app.notify.telegram import formatar_mensagem_resumo
                    texto_msg = formatar_mensagem_resumo(t_nome, data_ref=agora.date())
                    enviar_mensagem_telegram(f"🔔 *ALERTA INTRADIÁRIO DETECTADO!*\n\n{texto_msg}")
            except Exception as e:
                logger.error(f"Erro ao rodar sinalização intradiária para {t_nome}: {e}")

    return {"status": "ok", "falhas_consecutivas": 0, "coletados": registros_salvos}
