import logging
import re
import shutil
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Optional, Dict, Any, List

import pdfplumber
from sqlalchemy import select

from app.config import LOTES_IMPORT_DIR, LOTES_PROCESSED_DIR
from app.db.models import Lote, TituloMonitorado
from app.db.session import get_session

logger = logging.getLogger("app.importer")


def _detectar_tipo_operacao(full_text: str) -> str:
    """Identifica se o protocolo é de 'compra' ou 'resgate'."""
    op_match = re.search(r"Opera[çc][õo]es\s+([^\n]+)", full_text, re.IGNORECASE)
    if op_match:
        op_raw = op_match.group(1).strip().lower()
        if "resgate" in op_raw or "venda" in op_raw:
            return "resgate"
        if any(k in op_raw for k in ("investimento", "compra", "aplicacao", "aplicação")):
            return "compra"

    if re.search(r"pedido de resgate|resgate conclu[ií]do", full_text, re.IGNORECASE):
        return "resgate"
    return "compra"


def parse_protocol_pdf(pdf_path: Path) -> Dict[str, Any]:
    """
    Extrai informações de um PDF de Protocolo de Operação do Tesouro Direto / Ágora.
    Retorna dicionário contendo: protocolo_origem, tipo_operacao, data_compra,
    titulo, quantidade, pu_compra, taxa_contratada, valor_investido.
    """
    if not pdf_path.exists() or not pdf_path.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {pdf_path}")

    text_pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            extracted = page.extract_text()
            if extracted:
                text_pages.append(extracted)

    full_text = "\n".join(text_pages)

    # 1. Protocolo e Tipo de Operação
    prot_match = (
        re.search(r"Protocolo\s*\(?(\d+)\)?", full_text, re.IGNORECASE)
        or re.search(r"Protocolo/(\d+)", full_text, re.IGNORECASE)
    )
    protocolo_origem = prot_match.group(1) if prot_match else pdf_path.stem
    tipo_operacao = _detectar_tipo_operacao(full_text)

    # 2. Data da Operação
    data_match = re.search(r"Data da Oper[a-zçã]+\s+(\d{2}/\d{2}/\d{4})", full_text, re.IGNORECASE)
    if not data_match:
        raise ValueError(f"Não foi possível extrair a 'Data da Operação' em {pdf_path.name}")
    data_compra = datetime.strptime(data_match.group(1), "%d/%m/%Y").date()

    # 3. Título
    # Procura padrões comuns como 'Tesouro IPCA+ 2040', 'Tesouro Selic 2029', etc.
    titulo_match = re.search(r"(Tesouro\s+[A-Za-z+\s]+\d{4})", full_text, re.IGNORECASE)
    if not titulo_match:
        raise ValueError(f"Não foi possível identificar o nome do título em {pdf_path.name}")
    titulo = titulo_match.group(1).strip()

    # 4. Quantidade de títulos
    qtd_match = re.search(r"Quantidade de t[ií]tulos\s+([\d,.]+)", full_text, re.IGNORECASE)
    if not qtd_match:
        raise ValueError(f"Não foi possível extrair a 'Quantidade de títulos' em {pdf_path.name}")
    quantidade = Decimal(qtd_match.group(1).replace(".", "").replace(",", "."))

    # 5. Valor unitário (PU de compra)
    pu_match = re.search(r"Valor unit[aá]rio\s+R\$\s*([\d,.]+)", full_text, re.IGNORECASE)
    if not pu_match:
        raise ValueError(f"Não foi possível extrair o 'Valor unitário' em {pdf_path.name}")
    pu_compra = Decimal(pu_match.group(1).replace(".", "").replace(",", "."))

    # 6. Rentabilidade (taxa contratada)
    taxa_match = re.search(r"Rentabilidade\s+([\d,.]+)\s*%", full_text, re.IGNORECASE)
    if not taxa_match:
        raise ValueError(f"Não foi possível extrair a 'Rentabilidade' (taxa) em {pdf_path.name}")
    taxa_contratada = Decimal(taxa_match.group(1).replace(".", "").replace(",", "."))

    # 7. Valor investido (usamos o Valor líquido da operação de compra)
    val_match = (
        re.search(r"Valor l[ií]quido\s+R\$\s*([\d,.]+)", full_text, re.IGNORECASE)
        or re.search(r"Valor total\s+R\$\s*([\d,.]+)", full_text, re.IGNORECASE)
        or re.search(r"Valor bruto\s+R\$\s*([\d,.]+)", full_text, re.IGNORECASE)
    )
    if not val_match:
        raise ValueError(f"Não foi possível extrair o 'Valor líquido/investido' em {pdf_path.name}")
    valor_investido = Decimal(val_match.group(1).replace(".", "").replace(",", "."))

    return {
        "protocolo_origem": protocolo_origem,
        "tipo_operacao": tipo_operacao,
        "data_compra": data_compra,
        "titulo": titulo,
        "quantidade": quantidade,
        "pu_compra": pu_compra,
        "taxa_contratada": taxa_contratada,
        "valor_investido": valor_investido,
    }


