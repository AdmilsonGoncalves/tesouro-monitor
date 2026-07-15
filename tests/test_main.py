import unittest
from unittest.mock import patch

from app.main import init_scheduler, import_lotes_job, coleta_intradia_job, fechamento_diario_job


class TestMainScheduler(unittest.TestCase):
    def test_init_scheduler_registra_jobs(self):
        scheduler = init_scheduler()
        jobs = {job.id: job for job in scheduler.get_jobs()}
        
        self.assertIn("import_lotes_job", jobs)
        self.assertIn("coleta_intradia_job", jobs)
        self.assertIn("fechamento_diario_job", jobs)

    @patch("app.main.process_import_directory")
    def test_import_lotes_job_nao_quebra(self, mock_process):
        mock_process.return_value = {"processados": 1}
        try:
            import_lotes_job()
        except Exception as e:
            self.fail(f"import_lotes_job levantou exceção indevidamente: {e}")

    @patch("app.main.eh_dia_util")
    @patch("app.main.coletar_preco_intradia")
    def test_coleta_intradia_ignora_feriado(self, mock_coletar, mock_util):
        mock_util.return_value = False  # Simula feriado ou fim de semana
        coleta_intradia_job()
        mock_coletar.assert_not_called()

    @patch("app.main.eh_dia_util")
    @patch("app.main.update_precos_diarios_csv")
    def test_fechamento_diario_ignora_feriado(self, mock_update, mock_util):
        mock_util.return_value = False  # Simula feriado
        fechamento_diario_job()
        mock_update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
