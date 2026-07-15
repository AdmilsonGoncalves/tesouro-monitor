# AGENTS.MD — Guia Arquitetural e Operacional para Agentes de IA

Este documento serve como referência canônica e manual de orientação para qualquer agente de Inteligência Artificial (ou desenvolvedor) que vá interagir com, estender, depurar ou dar manutenção no projeto **Tesouro Monitor**.

---

## 1. Visão Geral do Projeto

O **Tesouro Monitor** é um sistema automatizado e conteinerizado de acompanhamento, gestão fiscal/tributária e sinalização de estratégia **DCA (Dollar-Cost Averaging) Inteligente** para títulos públicos do Tesouro Direto (com foco primordial no título `Tesouro IPCA+ 2040`).

### 🎯 Objetivo Core
Comparar continuamente o **Preço Unitário (PU) Real de Mercado** contra o **PU Teórico Ponderado da Carteira** do investidor. Com base nessa comparação, o sistema identifica momentos matematicamente favoráveis para aportes adicionais (cruzamentos de curva ou oportunidades de reentrada), respeitando prazos de carência e maturidade tributária.

---

## 2. Stack Tecnológica & Infraestrutura

- **Linguagem**: Python 3.12 (imagem base `python:3.12-slim`).
- **Orquestração e Containers**: Docker & Docker Compose (`docker-compose.yml`).
- **Banco de Dados**: PostgreSQL 16 (`psycopg 3` como driver DBAPI assíncrono/síncrono).
- **ORM & Migrações**: SQLAlchemy 2.0 (modo 2.0 estrito) + Alembic (`alembic.ini` e `app/db/migrations/`).
- **Agendamento de Tarefas**: APScheduler 3.x (`BlockingScheduler`) com fuso horário `America/Sao_Paulo`.
- **Leitura de Extratos (PDF)**: `pdfplumber` / `pdfminer.six`.
- **Manipulação de Planilhas e Gráficos**: `openpyxl` (XLSX) e `matplotlib` (PNG).
- **Requisições HTTP & Scraping**: `httpx` (para chamadas CKAN/Telegram) e `urllib` + `BeautifulSoup` (para coleta intradiária best-effort com cabeçalhos anti-WAF).

---

## 3. Estrutura do Repositório (`Tree`)

```text
tesouro-monitor/
├── alembic/                # Arquivos e scripts auxiliares do Alembic
├── alembic.ini             # Configuração de migração e loggers (nível INFO no logger root)
├── app/
│   ├── __init__.py
│   ├── config.py           # Leitura e normalização de variáveis (.env / /etc/opt/tesouro-monitor/.env)
│   ├── main.py             # Ponto de entrada do container (Alembic upgrade + seeding + APScheduler)
│   ├── collector/          # Motores de coleta de cotações
│   │   ├── csv_oficial.py  # Descoberta na API CKAN do Tesouro Transparente e ingestão de CSV D0
│   │   └── intradia.py     # Coleta intradiária best-effort (JSON/HTML com fallback anti-WAF)
│   ├── db/                 # Camada de persistência
│   │   ├── migrations/     # Scripts e env.py do Alembic
│   │   ├── models.py       # Modelos SQLAlchemy (Lote, TituloMonitorado, SerieHistorica, etc.)
│   │   └── session.py      # get_engine(), get_session() e context manager de conexão
│   ├── engine/             # Motores de cálculo financeiro e estratégia
│   │   ├── curva.py        # Cálculo de PU Teórico Ponderado por aporte (base 252 dias úteis)
│   │   ├── fiscal.py       # Simulador tributário (IR regressivo + dedução de IOF < 30 dias)
│   │   └── sinalizacao.py  # Máquina de estados (EstadoCiclo) e emissão de alertas DCA
│   ├── importer/           # Ingestão de arquivos do usuário
│   │   ├── __init__.py     # Exporta process_import_directory
│   │   └── import_lotes.py # Parser de extratos PDF (Corretora/B3) via pdfplumber
│   ├── notify/             # Módulo de comunicação externa
│   │   └── telegram.py     # Envio de mensagens Markdown, fotos (PNG) e documentos (XLSX) ao Telegram
│   └── report/             # Motores de geração de artefatos
│   │       ├── grafico.py      # Geração do comparativo visual em PNG (matplotlib)
│   │       └── planilha.py     # Geração de relatório consolidado e abas em XLSX (openpyxl)
├── docker-compose.yml      # Orquestração dos serviços (db e app)
├── Dockerfile              # Build da imagem Python 3.12-slim e dependências do sistema
├── lotes_import/           # Pasta onde o usuário coloca novos extratos PDF (montada como volume)
│   └── processed/          # Para onde os arquivos são movidos após a importação bem-sucedida
├── requirements.txt        # Dependências Python pinned
└── tests/                  # Suíte completa de testes unitários e de integração E2E
    ├── test_curva.py
    ├── test_fiscal.py
    ├── test_import_lotes.py
    ├── test_integration.py # Teste E2E cobrindo todo o pipeline (PDF -> Coleta -> Motor -> Telegram)
    ├── test_intradia.py
    ├── test_main.py
    ├── test_notify.py
    ├── test_report.py
    └── test_sinalizacao.py
```