def _aplicar_resgate_fifo(session, data: Dict[str, Any], filename: str) -> str:
    """
    Aplica um resgate (venda) sobre os lotes abertos do título em ordem FIFO.
    Retorna 'aplicado' ou 'ignorado'.
    """
    # Se este protocolo de resgate foi cadastrado erroneamente como compra antes da correção, remove-o
    lote_incorreto = session.execute(
        select(Lote).where(Lote.protocolo_origem == data["protocolo_origem"])
    ).scalar_one_or_none()
    if lote_incorreto:
        logger.warning(
            f"[{filename}] Removendo lote incorreto (ID={lote_incorreto.id}) cadastrado "
            f"anteriormente como compra para o protocolo de resgate {data['protocolo_origem']}."
        )
        session.delete(lote_incorreto)
        session.flush()

    # Evitar reaplicação se já houver lote fechado com a mesma data_venda e pu_venda
    ja_vendido = session.execute(
        select(Lote).where(
            Lote.titulo == data["titulo"],
            Lote.data_venda == data["data_compra"],
            Lote.pu_venda == data["pu_compra"],
            Lote.status == "vendido",
        )
    ).scalars().first()
    if ja_vendido:
        logger.info(
            f"[{filename}] Resgate em {data['data_compra']} (PU {data['pu_compra']}) já registrado. Ignorando duplicação."
        )
        return "ignorado"

    lotes_abertos = session.execute(
        select(Lote)
        .where(Lote.titulo == data["titulo"], Lote.status == "aberto")
        .order_by(Lote.data_compra.asc(), Lote.id.asc())
    ).scalars().all()

    total_disponivel = sum((Decimal(l.quantidade) for l in lotes_abertos), Decimal("0"))
    if total_disponivel <= 0:
        raise ValueError(
            f"Nenhum lote aberto disponível para resgate de '{data['titulo']}' ({filename})."
        )

    qtd_resgate = Decimal(data["quantidade"])
    if total_disponivel + Decimal("0.0001") < qtd_resgate:
        logger.warning(
            f"[{filename}] Quantidade disponível ({total_disponivel}) menor que a resgatada ({qtd_resgate}). "
            "Liquidando todos os lotes abertos."
        )

    restante = qtd_resgate
    for lote in lotes_abertos:
        if restante <= 0:
            break
        qtd_lote = Decimal(lote.quantidade)
        if qtd_lote <= restante:
            lote.status = "vendido"
            lote.data_venda = data["data_compra"]
            lote.pu_venda = data["pu_compra"]
            restante -= qtd_lote
        else:
            nova_qtd = (qtd_lote - restante).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            proporcao = nova_qtd / qtd_lote
            lote.quantidade = nova_qtd
            lote.valor_investido = (Decimal(lote.valor_investido) * proporcao).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            restante = Decimal("0")

    logger.info(
        f"[{filename}] Resgate aplicado (FIFO): Protocolo {data['protocolo_origem']}, "
        f"Qtd={qtd_resgate}, PU={data['pu_compra']}, Data={data['data_compra']}"
    )
    return "aplicado"


