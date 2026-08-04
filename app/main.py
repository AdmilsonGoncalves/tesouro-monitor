import logging
import sys
from datetime import date
from typing import Optional

from alembic import command
from alembic.config import Config
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
import signal

from app.collector.csv_oficial import update_precos_diarios_csv
from app.collector.intradia import coletar_preco_intradia
from app.config import DATABASE_URL, TITULOS_MONITORADOS, TZ
from app.db.models import EstadoCiclo, TituloMonitorado
from app.db.session import get_session
from app.engine.curva_teorica import eh_dia_util
from app.engine.sinalizacao import verificar_sinalizacao_titulo
from app.importer import process_import_directory
from app.notify.telegram import enviar_relatorio_completo_telegram

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("app.main")


def run_migrations():
    """Roda as migrações do Alembic ao iniciar a aplicação."""
    logger.info("Verificando e executando migrações do banco de dados via Alembic...")
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")
    logging.getLogger().setLevel(logging.INFO)
    logger.info("Migrações concluídas com sucesso!")


def check_and_seed_titles():
    """Garante que os títulos configurados em TITULOS_MONITORADOS estão cadastrados."""
    with get_session() as session:
        # Desativa os títulos que não estão mais no .env e reativa os que estão
        titulos_banco = session.execute(select(TituloMonitorado)).scalars().all()
        for t in titulos_banco:
            if t.titulo not in TITULOS_MONITORADOS and t.ativo:
                logger.info(f"Desativando título monitorado (removido do .env): {t.titulo}")
                t.ativo = False
            elif t.titulo in TITULOS_MONITORADOS and not t.ativo:
                logger.info(f"Reativando título monitorado: {t.titulo}")
                t.ativo = True

        for titulo_nome in TITULOS_MONITORADOS:
            titulo = session.get(TituloMonitorado, titulo_nome)
            if not titulo:
                logger.info(f"Cadastrando novo título monitorado: {titulo_nome}")
                ano_str = [w for w in titulo_nome.split() if w.isdigit() and len(w) == 4]
                ano = int(ano_str[0]) if ano_str else 2040
                vencimento = date(ano, 8, 15)

                t = TituloMonitorado(titulo=titulo_nome, data_vencimento=vencimento, ativo=True)
                session.add(t)
                session.flush()

                estado = EstadoCiclo(titulo=titulo_nome, modo="acumulando", desde=date.today())
                session.add(estado)
        session.commit()
    logger.info(f"Títulos monitorados ativos no sistema: {TITULOS_MONITORADOS}")


# =====================================================================
# JOBS AGENDADOS (Seção 9)
# =====================================================================


def import_lotes_job():
    """Job 1: Ingestão e processamento de extratos PDFs em lotes_import/ a cada 60 min ou no startup."""
    logger.info("Executando job: import_lotes_job...")
    try:
        res = process_import_directory()
        logger.info(f"import_lotes_job finalizado. Resumo: {res}")
    except Exception as e:
        logger.exception(f"Erro no import_lotes_job: {e}")


def coleta_intradia_job():
    """Job 2: Coleta intradiária das 09h30 às 18h00 em dias úteis."""
    hoje = date.today()
    if not eh_dia_util(hoje):
        logger.info(f"Hoje ({hoje.strftime('%d/%m/%Y')}) não é dia útil bancário no Brasil. Coleta intradiária ignorada.")
        return

    logger.info("Executando job: coleta_intradia_job...")
    try:
        res = coletar_preco_intradia()
        logger.info(f"coleta_intradia_job finalizado. Resumo: {res}")
    except Exception as e:
        logger.exception(f"Erro no coleta_intradia_job: {e}")