---

## 4. Configuração, Ambiente (`.env`) & Docker

### 4.1. Localização e Precedência do Arquivo de Ambiente
O ambiente de produção/servidor lê as configurações prioritariamente de um diretório externo montado no container:
- **Caminho no Host/Container Específico**: `/etc/opt/tesouro-monitor/.env`
- **Comportamento no `app/config.py`**:
  O módulo `config.py` executa `load_dotenv("/etc/opt/tesouro-monitor/.env", override=True)` seguido de `load_dotenv(override=True)`. Isso garante que as variáveis do arquivo `/etc/opt/tesouro-monitor/.env` tenham preferência absoluta no ambiente de execução Python.

### 4.2. Tratamento de Caracteres Especiais na Senha e URL do Banco
Ao trabalhar com senhas complexas que contenham símbolos como `@`, `%` ou `^`, **dois cuidados cruciais foram implementados e devem ser preservados**:

1. **Normalização de URL para SQLAlchemy (`app/config.py`)**:
   Se a variável `DATABASE_URL` contiver um `@` adicional dentro da senha (ex: `...:senha%E@123@db:5432/...`), o SQLAlchemy falhará ao dividir o host se a senha não estiver percent-encoded (`urllib.parse.quote_plus`).
   - A função `_normalize_db_url()` em `app/config.py` detecta automaticamente a presença de `@` extras ou `%` não encodados na senha, decodifica com segurança e faz o re-encoding percentual (`quote_plus`), entregando uma URL válida e limpa para o `make_url` e para o `psycopg`.

2. **Escape de `%` para o ConfigParser do Alembic (`app/main.py` e `alembic/env.py`)**:
   O Alembic utiliza `configparser` para injetar a URL do banco em memória, que interpreta o símbolo `%` como interpolação de variáveis (`%(var)s`). Se uma senha codificada (ex: `...%25E%40...`) for passada sem escape, causará `ValueError: invalid interpolation syntax`.
   - **Regra de Ouro**: Sempre que passar a `DATABASE_URL` para o Alembic via `set_main_option("sqlalchemy.url", ...)`, aplique **sempre** `.replace("%", "%%")`.

### 4.3. Configuração de `env_file:` no `docker-compose.yml`
Para que tanto o container do banco (`db`) quanto da aplicação (`app`) herdem as variáveis limpas sem conflito com o shell do host:
- O serviço `db` usa `env_file:` apontando para `/etc/opt/tesouro-monitor/.env` e `.env`, definindo `POSTGRES_PASSWORD` diretamente a partir do arquivo sem que o Docker Compose sobrescreva com valores vazios da máquina local.
- O serviço `app` não deve conter declarações duplicadas em `environment:` para variáveis que já residem no `env_file:` (como `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` ou `DATABASE_URL`).

---

## 5. Regras e Lógica Core do Sistema

### 5.1. Calendário de Dias Úteis Bancários (`busdaycalendar`)
O mercado de renda fixa e o Tesouro Direto operam em **dias úteis bancários no Brasil** (excluindo sábados, domingos e feriados da B3/ANBIMA).
- O cálculo de dias úteis e o agendamento de coletas utilizam a verificação de feriados no `app/engine/curva.py` (`obter_feriados_b3(ano)`).
- Tarefas como `coleta_intradia_job` e `fechamento_diario_job` verificam automaticamente se a data atual é dia útil antes de executar requisições ao Tesouro ou enviar relatórios ao usuário.

### 5.2. Ingestão e Status de Lotes
- Quando um arquivo PDF é processado com sucesso em `lotes_import/`, cada aporte (lote) identificado recebe o status `aberto` e é persistido na tabela `lotes`.
- Imediatamente após a ingestão bem-sucedida, o PDF é movido de `lotes_import/` para `lotes_import/processed/`, evitando reprocessamentos ou loops infinitos de varredura.

### 5.3. Sinalização DCA e Máquina de Estados
A estratégia monitora o spread (`spread_pct = ((pu_real / pu_teorico) - 1) * 100`) e transita entre modos de ciclo na tabela `estado_ciclo`:
- **Modo `acumulando` (DCA Padrão)**:
  - Se `spread_pct > 0` (PU Real está acima da curva teórica) **e** o lote mais recente tem **mais de 30 dias** (`idade_lote_recente_dias > 30`), dispara `cruzamento_favoravel` e altera o estado para `aguardando_reentrada`.
  - Se `spread_pct > 0` mas o lote recente tem $\le 30$ dias, dispara `cruzamento_aguardando_janela` (mantendo em acúmulo).
- **Modo `aguardando_reentrada`**:
  - Se o PU Real recua para abaixo do teórico (`spread_pct < 0`), emite `oportunidade_reentrada` e retorna o modo para `acumulando`.

