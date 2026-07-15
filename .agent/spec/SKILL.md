---
name: spec
description: Produz uma especificação técnica detalhada de uma funcionalidade, cobrindo casos de uso, edge cases, segurança, impacto e plano de testes (TDD), fazendo perguntas até sanar todas as dúvidas
argument-hint: "<descrição da funcionalidade>"
---

# Especificação de Funcionalidade

## FUNCIONALIDADE A ESPECIFICAR

$ARGUMENTS

## INSTRUÇÃO

Analise a funcionalidade acima e produza uma especificação técnica detalhada, sem gerar código (ou com o mínimo de
código possível).

### Regras de Ouro do Projeto (Strict)

A especificação gerada deve garantir total conformidade com as regras de desenvolvimento estipuladas no arquivo
`docs/CONTEXT.md` e `AGENTS.md`:

1. **Angular Standalone-First**: Sempre prever componentes standalone. Sem `NgModules`. Não utilize `standalone: true`
   em decorators (comportamento padrão no Angular v20+).
2. **Reatividade por Signals**: Use `input()`, `output()`, `computed()` e `signal()`. Evite os decorators antigos (
   `@Input()`, `@Output()`, `@HostListener`, `@HostBinding`).
3. **Estilo Tailwind & Genesis**: A interface deve ser desenhada com classes Tailwind e seguir a inspiração Genesis
   Style (cantos arredondados, sombras marcantes). Sem estilos ou templates inline no arquivo `.ts`.
4. **Internacionalização (i18n)**: Sincronia obrigatória de chaves de tradução em `pt-BR.json`, `en-US.json` e
   `es-ES.json`.
5. **Directus CMS SDK**: Todo acesso de dados do backend deve ser tipado usando o SDK e a interface auto-gerada
   `Schema` (em `directus.schema.ts`).
6. **Código 100% em Inglês**: Todas as variáveis, funções, rotas e propriedades devem ser escritas em inglês.
7. **Testes Estritos (Vitest & Playwright)**: Especificar cenários para testes unitários com Vitest e testes E2E com
   Playwright.
8. **Curly Braces**: Todos os blocos if/else/for/while devem usar chaves `{}` obrigatoriamente.

Sua análise deve cobrir obrigatoriamente:

**1. Entendimento da funcionalidade**

- Objetivo principal e valor para o usuário
- Atores envolvidos (quem usa, quem é afetado)
- Pré-condições e pós-condições

**2. Casos de uso**

- Fluxo principal (happy path) passo a passo
- Fluxos alternativos (variações válidas)
- Fluxos de exceção (o que pode dar errado)

**3. Edge cases**

- Limites de dados (volumes extremos, strings vazias, campos nulos)
- Condições de corrida e operações concorrentes
- Comportamento offline ou com conectividade instável
- Dados malformados ou inesperados
- Usuários com permissões parciais ou em estados especiais

**4. Segurança**

- Superfícies de ataque relevantes (NoSQL injection, IDOR, CSRF, etc.)
- Validações necessárias no frontend e no backend
- Controle de acesso e autorização

**5. Impacto em funcionalidades existentes**

- Quais partes do sistema são afetadas
- Riscos de regressão
- Migrações ou mudanças de schema necessárias

**6. Plano de Testes Backend (Padrão TDD)**

- **Serviços (Services):** Lista de testes unitários para validar as regras de negócio, dividindo-os explicitamente em:
    - **Happy Paths:** Cenários de sucesso onde o fluxo ocorre como esperado.
    - **Unhappy Paths & Edge Cases:** Cenários de falha (dados inválidos, regras violadas, falhas em dependências
      externas), detalhando as exceções esperadas e os mocks necessários.
- **Controladores (Controllers):** Lista de testes (unitários ou e2e) para validar o roteamento, mapeando os **Happy e
  Unhappy Paths** relacionados a status codes HTTP de retorno, validação de payload (DTOs) e tratamento global de erros.
- **Ciclo Red-Green-Refactor:** Estruturação da ordem de desenvolvimento, garantindo que os cenários mapeados acima (
  felizes e tristes) sejam concebidos para falhar inicialmente (Red) antes do código de produção ser escrito.

**7. Decisões em aberto**

- Pontos que precisam de validação com stakeholders antes da implementação
- Trade-offs identificados

**8. Dúvidas e perguntas**
Continue me entrevistando até cobrir todos os tópicos e sanar todas as dúvidas.

Formato de saída: criar um plano estruturado, em markdown, com o mínimo de código possível, em
`docs/features-spec/${nome-da-branch}/spec${versão}.md`.
Mantenha o arquivo gerado atualizado conforme as possíveis novas instruções do usuário.
Antes de iniciar a implementação (se autorizado pelo usuário), limpe o contexto e use o arquivo gerado como referência,
iniciando obrigatoriamente a codificação pela escrita dos testes definidos na seção 6.

**IMPORTANTE**: Use LSP!