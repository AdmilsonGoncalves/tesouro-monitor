# 📈 Tesouro Monitor — Sistema Automatizado de Gestão DCA e Monitoramento da Curva de Juros

O **Tesouro Monitor** é uma plataforma analítica autônoma projetada para o acompanhamento contínuo, gestão de compras
parceladas inteligentes (**DCA — Dollar-Cost Averaging**) e análise da curva teórica de títulos públicos do Tesouro
Direto.

---

## 🎯 1. Objetivo Geral do Sistema

O objetivo primordial do **Tesouro Monitor** é eliminar a subjetividade na decisão de compra e venda ou manutenção de
títulos de renda fixa, transformando o investimento parcelado no Tesouro Direto em um processo algorítmico disciplinado
e otimizado tributariamente.

### Principais Pilares do Objetivo:

1. **Gestão Inteligente de DCA (Dollar-Cost Averaging)**:
    - Acompanha o histórico completo de aportes (lotes) do investidor ao longo dos anos.
    - Pondera a taxa e o preço médio contratado de toda a carteira, calculando a rentabilidade composta esperada até o
      vencimento em dias úteis bancários.
2. **PU Teórico vs. PU Real de Mercado**:
    - **PU Teórico**: O Preço Unitário que o título deveria valer hoje com base exatamente na taxa de juros original
      contratada em cada aporte.
    - **PU Real (Mercado)**: O Preço Unitário de negociação diária no mercado secundário (afetado diretamente pela
      marcação a mercado e oscilações macroeconômicas da curva de juros).
3. **Sinalização de Distorções na Curva**:
    - Detecta momentos em que o **PU Real supera o PU Teórico** (indicação de fechamento da curva de juros e possível
      ganho de capital antecipado).
    - Identifica **Oportunidades de Reentrada** quando o preço de mercado cai abaixo da curva teórica de carrego,
      permitindo ao investidor travar taxas superiores.
4. **Simulação Tributária Realista (IOF e IR)**:
    - Aplica a tabela regressiva de **Imposto de Renda** (22,5% para aportes até 180 dias, reduzindo até 15% após 720
      dias) individualmente sobre cada lote.
    - Aplica a regressão diária de **IOF** para lotes com menos de 30 dias corridos, calculando com precisão o **Valor
      Líquido Estimado** da carteira em caso de resgate antecipado.

---

## ⚙️ 2. Arquitetura e Implementação

O sistema foi implementado seguindo os princípios de robustez, baixo acoplamento, alta coesão e facilidade de
implantação em containers.

### Stack Tecnológica:

- **Linguagem & Ambiente**: Python 3.12 estruturado em módulos e orquestrado via **Docker & Docker Compose**.
- **Banco de Dados & ORM**: PostgreSQL 16 com driver assíncrono/otimizado `psycopg 3`, utilizando **SQLAlchemy 2.0** (
  estilo imperativo/declarativo 2.x) e controle automático de versionamento de schema com **Alembic**.
- **Orquestração de Rotinas**: **APScheduler (BlockingScheduler)** rodando em fuso horário configurável (
  `America/Sao_Paulo`), com resiliência ao encerramento via `signal (SIGTERM)`.
- **Motores de Coleta (Scrapers & APIs)**:
    - **Coleta Intradiária (`httpx` + `BeautifulSoup`)**: Realiza scraping best-effort e consultas JSON em tempo real no
      portal do Tesouro Transparente durante o horário de pregão.
    - **Coleta D0 Oficial D0**: Consulta a API CKAN do Tesouro Nacional e processa o CSV oficial consolidado com os
      fechamentos diários.
- **Leitura e Extração de Protocolos (`pdfplumber`)**: Motor de parsing para extração estruturada e segura de notas e
  protocolos de compra emitidos em formato PDF.
- **Cálculo Financeiro (`numpy_financial` & `busdaycalendar`)**: Utiliza o calendário oficial de dias úteis bancários
  brasileiros para o cálculo exato de juros compostos base 252.
- **Relatórios & Gráficos**: Geração de planilhas analíticas formadas em Excel via `openpyxl` e gráficos comparativos
  temporais de alta resolução em PNG via `matplotlib`.
- **Notificação em Tempo Real**: Envio de alertas de distorção, resumos de carteira, gráficos de curva e planilhas de
  fechamento diretamente ao **Telegram Bot API**.

---

## 📖 3. Manual do Usuário: Configuração e Operacionalização

### 3.1 Configuração de Variáveis de Ambiente (`.env`)

O sistema preza pela segurança máxima das credenciais. As configurações devem ser declaradas no arquivo do servidor em
`/etc/opt/tesouro-monitor/.env` (ou no `.env` local para desenvolvimento).

Exemplo de configuração no `/etc/opt/tesouro-monitor/.env`:

