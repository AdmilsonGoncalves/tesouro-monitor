import os
import urllib.parse
from pathlib import Path
from dotenv import load_dotenv

# Carregar variáveis de ambiente de /etc/opt/tesouro-monitor/.env e do arquivo .env local
load_dotenv("/etc/opt/tesouro-monitor/.env", override=True)
load_dotenv(override=True)

BASE_DIR = Path(__file__).resolve().parent.parent


import json


def _normalize_db_url(raw_url: str) -> str:
    url = raw_url
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    if "@" in url:
        creds, host = url.rsplit("@", 1)
        if "://" in creds:
            scheme, rest = creds.split("://", 1)
            if ":" in rest:
                user, pw = rest.split(":", 1)
                pw_clean = urllib.parse.unquote_plus(pw)
                pw_enc = urllib.parse.quote_plus(pw_clean)
                url = f"{scheme}://{user}:{pw_enc}@{host}"
    return url


# Banco de dados (normalizando para psycopg 3 no SQLAlchemy 2 e escapando caracteres especiais)
_raw_db_url = os.getenv("DATABASE_URL", "postgresql+psycopg://tesouro:tesouro_secret@localhost:5432/tesouro_monitor")
DATABASE_URL = _normalize_db_url(_raw_db_url)

# Configurações de notificação Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Lista de títulos monitorados (parâmetro array de strings vindo de variável separada por vírgula ou JSON)
_titulos_raw = os.getenv("TITULOS_MONITORADOS", "Tesouro IPCA+ 2040")
try:
    _parsed = json.loads(_titulos_raw)
    TITULOS_MONITORADOS = [str(t).strip() for t in _parsed if str(t).strip()]
except (json.JSONDecodeError, TypeError):
    TITULOS_MONITORADOS = [
        t.strip().strip('"').strip("'")
        for t in _titulos_raw.split(",")
        if t.strip().strip('"').strip("'")
    ]

# Fuso horário base
TZ = os.getenv("TZ", "America/Sao_Paulo")

# Diretório para importação de protocolos (PDFs)
LOTES_IMPORT_DIR = BASE_DIR / "lotes_import"
LOTES_PROCESSED_DIR = LOTES_IMPORT_DIR / "processed"