def import_pdf_lotes() -> Dict[str, Any]:
    """
    Varre a pasta LOTES_IMPORT_DIR por PDFs novos (ignorando subpasta processed/),
    extrai os dados e insere na tabela lotes sem duplicar.
    Move PDFs processados com sucesso para LOTES_PROCESSED_DIR.
    """
    if not LOTES_IMPORT_DIR.exists():
        LOTES_IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    if not LOTES_PROCESSED_DIR.exists():
        LOTES_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    pdf_files = [f for f in LOTES_IMPORT_DIR.glob("*.pdf") if f.is_file()]
    logger.info(f"Iniciando varredura em {LOTES_IMPORT_DIR}. Encontrados {len(pdf_files)} arquivos PDF.")

    success_count = 0
    fail_count = 0
    skipped_count = 0
    errors: List[str] = []

    parsed_items: List[tuple[Path, Dict[str, Any]]] = []
    for pdf_path in sorted(pdf_files):
        try:
            data = parse_protocol_pdf(pdf_path)
            logger.debug(f"Extraído de {pdf_path.name}: {data}")
            parsed_items.append((pdf_path, data))
        except Exception as e:
            fail_count += 1
            err_msg = f"Falha ao processar arquivo {pdf_path.name}: {e}"
            logger.error(err_msg, exc_info=True)
            errors.append(err_msg)

    # Ordenar cronologicamente por data da operação (compras antes de resgates na mesma data)
    parsed_items.sort(
        key=lambda item: (
            item[1]["data_compra"],
            0 if item[1].get("tipo_operacao", "compra") != "resgate" else 1,
            int(item[1]["protocolo_origem"]) if str(item[1]["protocolo_origem"]).isdigit() else 0,
            item[0].name,
        )
    )

    for pdf_path, data in parsed_items:
        try:

            with get_session() as session:
                # Checar/garantir se o título existe no titulos_monitorados
                titulo_db = session.get(TituloMonitorado, data["titulo"])
                if not titulo_db:
                    logger.warning(
                        f"Título '{data['titulo']}' extraído de {pdf_path.name} não está cadastrado. Cadastrando automaticamente..."
                    )
                    # Inferindo ano de vencimento se não existir
                    ano_str = [w for w in data["titulo"].split() if w.isdigit() and len(w) == 4]
                    ano = int(ano_str[0]) if ano_str else 2040
                    titulo_db = TituloMonitorado(
                        titulo=data["titulo"], data_vencimento=date(ano, 8, 15), ativo=True
                    )
                    session.add(titulo_db)
                    session.flush()

                if data.get("tipo_operacao", "compra") == "resgate":
                    resultado_resgate = _aplicar_resgate_fifo(session, data, pdf_path.name)
                    if resultado_resgate == "ignorado":
                        skipped_count += 1
                    else:
                        success_count += 1
                else:
                    # Checar deduplicação: chave única primária pelo protocolo_origem ou secundária por atributos do lote
                    stmt = select(Lote).where(
                        Lote.protocolo_origem == data["protocolo_origem"]
                    )
                    existing = session.execute(stmt).scalar_one_or_none()
                    if not existing:
                        stmt_sec = select(Lote).where(
                            Lote.titulo == data["titulo"],
                            Lote.data_compra == data["data_compra"],
                            Lote.quantidade == data["quantidade"],
                            Lote.pu_compra == data["pu_compra"],
                        )
                        existing = session.execute(stmt_sec).scalar_one_or_none()

                    if existing:
                        logger.info(
                            f"[{pdf_path.name}] Lote já existente no banco (Protocolo {existing.protocolo_origem}). Ignorando duplicação."
                        )
                        skipped_count += 1
                    else:
                        novo_lote = Lote(
                            titulo=data["titulo"],
                            data_compra=data["data_compra"],
                            quantidade=data["quantidade"],
                            pu_compra=data["pu_compra"],
                            taxa_contratada=data["taxa_contratada"],
                            valor_investido=data["valor_investido"],
                            status="aberto",
                            protocolo_origem=data["protocolo_origem"],
                        )
                        session.add(novo_lote)
                        logger.info(
                            f"[{pdf_path.name}] Novo lote cadastrado: Protocolo {data['protocolo_origem']}, Qtd={data['quantidade']}, PU={data['pu_compra']}, Investido=R$ {data['valor_investido']}"
                        )
                        success_count += 1

            # Mover arquivo para processed/ após persistência bem-sucedida
            dest_path = LOTES_PROCESSED_DIR / pdf_path.name
            shutil.move(str(pdf_path), str(dest_path))
            logger.info(f"Arquivo {pdf_path.name} movido para {dest_path}")

        except Exception as e:
            fail_count += 1
            err_msg = f"Falha ao processar arquivo {pdf_path.name}: {e}"
            logger.error(err_msg, exc_info=True)
            errors.append(err_msg)

    # Sumarização geral dos lotes em banco
    with get_session() as session:
        stmt_all = select(Lote).where(Lote.status == "aberto")
        lotes_abertos = session.execute(stmt_all).scalars().all()
        total_qtd = sum(l.quantidade for l in lotes_abertos)
        total_investido = sum(l.valor_investido for l in lotes_abertos)

    logger.info(
        f"Concluída importação. Novos: {success_count}, Duplicados/Atualizados: {skipped_count}, Falhas: {fail_count}."
    )
    logger.info(f"Resumo Posição Aberta em Banco -> Total Qtd: {total_qtd}, Total Investido: R$ {total_investido:,.2f}")

    return {
        "success_count": success_count,
        "skipped_count": skipped_count,
        "fail_count": fail_count,
        "errors": errors,
        "total_lotes_abertos": len(lotes_abertos),
        "total_quantidade": total_qtd,
        "total_valor_investido": total_investido,
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    import_pdf_lotes()