```ini
# Conexão com o Banco de Dados PostgreSQL
DATABASE_URL = "postgresql+psycopg://tesouro:sua_senha_segura@db:5432/tesouro_monitor"

# Credenciais de Notificação — Telegram Bot
TELEGRAM_BOT_TOKEN = "123456789:AAExemploDeTokenDoSeuBot"
TELEGRAM_CHAT_ID = "897926720"

# Fuso Horário e Títulos Monitorados (separados por vírgula ou JSON)
TZ = "America/Sao_Paulo"
TITULOS_MONITORADOS = "Tesouro IPCA+ 2040"
```

> **Nota de Segurança**: O módulo de configuração (`app/config.py`) normaliza senhas automaticamente com `quote_plus`,
> permitindo o uso seguro de caracteres especiais (como `@`, `%`, `#`, `$`) na senha do banco sem quebrar a URL de
> conexão.

---

### 3.2 Inicialização e Gerenciamento via Docker

Para iniciar ou atualizar o sistema em produção, utilize o comando do Docker Compose na raiz do projeto (
`/home/admilson/IdeaProjects/tesouro-monitor`):

```bash
# Subir o banco de dados e a aplicação em segundo plano (com build)
docker compose up -d --build app

# Verificar os logs da orquestração e coletas em tempo real
docker compose logs -f app
```

Ao iniciar, o container aplica automaticamente todas as migrações pendentes (`run_migrations()`), inicializa as sementes
de dados (`check_and_seed_titles()`) e ativa o agendador de tarefas.

---

### 3.3 Como e Onde Colocar os Protocolos de Compra (`.pdf`)

O **Tesouro Monitor** possui um motor automático de importação de lotes a partir de arquivos de extrato ou protocolos de
compra em **PDF** gerados pela B3/Tesouro Direto ou corretoras.

#### Onde colocar os arquivos:

- Salve os arquivos `.pdf` diretamente dentro da pasta `lotes_import/` na raiz do projeto:
  ```text
  tesouro-monitor/
  ├── lotes_import/
  │   ├── protocolo_compra_2026_07_10.pdf
  │   └── nota_tesouro_ipca_2040.pdf
  ```

*(Se estiver rodando em Docker, a pasta `./lotes_import` do host é espelhada no container via volume
em `/app/lotes_import`).*

#### Como funciona o fluxo operacional:

1. **Varredura Automática**: Ao iniciar o container e periodicamente **a cada 1 hora**, o job `import_lotes_job` varre a
   pasta `lotes_import/` em busca de qualquer arquivo `.pdf`.
2. **Extração de Dados (`pdfplumber`)**: O sistema lê o PDF e identifica automaticamente:
    - Título investido (ex: `Tesouro IPCA+ 2040`)
    - Protocolo único de origem (`protocolo_origem`)
    - Data da compra (`data_compra`)
    - Quantidade de títulos (`quantidade`)
    - Preço Unitário pago (`pu_compra`)
    - Taxa contratada (`taxa_contratada`) e valor total investido (`valor_investido`)
3. **Deduplicação de Lotes**: O sistema verifica se o lote já existe no banco de dados com base na chave única
   primária (`protocolo_origem`). Lotes repetidos são ignorados sem duplicar saldo.
4. **Arquivamento Limpo**: Após processar e salvar o lote com sucesso, o arquivo PDF é automaticamente movido para a
   pasta `lotes_import/processed/`, mantendo a pasta raiz organizada para novas importações.

---

### 3.4 Rotina Diária e Horários de Operação (`APScheduler`)

O agendador opera em três ciclos contínuos de segunda a sexta-feira:

| Job / Rotina                | Horário                                      | Descrição do Comportamento                                                                                                                                                                                       |
|:----------------------------|:---------------------------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **`import_lotes_job`**      | A cada **60 min** + Inicialização            | Varre `lotes_import/*.pdf`, cadastra novos aportes e atualiza o saldo da carteira em tempo real.                                                                                                                 |
| **`coleta_intradia_job`**   | **09:30 às 17:30** (a cada 1h em dias úteis) | Coleta cotações de mercado best-effort. Caso detecte distorção (`cruzamento_favoravel` ou `oportunidade_reentrada`), envia alerta **instantâneo** ao Telegram.                                                   |
| **`fechamento_diario_job`** | **18:30** (dias úteis bancários)             | Baixa o CSV Oficial D0 da API CKAN do governo, consolida a curva histórica, gera o gráfico em PNG (`grafico_curva.png`) e o relatório completo em Excel (`relatorio_diario.xlsx`), despachando tudo no Telegram. |

---

### 🛠️ Suíte de Testes e Manutenção

O projeto conta com 23 testes unitários e de integração de ponta a ponta (E2E). Para executar e validar o sistema a qualquer momento:

```bash
docker compose run --rm app python -m unittest discover tests -v
```

---

