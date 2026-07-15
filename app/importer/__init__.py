# Pacote importer para processamento de protocolos e extratos
from app.importer.import_lotes import import_pdf_lotes, parse_protocol_pdf

# Alias para clareza em orquestrações
process_import_directory = import_pdf_lotes

__all__ = ["import_pdf_lotes", "parse_protocol_pdf", "process_import_directory"]