def fechamento_diario_job(data_ref: Optional[date] = None):
    """
    Job 3: Fechamento diário (~18h30 em dias úteis).
    Ordem estrita:
    1. Baixar CSV D0 do Tesouro Transparente.
    2. Atualizar precos_diarios.
    3. Rodar motor de sinalização + cálculo fiscal.
    4. Gerar gráfico PNG + planilha Excel.
    5. Enviar notificação completa ao Telegram (texto -> foto -> documento).
    """
    if data_ref is None:
        data_ref = date.today()

    if not eh_dia_util(data_ref):
        logger.info(f"Data ({data_ref.strftime('%d/%m/%Y')}) não é dia útil bancário. Fechamento diário ignorado.")
        return

    logger.info(f"=== Executando job: fechamento_diario_job para {data_ref.strftime('%d/%m/%Y')} ===")
    try:
        # 1 & 2. Baixar CSV e atualizar precos_diarios
        res_csv = update_precos_diarios_csv()
        logger.info(f"Ingestão CSV D0 concluída: {res_csv}")

        # 3, 4 & 5. Para cada título monitorado ativo, rodar sinalização, gerar artefatos e notificar
        with get_session() as session:
            titulos_ativos = [t.titulo for t in session.execute(
                select(TituloMonitorado).where(TituloMonitorado.ativo == True)
            ).scalars().all()]

        for titulo in titulos_ativos:
            logger.info(f"Processando fechamento para título: {titulo} ...")
            try:
                # Rodar verificação de sinalização/alerta
                verificar_sinalizacao_titulo(titulo, data_ref=data_ref)
                # Enviar relatório diário completo ao Telegram (resumo texto -> gráfico PNG -> planilha XLSX)
                res_notif = enviar_relatorio_completo_telegram(titulo, data_ref=data_ref)
                logger.info(f"Relatório de fechamento para [{titulo}] despachado: {res_notif.get('titulo')}")
            except Exception as e:
                logger.exception(f"Erro ao processar fechamento para título [{titulo}]: {e}")
                continue

        logger.info("=== fechamento_diario_job finalizado com sucesso ===")
    except Exception as e:
        logger.exception(f"Erro crítico no fechamento_diario_job: {e}")


def init_scheduler() -> BlockingScheduler:
    """Configura e retorna a instância do agendador APScheduler com os 3 jobs programados."""
    scheduler = BlockingScheduler(timezone=TZ)

    # Job 1: A cada 60 minutos
    scheduler.add_job(
        import_lotes_job,
        IntervalTrigger(minutes=60, timezone=TZ),
        id="import_lotes_job",
        name="Processar novos arquivos de lote (PDFs)",
        replace_existing=True,
    )

    # Job 2: A cada 1 hora entre 09h e 17h de segunda a sexta no minuto 30 (09:30, 10:30 ... 17:30)
    scheduler.add_job(
        coleta_intradia_job,
        CronTrigger(day_of_week="mon-fri", hour="9-17", minute="30", timezone=TZ),
        id="coleta_intradia_job",
        name="Coleta intradiária best-effort",
        replace_existing=True,
    )

    # Job 3: Às 18h30 de segunda a sexta
    scheduler.add_job(
        fechamento_diario_job,
        CronTrigger(day_of_week="mon-fri", hour="18", minute="30", timezone=TZ),
        id="fechamento_diario_job",
        name="Fechamento diário e envio de relatório completo",
        replace_existing=True,
    )

    return scheduler


def main():
    logger.info("=====================================================")
    logger.info("   TESOURO MONITOR — ORQUESTRAÇÃO DIÁRIA INICIADA    ")
    logger.info("=====================================================")
    
    run_migrations()
    check_and_seed_titles()

    # Execução inicial imediata da varredura de PDFs na subida do container
    import_lotes_job()

    scheduler = init_scheduler()
    logger.info("Jobs agendados no APScheduler:")
    for job in scheduler.get_jobs():
        next_run = getattr(job, "next_run_time", "Agendado para quando o scheduler iniciar")
        logger.info(f"  • [{job.id}] {job.name} -> Próxima execução: {next_run}")

    logger.info("Scheduler ativo. Pressione Ctrl+C ou envie SIGTERM para encerramento limpo.")
    
    def _sigterm_handler(signum, frame):
        logger.info("Recebido sinal SIGTERM. Encerrando aplicação graciosamente...")
        try:
            scheduler.shutdown(wait=False)
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, _sigterm_handler)

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Encerrando aplicação graciosamente...")
        scheduler.shutdown()
        logger.info("Tesouro Monitor finalizado.")


if __name__ == "__main__":
    main()