## 💡 4. Guia Prático de Tomada de Decisão: Como Usufruir da Inteligência do Sistema

O **Tesouro Monitor** não é apenas um coletor de dados; é um motor algorítmico de apoio ao investidor em títulos públicos longos (como **Tesouro IPCA+**). Abaixo explicamos como interpretar os relatórios diários recebidos no Telegram e utilizá-los para executar estratégias vitoriosas de **Dollar-Cost Averaging (DCA)**.

### 4.1 Entendendo o Agendamento de Compras no Tesouro Direto (`D+1`)

Quando você acessa o portal da sua corretora ou do Tesouro Direto fora do horário de pregão (à noite ou nos fins de semana) e agenda um aporte para o próximo dia útil (`D+1`):

- **O Preço de Referência Noturno**: O valor exibido na tela no momento do agendamento (ex.: `R$ 455,29` para `0,30` títulos) é apenas uma **estimativa** calculada com base no último fechamento disponível.
- **Liquidação na Abertura (`09h30`)**: O agendamento só é liquidado quando o mercado abre às 09h30 da manhã seguinte. A ordem será executada sob a **nova taxa de abertura** daquele dia:
  - **Se agendado por Quantidade Fixa (`0,30 títulos`)**: Você adquire os `0,30` títulos exatos, e o débito financeiro em conta se ajustará ao PU de abertura do dia.
  - **Se agendado por Valor Financeiro Fixo (`R$ 455,29`)**: O sistema debita o valor em reais cravado e ajusta a fração do título comprada na 4ª casa decimal (ex.: `0,3012` ou `0,2988` títulos).
- **PU Compra vs. PU Venda**: O Tesouro Direto opera com dois preços: o **PU de Compra** (pago ao investir) e o **PU de Venda/Resgate** (pago em caso de resgate antecipado). O sistema monitora ambos e calcula sua rentabilidade líquida com base no preço real de saída (Venda).

---

### 4.2 Decodificando o Relatório Diário e o Mágico `Spread (Distância)`

Todas as noites em dias úteis (~18h30), você recebe no Telegram um consolidado da sua carteira. Os três indicadores mais cruciais para a sua decisão são:

1. **PU Teórico Ponderado**:
   Representa o quanto os seus títulos deveriam valer hoje caso a taxa original contratada de cada aporte estivesse correndo suavemente na base 252 dias úteis. É a sua **curva de carrego perfeita**.
2. **PU Real (Mercado)**:
   É o preço de negociação no mercado secundário naquele dia, refletindo o humor do mercado e o patamar atual de juros reais da economia.
3. **Spread (Distância)** (`Exemplo: -3,62%` ou `+4,50%`):
   É a variação percentual entre o preço real de mercado e a sua curva teórica ponderada:
   $$\text{Spread} = \left(\frac{\text{PU Real}}{\text{PU Teórico}} - 1\right) \times 100$$

---

### 4.3 Estratégia de Aportes Fracionados (`DCA`) com base no `Status do Ciclo`

O sistema classifica automaticamente sua carteira e aponta qual é a melhor atitude a tomar em cada momento de mercado:

| Indicador no Telegram | Significado Prático | Recomendação Operacional (Tomada de Decisão) |
| :--- | :--- | :--- |
| **`Modo: ACUMULANDO`** *(Spread Negativo, ex: `-3,62%`)* | As taxas reais de juros subiram no mercado (ex.: `IPCA + ~7,60%`), fazendo o preço do título cair abaixo da sua curva teórica contratada. | **✅ Momento de Ouro para DCA**: Continue fazendo compras fracionadas e periódicas (`0,2` a `0,3` títulos por vez). Comprar com spread negativo **puxa o seu preço médio para baixo** e **eleva a taxa média contratada da carteira**, potencializando os juros compostos. |
| **`Spread Próximo de Zero`** *(de `-0,50%` a `+1,50%`)* | O mercado está negociando o título no mesmo patamar de juros da sua taxa média de carrego acumulada. | **⏸️ Manter e Aguardar**: Você pode desacelerar novas compras e deixar o tempo e a inflação capitalizarem o saldo existente na taxa contratada. |
| **`🚨 CRUZAMENTO FAVORÁVEL!`** *(Spread Positivo, ex: `+4,50%` ou superior)* | As taxas de juros desabaram no mercado, fazendo o preço unitário dar um salto explosivo acima da sua curva teórica de longo prazo (ganho extraordinário de marcação a mercado). | **💡 Avaliar Realização de Lucro**: O sistema enviará um alerta especial indicando que o ganho projetado para anos à frente foi antecipado pelo mercado. É a oportunidade ideal para resgatar com lucro patrimonial ou rebalancear a carteira. |

