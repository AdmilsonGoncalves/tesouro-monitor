import csv
import io
import logging
from datetime import datetime, date
from decimal import Decimal
from typing import Dict, Any, List, Optional, Tuple

import httpx
from sqlalchemy import select

from app.db.models import PrecoDiario, TituloMonitorado
from app.db.session import get_session

logger = logging.getLogger("app.collector.csv_oficial")

PRIMARY_CSV_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
    "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv"
)

CKAN_API_URL = (
    "https://www.tesourotransparente.gov.br/ckan/api/3/action/package_show?"
    "id=taxas-dos-titulos-ofertados-pelo-tesouro-direto"
)


def get_csv_url() -> str:
    """
    Tenta descobrir a URL atualizada do CSV via API CKAN.
    Em caso de falha ou timeout, utiliza a URL primária direta conhecida.
    """
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(CKAN_API_URL)
            if resp.status_code == 200:
                data = resp.json()
                resources = data.get("result", {}).get("resources", [])
                for res in resources:
                    if res.get("format", "").upper() == "CSV" or "precotaxatesourodireto.csv" in res.get("url", ""):
                        url = res.get("url")
                        if url:
                            logger.info(f"URL descoberta via API CKAN: {url}")
                            return url
    except Exception as e:
        logger.warning(f"Falha ao consultar API CKAN ({e}). Usando URL primária hardcoded.")

    return PRIMARY_CSV_URL


def fetch_csv_content(url: str) -> str:
    """Faz download do conteúdo do CSV usando httpx."""
    logger.info(f"Fazendo download de {url} ...")
    with httpx.Client(timeout=45.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        # O CSV oficial utiliza encoding latin1
        try:
            return resp.content.decode("latin1")
        except UnicodeDecodeError:
            return resp.content.decode("utf-8", errors="replace")


def _parse_decimal(val_str: Optional[str]) -> Optional[Decimal]:
    if not val_str:
        return None
    cleaned = val_str.strip().replace(".", "").replace(",", ".")
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except Exception:
        return None


def update_precos_diarios_csv() -> Dict[str, Any]:
    """
    Baixa o CSV oficial D0, analisa as linhas correspondentes aos títulos monitorados
    ativos e atualiza ou insere na tabela precos_diarios.
    Retorna resumo da operação.
    """
    url = get_csv_url()
    content = fetch_csv_content(url)

    # Carregar títulos monitorados ativos do banco (em estruturas Python simples)
    titulos_map: Dict[Tuple[date, str], str] = {}
    titulos_nomes: List[str] = []
    with get_session() as session:
        stmt = select(TituloMonitorado).where(TituloMonitorado.ativo == True)
        titulos_ativos = session.execute(stmt).scalars().all()
        for t in titulos_ativos:
            titulos_map[(t.data_vencimento, t.titulo.strip().lower())] = t.titulo
            titulos_nomes.append(t.titulo)

    if not titulos_map:
        logger.warning("Nenhum título monitorado ativo encontrado no banco de dados.")
        return {
            "inseridos": 0,
            "atualizados": 0,
            "linhas_lidas": 0,
            "ultimas_cotacoes": {},
        }

    reader = csv.DictReader(io.StringIO(content), delimiter=";")
    inseridos = 0
    atualizados = 0
    linhas_processadas = 0

    with get_session() as session:
        # Carregar objetos existentes para atualizar cotações caso haja retificação no CSV
        stmt_exist = select(PrecoDiario).where(PrecoDiario.fonte == "csv_oficial_d0")
        existentes = {
            (p.titulo, p.data_base, p.fonte): p
            for p in session.execute(stmt_exist).scalars().all()
        }

        for row in reader:
            linhas_processadas += 1
            data_venc_str = row.get("Data Vencimento", "").strip()
            tipo_titulo = row.get("Tipo Titulo", "").strip()
            data_base_str = row.get("Data Base", "").strip()

            if not data_venc_str or not data_base_str or not tipo_titulo:
                continue

            try:
                venc_date = datetime.strptime(data_venc_str, "%d/%m/%Y").date()
            except ValueError:
                continue

            # Checar se coincide com algum título ativo
            titulo_alvo_nome: Optional[str] = None
            tipo_lower = tipo_titulo.lower()

            for (map_venc, map_titulo_lower), nome_str in titulos_map.items():
                if map_venc == venc_date and map_titulo_lower.startswith(tipo_lower):
                    titulo_alvo_nome = nome_str
                    break

            if not titulo_alvo_nome:
                continue

            try:
                base_date = datetime.strptime(data_base_str, "%d/%m/%Y").date()
            except ValueError:
                continue

            taxa_compra = _parse_decimal(row.get("Taxa Compra Manha"))
            taxa_venda = _parse_decimal(row.get("Taxa Venda Manha"))
            pu_compra = _parse_decimal(row.get("PU Compra Manha"))
            pu_venda = _parse_decimal(row.get("PU Venda Manha"))

            chave = (titulo_alvo_nome, base_date, "csv_oficial_d0")
            preco_existente = existentes.get(chave)
            if preco_existente:
                preco_existente.taxa_compra = taxa_compra
                preco_existente.taxa_venda = taxa_venda
                preco_existente.pu_compra = pu_compra
                preco_existente.pu_venda = pu_venda
                atualizados += 1
                continue

            novo_preco = PrecoDiario(
                titulo=titulo_alvo_nome,
                data_base=base_date,
                taxa_compra=taxa_compra,
                taxa_venda=taxa_venda,
                pu_compra=pu_compra,
                pu_venda=pu_venda,
                fonte="csv_oficial_d0",
            )
            session.add(novo_preco)
            existentes[chave] = novo_preco
            inseridos += 1

    logger.info(
        f"Coleta CSV Oficial concluída. Linhas lidas: {linhas_processadas}. Inseridos: {inseridos}. Já existentes: {atualizados}."
    )

    # Buscar última cotação salva para os títulos monitorados
    ultimas_cotacoes = {}
    with get_session() as session:
        for t_nome in titulos_nomes:
            stmt_last = (
                select(PrecoDiario)
                .where(PrecoDiario.titulo == t_nome)
                .order_by(PrecoDiario.data_base.desc())
                .limit(1)
            )
            ult = session.execute(stmt_last).scalar_one_or_none()
            if ult:
                ultimas_cotacoes[t_nome] = {
                    "data_base": ult.data_base.strftime("%d/%m/%Y"),
                    "taxa_compra": float(ult.taxa_compra) if ult.taxa_compra else None,
                    "taxa_venda": float(ult.taxa_venda) if ult.taxa_venda else None,
                    "pu_compra": float(ult.pu_compra) if ult.pu_compra else None,
                    "pu_venda": float(ult.pu_venda) if ult.pu_venda else None,
                }

    return {
        "inseridos": inseridos,
        "atualizados": atualizados,
        "linhas_lidas": linhas_processadas,
        "ultimas_cotacoes": ultimas_cotacoes,
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    res = update_precos_diarios_csv()
    print("Resumo colector CSV Oficial:", res)
