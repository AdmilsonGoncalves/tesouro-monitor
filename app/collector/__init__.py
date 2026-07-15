# Pacote collector para ingestão de preços (CSV oficial D0, raspagem/API intradiária)
from app.collector.csv_oficial import update_precos_diarios_csv
from app.collector.intradia import coletar_preco_intradia

# Aliases de compatibilidade para exportação limpa
coletar_precos_oficiais_d0 = update_precos_diarios_csv
baixar_e_processar_csv = update_precos_diarios_csv

__all__ = [
    "update_precos_diarios_csv",
    "coletar_precos_oficiais_d0",
    "baixar_e_processar_csv",
    "coletar_preco_intradia",
]
