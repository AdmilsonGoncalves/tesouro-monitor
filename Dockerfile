FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=America/Sao_Paulo

WORKDIR /app

# Instalar dependências de sistema necessárias (ex: suporte para matplotlib/fontes/fuso horário)
RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Comando principal para inicializar migrações/seeding e rodar o app
CMD ["python", "-m", "app.main"]