### 5.4. Simulador Tributário (`app/engine/fiscal.py`)
O resumo fiscal calculado pela função `calcular_resumo_fiscal_posicao(titulo, data_ref)` retorna um dicionário detalhado lote a lote e um bloco `totais`.
- **Estrutura de `totais`**:
  - `quantidade_total`, `valor_investido_total`, `valor_bruto_total`, `ganho_bruto_total`, `iof_total`, `ir_total`, `valor_liquido_total` e `rentabilidade_liquida_pct`.
- **Regras de Dedutibilidade**:
  - O **IOF** incide sobre o ganho bruto e é regressivo para lotes com menos de 30 dias (de 96% no dia 1 até 0% no dia 30).
  - O **Imposto de Renda (IR)** recai exclusivamente sobre o ganho líquido já deduzido do IOF (`max(0, ganho_bruto - iof)`), seguindo a tabela regressiva de renda fixa (22,5% até 180 dias; 20% até 360 dias; 17,5% até 720 dias; 15% após 720 dias).

---

## 6. Agendamento e Jobs (`APScheduler`)

Em `app/main.py`, o `BlockingScheduler` é inicializado (`init_scheduler()`) registrando 3 rotinas principais:
1. `import_lotes_job` (ID: `import_lotes_job`):
   - Executa na subida imediata do container e diariamente de manhã para varrer a pasta `lotes_import/`.
2. `coleta_intradia_job` (ID: `coleta_intradia_job`):
   - Executa a cada 30 minutos em dias úteis bancários (entre 09:30 e 18:00) para manter o gráfico e o histórico atualizados com cotações best-effort.
3. `fechamento_diario_job` (ID: `fechamento_diario_job`):
   - Executa às 19:30 em dias úteis bancários. Baixa o CSV oficial D0 da API do Tesouro Transparente, atualiza a série histórica, calcula a curva/sinalização do dia, gera os arquivos PNG (`grafico_curva.png`) e XLSX (`relatorio_diario.xlsx`) e dispara tudo ao Telegram do usuário.

---

## 7. Guia de Operação e Manutenção para Agentes de IA

### 🧠 Uso Obrigatório de Skills (`.agents/skills`)
Antes de iniciar qualquer tarefa especializada, diagnóstico ou desenvolvimento de novas funcionalidades neste repositório, **verifique sempre o diretório `.agents/skills/`**.
- Se houver skills customizadas ou padrões operacionais definidos no diretório (ex: `.agents/skills/<nome-da-skill>/SKILL.md`), **leia obrigatoriamente** o arquivo `SKILL.md` respectivo utilizando a ferramenta de visualização antes de prosseguir com a codificação ou execução de comandos.
- Respeite as diretrizes, exemplos de código, convenções de teste e scripts auxiliares fornecidos pela skill do projeto para manter a homogeneidade e a conformidade do sistema.

### 🛠️ Validação de Mudanças e Execução de Testes
Sempre que fizer alterações no código-fonte ou corrigir bugs, **você deve executar e validar a suíte completa de testes**:
- **Comando no host via Docker E2E** (recomendado):
  ```bash
  docker compose run --rm app python -m unittest discover tests -v
  ```
- A suíte contempla 23 testes unitários e de integração (`test_integration.py` testa o fluxo contínuo de importação, cálculo, coletas, geração de relatórios e mock de envio no Telegram).

### 🐛 Depuração de Conexões e Logs
- Se precisar verificar os logs do container em tempo real:
  ```bash
  docker compose logs app --tail 50
  ```
- **Atenção à Configuração de Logging do Alembic**:
  Em `alembic/env.py`, a chamada `fileConfig(config.config_file_name, disable_existing_loggers=False)` é obrigatória. Se `disable_existing_loggers=True` for usado, ou se o `[logger_root]` em `alembic.ini` estiver em `WARN`, os logs informativos (`INFO`) da aplicação (`app.main`, `app.importer`, `app.notify`) desaparecerão logo após a execução das migrações. Mantenha `[logger_root]` com `level = INFO` no `alembic.ini`.

### 🔄 Modificando o Schema do Banco
Se adicionar novas tabelas, colunas ou relacionamentos no `app/db/models.py`:
1. Gere uma nova migração via Alembic dentro do container:
   ```bash
   docker compose run --rm app alembic revision --autogenerate -m "descrição_da_mudança"
   ```
2. Revise o script gerado em `app/db/migrations/versions/`.
3. Aplique ou reinicie o container (`docker compose up -d --build app`), pois a função `run_migrations()` no `app/main.py` roda automaticamente `command.upgrade(alembic_cfg, "head")` na inicialização.

### 📦 Interação com Telegram
- Para enviar mensagens, fotos ou documentos programaticamente no código, utilize as funções expostas por `app.notify.telegram`:
  - `enviar_mensagem_telegram(texto, token=None, chat_id=None)`
  - `enviar_foto_telegram(png_bytes, filename, token=None, chat_id=None)`
  - `enviar_documento_telegram(xlsx_bytes, filename, token=None, chat_id=None)`
  - `enviar_relatorio_completo_telegram(titulo, png_bytes, xlsx_bytes, data_ref=None)`