> [!TIP]
> **Por que comprar aos poucos (Fracionado)?**
> Como é impossível prever o topo ou o fundo exato dos juros na economia, agendar compras fracionadas recorrentes sempre que o sistema apontar **`ACUMULANDO` (Spread Negativo)** garante que você capture taxas prêmio excepcionais sem esgotar sua liquidez de uma só vez.

---

## 🚀 5. Guia de Implantação e Operação em Servidor Remoto (VPS)

Para manter o monitoramento 24/7 de forma resiliente, a implantação em um servidor VPS Linux (como AWS, DigitalOcean, Hetzner, Oracle Cloud, etc.) é altamente recomendada.

### 4.1 Implantação e Subida do Sistema no VPS

Acesse seu servidor remotamente via terminal utilizando SSH (ex: `ssh usuario@ip_do_vps` ou o atalho configurado em seu `~/.ssh/config`, como `ssh meu-vps`).

1. **Transferência do Código-Fonte para o VPS**:
   Devido ao repositório estar **privado**, você tem duas opções principais para colocar o código-fonte no servidor:
   
   - **Opção A — Via Arquivo ZIP (`scp`) (Recomendado para repositório privado sem chave no GitHub)**:
     No seu computador local (`Workstation`), gere um arquivo `.zip` contendo o projeto (ou compacte a pasta do código) e envie-o para o VPS via `scp`:
     ```bash
     # Envio do arquivo zip para a pasta home do servidor VPS
     scp tesouro-monitor.zip meu-vps:~ /
     ```
     Em seguida, acesse o servidor VPS via SSH (`ssh meu-vps`), descompacte o arquivo e entre no diretório do projeto:
     ```bash
     ssh meu-vps
     unzip -q ~/tesouro-monitor.zip -d ~/tesouro-monitor
     cd ~/tesouro-monitor
     ```
     *(Nota: Se o arquivo zip já possuir a pasta raiz `tesouro-monitor/` embutida em sua estrutura, extraia diretamente com `unzip -q ~/tesouro-monitor.zip -d ~/`).*

   - **Opção B — Via Git Clone (se possuir chave SSH ou Personal Access Token configurado)**:
     ```bash
     git clone https://github.com/AdmilsonGoncalves/tesouro-monitor.git ~/tesouro-monitor
     cd ~/tesouro-monitor
     ```

2. **Crie e configure o arquivo de ambiente seguro em `/etc/opt/tesouro-monitor/.env`**:
   ```bash
   sudo mkdir -p /etc/opt/tesouro-monitor
   sudo nano /etc/opt/tesouro-monitor/.env
   # (Cole suas variáveis DATABASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID e TITULOS_MONITORADOS)
   sudo chmod 600 /etc/opt/tesouro-monitor/.env
   ```
3. **Inicie o sistema em background via Docker Compose**:
   ```bash
   docker compose up -d --build app
   ```

---

### 4.2 Automação de Envio de Protocolos (`.pdf`) via Shell Alias (`scp`)

A criação de um **alias (atalho) de shell** no seu computador para transferir os PDFs de compras/extratos para o serviço no VPS torna o fluxo diário curto, limpo e direcionado.

#### 1. Configurando o Alias no seu computador local (`Workstation`)
Abra o arquivo de configuração do seu shell local (`~/.bashrc` se usar Bash ou `~/.zshrc` se usar Zsh):
```bash
nano ~/.bashrc  # (ou nano ~/.zshrc)
```

Adicione a seguinte linha ao final do arquivo (ajustando `meu-vps` para o atalho do seu SSH ou `usuario@ip_do_vps`):
```bash
# Alias para copiar instantaneamente todos os protocolos PDF locais para o Tesouro Monitor no VPS
alias envia-lotes='scp /caminho/do/seu/diretorio_local_com_pdfs/*.pdf meu-vps:~/tesouro-monitor/lotes_import/'
```

Recarregue as configurações do shell:
```bash
source ~/.bashrc  # (ou source ~/.zshrc)
```

#### 2. Como usar no seu dia a dia:
1. Sempre que você fizer uma compra no Tesouro Direto ou baixar protocolos em PDF da sua corretora, salve-os na sua pasta local configurada no alias.
2. Abra seu terminal e digite apenas:
   ```bash
   envia-lotes
   ```
3. **Pronto!** O `scp` usará automaticamente as configurações da sua conexão para direcionar os arquivos `.pdf` de forma segura exatamente para `~/tesouro-monitor/lotes_import/` no servidor.
4. Na próxima hora (ou assim que o agendador `import_lotes_job` rodar), o container processará automaticamente o arquivo, salvará os dados no PostgreSQL e moverá o PDF para a subpasta `processed/` no servidor.

---
*(Para mais detalhes arquiteturais ou instruções avançadas para Agentes de IA, consulte o arquivo [AGENTS.MD](file:///home/admilson/IdeaProjects/tesouro-monitor/AGENTS.MD)).*
