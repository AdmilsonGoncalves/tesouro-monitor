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

## 🚀 4. Guia de Implantação e Operação em Servidor Remoto (VPS)

Para manter o monitoramento 24/7 de forma resiliente, a implantação em um servidor VPS Linux (como AWS, DigitalOcean, Hetzner, Oracle Cloud, etc.) é altamente recomendada.

### 4.1 Geração de Chaves SSH, Cópia para o VPS e Boas Práticas

#### 1. Como criar a chave SSH no seu terminal local (Workstation)
No seu computador local, gere um par de chaves criptográficas modernas (`Ed25519`):
```bash
ssh-keygen -t ed25519 -C "tesouro-monitor-vps" -f ~/.ssh/id_ed25519_vps
```
Isso criará dois arquivos na sua máquina local:
- `~/.ssh/id_ed25519_vps` (Chave Privada — **nunca compartilhe**)
- `~/.ssh/id_ed25519_vps.pub` (Chave Pública — que será enviada ao VPS)

#### 2. Como copiar a chave pública para o VPS
Substitua `usuario` e `ip_do_vps` pelos dados do seu servidor:
```bash
ssh-copy-id -i ~/.ssh/id_ed25519_vps.pub usuario@ip_do_vps
```
*(Alternativamente, se não tiver o comando `ssh-copy-id`, copie o conteúdo do `.pub` e cole no arquivo `~/.ssh/authorized_keys` do VPS, garantindo as permissões corretas no servidor com `chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys`).*

#### 💡 Boas Práticas de Armazenamento: `~/.ssh` vs `/etc/opt/<servico>`
Existe uma distinção arquitetural muito importante sobre onde armazenar chaves e credenciais:
- **`~/.ssh/` (Recomendado para o Usuário / Operador Humano via CLI)**:
  Quando **você (usuário)** executa comandos interativos no terminal (como `ssh`, `scp` ou `sftp`), a chave privada deve residir estritamente no diretório **`~/.ssh/`** da sua máquina local, protegida com permissão `chmod 600`. O cliente OpenSSH nativo busca automaticamente identidades nesse diretório, mantendo o isolamento por perfil de usuário.
- **`/etc/opt/<servico>/` (Recomendado para Daemons e Serviços de Sistema)**:
  Se uma **aplicação, daemon ou script automatizado de background** precisa de chaves ou variáveis de ambiente para rodar de forma isolada (sem depender da home de um usuário comum), armazenar essas credenciais em **`/etc/opt/<servico>/`** (ou `/var/opt/<servico>`) com permissões estritas `chmod 600 / 640` (e posse `root:root` ou do usuário de sistema dedicado) é a **melhor prática arquitetural** (conforme o padrão *Filesystem Hierarchy Standard - FHS*).
  > **Conclusão para o Tesouro Monitor**: Use o diretório `~/.ssh/` no seu computador pessoal para armazenar a chave SSH que acessa o VPS. No servidor VPS, continue utilizando o `/etc/opt/tesouro-monitor/.env` para armazenar os segredos da aplicação e banco de dados!

#### 🛡️ Regra de Ouro: Permissões Seguras no Diretório `.ssh` (`chmod`)
O OpenSSH recusa conexões e bloqueia chaves que tenham permissões abertas ou inseguras (`UNPROTECTED PRIVATE KEY FILE` ou `StrictModes`). Siga a tabela padrão de permissões tanto na sua máquina local quanto no VPS:

| Arquivo / Diretório | Permissão (`chmod`) | Quem acessa? | Por que usar essa permissão? |
| :--- | :---: | :--- | :--- |
| **`~/.ssh/`** *(Diretório)* | **`700`** | Somente você (`drwx------`) | Garante que ninguém além do seu usuário consiga entrar ou listar sua pasta de identidades. |
| **`*.pub`** *(Chaves Públicas)* | **`644`** | Você lê/escreve; outros leem (`-rw-r--r--`) | Não contêm segredos; leitura aberta não representa risco de segurança. |
| **`id_ed25519`** *(Chaves Privadas)* | **`600`** | **Somente você** (`-rw-------`) | **OBRIGATÓRIO:** O SSH aborta imediatamente se qualquer outro usuário puder ler sua chave privada. |
| **`authorized_keys`** *(No VPS)* | **`600`** | Somente o usuário do VPS | **OBRIGATÓRIO NO VPS:** O serviço `sshd` rejeita o login se outra pessoa puder alterar as chaves autorizadas. |
| **`config` e `known_hosts`** | **`600`** | Somente você (`-rw-------`) | Evita o mapeamento da sua infraestrutura e IPs por terceiros na máquina (`known_hosts`). |

Para aplicar a regra de ouro em todo o seu diretório local ou remoto de uma só vez, execute:
```bash
chmod 700 ~/.ssh && chmod 644 ~/.ssh/*.pub 2>/dev/null && find ~/.ssh/ -type f ! -name "*.pub" -exec chmod 600 {} +
```

### 4.2 Dica de Ouro: Configurando o Atalho SSH (`~/.ssh/config`)

Um mesmo servidor VPS na nuvem pode abrigar vários serviços, containers e aplicações. Para não precisar digitar o IP do servidor, o nome de usuário e o caminho da chave toda vez que for conectar ou transferir arquivos para ele, crie ou edite o arquivo de configuração local do SSH no seu computador (`Workstation`):

```bash
nano ~/.ssh/config
```

Adicione um bloco de configuração com um nome agnóstico para o seu servidor (substituindo pelo IP real e o caminho da sua chave privada, seja ela criada por você ou baixada da nuvem):

```ini
Host meu-vps
    HostName 123.456.78.90
    User opc
    IdentityFile ~/.ssh/id_ed25519_vps
```
*(Nota: Na Oracle Cloud com Oracle Linux/AlmaLinux, o usuário padrão é `opc`; em instâncias Ubuntu, substitua `User opc` por `User ubuntu`).*

Salve e feche. A partir de agora, o seu terminal reconhece o atalho `meu-vps` para acessar esse servidor, servindo tanto para o **Tesouro Monitor** quanto para qualquer outra aplicação que você rode lá!

---

### 4.3 Implantação e Subida do Sistema no VPS

Com o atalho agnóstico configurado em `~/.ssh/config`, acesse seu servidor remotamente pelo terminal digitando apenas:
```bash
ssh meu-vps
```

1. **Clone o repositório no VPS**:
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

### 4.4 Automação de Envio de Protocolos (`.pdf`) via Shell Alias (`scp`)

Aproveitando o atalho `meu-vps` do seu `~/.ssh/config`, a criação do **alias (atalho) de shell** no seu computador para transferir os PDFs de compras/extratos para o serviço no VPS fica extremamente curta, limpa e direcionada.

#### 1. Configurando o Alias no seu computador local (`Workstation`)
Abra o arquivo de configuração do seu shell local (`~/.bashrc` se usar Bash ou `~/.zshrc` se usar Zsh):
```bash
nano ~/.bashrc  # (ou nano ~/.zshrc)
```

Adicione a seguinte linha ao final do arquivo:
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
3. **Pronto!** O `scp` usará automaticamente as configurações agnósticas de `meu-vps` (IP, usuário e chave SSH) para direcionar os arquivos `.pdf` de forma segura exatamente para `~/tesouro-monitor/lotes_import/` no servidor.
4. Na próxima hora (ou assim que o agendador `import_lotes_job` rodar), o container processará automaticamente o arquivo, salvará os dados no PostgreSQL e moverá o PDF para a subpasta `processed/` no servidor.

---
*(Para mais detalhes arquiteturais ou instruções avançadas para Agentes de IA, consulte o arquivo [AGENTS.MD](file:///home/admilson/IdeaProjects/tesouro-monitor/AGENTS.MD)).*
