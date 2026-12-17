# GV Support Automation — Especificação do Projeto (Documento Vivo)

> **Status:** MVP v0.1.0 Implementado e Validado (Python + PySide6 + SQLite, fiel ao Stitch `GV Ops Dark` + variante Light)  
> **Última atualização:** 2026-12-13  
> **Ambiente-alvo:** Linux (Arch Linux / Wayland)  
> **Stack escolhida:** Python (`uv`) + **PySide6 (Qt 6)** + **SQLite**  
> **Design Workflow:** Criar Design System + Telas no **Google Stitch** (`.stitch/DESIGN.md` e `.stitch/designs/`) → aprovar visual → traduzir fielmente para **PySide6 QSS + Views**.  
> **Objetivo:** Aplicação desktop rápida e moderna para agilizar o atendimento N1 (Games Valley), centralizar cenários recorrentes/respostas padronizadas + guias de troubleshooting e tornar o preenchimento do **Excel Online** (`Backlog Cases`) instantâneo, padronizado e à prova de erros de revisão.

---

## 1. Contexto Operacional & Decisões Confirmadas

### Ambiente e Fluxo Real
- **SO de uso:** Linux (sessão Wayland).
- **Planilha de trabalho:** **Excel Online** (no navegador), compartilhada com no máximo ~4 pessoas editando na ordem (sem faixas fixas por analista).
- **Colunas preenchidas no dia a dia:**
  - **Bloco Principal (`A` até `P` — Mandatory):** preenchido sempre que aplicável logicamente (algumas colunas como `Escalated to` ou `Estimated resolution time` ficam em branco quando não se aplicam).
  - **Bloco Follow-up (`AS` até `AZ` — Open-Case Follow-up):** preenchido quando o caso está `In Progress` ou `Pending` (escalado ou aguardando resposta do provedor, operador ou time interno).
  - **Bloco Opcional (`Q` até `Z`):** mantido em seção recolhível opcional no app (não polui o fluxo diário, mas disponível se necessário).
  - **Zona Protegida (`AA` até `AR`):** colunas de fórmulas automáticas (cinzas) e do revisor (azuis) — **NUNCA** sobrescritas pelo app.
- **Dor principal a resolver:** eliminar digitação repetitiva no Excel Online e a necessidade de recorrer manualmente a histórico ou IA para formatar respostas formais recorrentes. Permitir tanto o fluxo **"já sei o cenário → preenche o mínimo → copia e cola"** quanto o fluxo **"consultar/descobrir o cenário pelo sintoma"**.

### Arquivos de Referência Analisados
- `Backlog Cases - 0.csv` — Planilha de exemplo (354 casos preenchidos, 54 colunas).
- `support_operations_report_response_templates.md` — 10 grupos de cenários e respostas formais padronizadas.
- `Support Team Onboarding Guide (v0.1).pdf` — Core Loop, comunicação, templates de First Reply, Escalation e Shift Handover.
- `Game Launch Troubleshooting.pdf` — Runbook de falhas de abertura (`launchGame` / `getAccount`).
- `Game Round Troubleshooting.pdf` — Runbook de rodadas abertas, saldos divergentes e rollbacks (`wager` / `result` / `rollback`).
- `Game Round Check Request.pdf` — Processo de checagem, regras de privacidade (nunca compartilhar dados do provedor) e **Fraud Checks** (limite de **5.000 USD/EUR em 30 dias** na Evolution).
- `Company Glossary.pdf` — Glossário de termos de iGaming e plataforma GV.

---

## 2. Stack Técnica & Arquitetura

### Por que Python + PySide6 (Qt 6) + SQLite?
| Componente | Escolha | Justificativa |
|---|---|---|
| **Runtime / Packaging** | Python + `uv` | Ambiente isolado rápido, sem poluir o Python do sistema. |
| **Interface Desktop** | **PySide6 (Qt 6)** | Nativo no Linux Wayland (zero dependência de servidor local ou navegador), inicia em <1s, excelente para atalhos de teclado e visual moderno via QSS dark theme. |
| **Clipboard Excel Online** | `QClipboard` + `QMimeData` (HTML + TSV) | Funciona nativamente no Wayland sem precisar de `wl-copy`/`xclip`. Envia `text/html` (`<table>` com `<br>` para manter quebras de linha dentro da célula `Conclusion` intactas no Excel Online!) + fallback `text/plain` (TSV RFC 4180). |
| **Banco Local** | **SQLite** (arquivo local + export/import JSON) | Armazena cenários/templates customizáveis, histórico de casos do turno, lista normalizada de operadores/provedores e configurações do usuário. |
| **Camada de IA (Futuro)** | `services/ai/` (interface abstrata) | Arquitetura já preparada para plugar IA via **CLI** (`subprocess` assíncrono em `QThread`: `gemini`, `claude`, `ollama`, etc.) ou **API HTTP** (Gemini API / OpenAI-compatible / Ollama), sem acoplar à UI. |

### Estrutura de Pastas Proposta
```text
gv-automation/
├── PROJECT_SPEC.md
├── pyproject.toml
├── app/
│   ├── main.py                  # Entrypoint PySide6 + carregamento de tema
│   ├── config.py                # Paths de dados locais, perfil do analista
│   ├── db/
│   │   ├── database.py          # Conexão SQLite e migrations simples
│   │   ├── models.py            # Dataclasses: CaseRecord, Scenario, Operator, Settings
│   │   └── seed.py              # Carga inicial dos cenários (.md + PDFs + padrões do CSV)
│   ├── services/
│   │   ├── clipboard_excel.py   # Gerador HTML Table + TSV (A–P, A–Z, AS–AZ, Batch)
│   │   ├── template_engine.py   # Substituição de placeholders ([Player ID], [Round ID], etc.)
│   │   ├── guardrails.py        # Regras de QA baseadas no Revisor e nos PDFs
│   │   ├── handover.py          # Gerador de Shift Handover e Escalation Template
│   │   └── ai/
│   │       ├── base.py          # Interface abstrata AIProvider (futuro)
│   │       ├── cli_provider.py  # Stub pronto para execução via CLI (ex: gemini/claude/ollama)
│   │       └── api_provider.py  # Stub pronto para API HTTP
│   └── ui/
│       ├── theme.qss            # Tema dark moderno (paleta limpa, alto contraste, compacto)
│       ├── main_window.py       # Janela principal com navegação lateral + atalhos
│       ├── views/
│       │   ├── quick_case_view.py    # Tela principal: Cenário -> Formulário -> Copiar Teams/Excel
│       │   ├── triage_guide_view.py  # Assistente de diagnóstico + Step 0 + BR<->UTC + Glossário
│       │   ├── shift_queue_view.py   # Fila do turno, casos pendentes, cópia em lote e Handover
│       │   ├── scenarios_view.py     # Gerenciador CRUD de cenários/templates + Import/Export JSON
│       │   └── settings_view.py      # Perfil (Team member, Shift, listas de Operadores/Provedores, IA futura)
│       └── widgets/
│           ├── scenario_picker.py    # Busca rápida de cenários (filtro instantâneo + favoritos)
│           ├── guardrail_banner.py   # Alertas visuais de QA em tempo real
│           └── variable_bar.py       # Inputs dinâmicos para variáveis do template selecionado
```

---

## 3. Mapeamento Exato da Planilha (`Backlog Cases`)

### Bloco 1 — Cópia Principal (`A` até `P`, 16 colunas)
| Índice | Col | Campo | Comportamento no App |
|---|---|---|---|
| 0 | A | `Shift Date` | Auto (data do turno atual, editável, formato `DD/MM/YYYY`) |
| 1 | B | `Case Date` | Auto (hoje `DD/MM/YYYY`, editável) |
| 2 | C | `Shift` | Alternador rápido entre `19:00-03:00` (padrão) e `Other` direto no topo do caso |
| 3 | D | `Team member` | Padrão do perfil (configurável) |
| 4 | E | `Ticket ID` | Input com autocomplete de prefixos rápidos (`Teams - `, `P-`, `C-`, etc.) |
| 5 | F | `Type` | Padrão `Live` (toggle para `Practice`) |
| 6 | G | `Case State` | `Closed`, `In Progress`, `Pending`, `Open` (auto-sugerido pelo cenário) |
| 7 | H | `Operator / Customer` | Combobox com autocomplete normalizado (evita `Xlarge` vs `XLarge`) |
| 8 | I | `Issue summary (what was reported)` | Pré-preenchido pelo cenário, editável |
| 9 | J | `Actions taken` | `Solved by me`, `Information only`, `Escalated`, `Waiting on provider`, `Waiting on operator`, `Solved by someone else` |
| 10 | K | `Reasoning (why you concluded this)` | Pré-preenchido pelo cenário (com variáveis aplicadas), editável |
| 11 | L | `Conclusion (reply sent or proposed)` | Resposta formal gerada pelo cenário (preserva quebras de linha no Excel Online!) |
| 12 | M | `Escalated to` | Vazio por padrão ou pré-preenchido (`Provider`, `Evolution`, `Internal Team (Alex / Genimir / Pedro)`, etc.) |
| 13 | N | `Recorded in ticket and / or handover?` | Padrão `Yes` |
| 14 | O | `Current ticket situation (Live + In Progress / Pending)` | Construtor rápido com **2 timestamps (BRT)**: hora da mensagem do operador + hora da resolução/escalação. Ex: `Operator (14:56) > Team > Resolved (15:04)`, `Operator (14:56) > Team > Provider (15:08)` ou `Operator (14:56) > Team > Internal (15:05)` — com botão "Agora" e edição livre |
| 15 | P | `Estimated resolution time` | Vazio por padrão (regra: nunca prometer prazo sem confirmação) |

### Bloco 2 — Opcional Técnico (`Q` até `Z`, 10 colunas — Painel Retrátil)
`Provider`, `Session or round ID included?`, `Time in UTC included?`, `Error text included?`, `Operators affected (number)`, `Scope checked?`, `Where the issue sits`, `Money or balance involved?`, `Amount in EUR (if money)`, `Known outcome`.
- Por padrão a cópia principal envia **`A` → `P`**.
- Se o usuário marcar "Incluir opcionais (`Q–Z`)", copia **`A` → `Z`** (26 colunas).

### Zona Protegida (`AA` até `AR`) — Intocável
Contém `Row check` e todas as colunas de revisão/fórmulas. O app nunca gera cópia atravessando essa zona.

### Bloco 3 — Open-Case Follow-up (`AS` até `AZ`, 8 colunas)
Ativado automaticamente quando `Type = Live` e `Case State` ∈ `{Open, In Progress, Pending}`:
| Índice | Col | Campo | Padrão / Sugestão |
|---|---|---|---|
| 0 | AS | `Priority` | `Low` / `Normal` / `Urgent` |
| 1 | AT | `Escalate now?` | `No` / `Yes` |
| 2 | AU | `Why unresolved` | `Waiting on provider` / `Waiting on internal team` / `Waiting on operator` |
| 3 | AV | `Next action` | Presets clicáveis (ex: *"Follow up with the provider after 24 hours without a reply"*) |
| 4 | AW | `Follow up with customer?` | `No` / `Yes` |
| 5 | AX | `Next update due` | Opcional / vazio por padrão |
| 6 | AY | `Owner of next step` | Padrão `Next shift` ou analista atual / `Pedro` / `Alex` |
| 7 | AZ | `Last updated` | Auto: `BR HH:MM - DD/MM/YYYY` |

---

## 4. Funcionalidades Planejadas (v1)

### 4.1. Tela Principal — Registro Rápido & Cenários no Gatilho
- **Barra de busca instantânea de cenários** (`Ctrl+K`) + chips de categoria (*Todos*, *Favoritos*, *Game Round*, *Game Launch*, *Round Check / Fraud*, *Escalation*, *Geral*).
- **Fluxo ultra-rápido:**
  1. Seleciona um cenário (ou começa em branco).
  2. Se o cenário tiver placeholders (`[Player ID]`, `[Round ID]`, `[Game]`, `[Time UTC]`, etc.), aparece uma **faixa de variáveis** — digitou ali, já atualiza `Reasoning` e `Conclusion` automaticamente.
  3. Mostra **Lembretes de Runbook** do cenário (ex: *"Não compartilhar Provider Request/Response nem Full Log"*).
  4. **Guardrails de QA** alertam em tempo real:
     - Caso envolve dinheiro/saldo e não foi escalado.
     - `>= 3` operadores afetados e não foi escalado como incidente geral.
     - Evolution fraud/legitimacy com valor `< 5000` (sugere o template de recusa abaixo do threshold).
     - `Case State = Closed`, mas a nota em `Current ticket situation` contém `"waiting"` / `"pending"`.
     - Placeholder esquecido na resposta (ex: `[Player ID]` ainda sem preencher!).
     - Alerta se texto da resposta parecer prometer prazo ou mencionar dados internos de provedor.
  5. **Botões de ação rápida (com atalhos):**
     - `Copiar Resposta (Teams)` — copia apenas o texto de `Conclusion`.
     - `Copiar Linha Excel (A–P)` — copia linha pronta para `Ctrl+V` na célula `A`.
     - `Copiar Follow-up (AS–AZ)` — habilitado quando o caso estiver aberto/pendente, pronto para `Ctrl+V` na célula `AS`.
     - `Salvar no Turno` — grava no histórico local do turno (com opção "Salvar & Copiar A–P" em 1 clique!).
     - `Gerar Escalação` — abre preview do `Template 3: Escalation` já preenchido com os dados do caso.

### 4.2. Catálogo Pré-Carregado de Cenários (Seed Inicial)
Já vem pronto na primeira abertura (todos 100% editáveis no app):
1. **Open / Unclosed Round (`Timeout` + `Insufficient Funds`)**
2. **Round Details & Hand History Delivery**
3. **Round Details — Escalation to Provider (Dispute / Hand History)**
4. **Round Legitimacy — Platform-Side Verification Only (No Audit)**
5. **Round Legitimacy — Evolution Below 5,000 EUR/USD Threshold**
6. **Round Legitimacy — Evolution Above 5,000 EUR/USD (Escalation)**
7. **Round Legitimacy — Provider Audit Update (Confirmed Legitimate)**
8. **Opposite Betting Check — Excluded Games (Evolution)**
9. **Opposite Betting Check — Escalated to Provider**
10. **Zero-Bet Rounds Resulting in Wins (Free Spins Mechanic)**
11. **Provider-Confirmed Irregularity / Dealer Error Corrected**
12. **Multi-Wager Balance Discrepancy with Payload Breakdown**
13. **Rollback Due to Timeouts**
14. **Game Launch — Session Init / Auth Snag (Isolated Occurrence)**
15. **Game Launch — Game Unavailable (Checking with Provider)**
16. **Game Launch — Player-Side Connection Issues (Provider Confirmed OK)**
17. **Game Launch — Suspended Player Account**
18. **Game Launch — Regional / Geo-Restriction Check (Working vs Blocked)**
19. **First Reply — Request Missing Information (Step 0)**
20. **Whitelisting / Production IP Addresses Request**
21. **Internal Escalation (BackOffice / Platform / Expired Logs)**

### 4.3. Assistente de Triagem & Ferramentas de Apoio
- **Árvore interativa "Onde está o problema?"** baseada nos 3 runbooks (`Game Launch`, `Game Round`, `Round Check`):
  - Seleciona o tipo de problema → marca o que está vendo nas abas do Backoffice (`Operator Request`, `Provider Request`, `Provider Response`, `Operator Response`, `getAccount`, `Rollback`, etc.) → mostra o diagnóstico + link direto **"Aplicar cenário sugerido"** no formulário principal.
- **Gerador de First Reply (Step 0):** checkboxes do que faltou na mensagem do operador (Player/Round/Session ID, Game Name/ID, Time + Timezone, Error message, Screenshot) → gera a mensagem formal pedindo exatamente o que falta, numa só mensagem.
- **Conversor BR ↔ UTC:** converte horário digitado ou hora atual instantaneamente entre BRT (`UTC-3`) e `UTC`, com botão de copiar.
- **Verificador rápido Evolution 5k** + **Regra "O que compartilhar vs NÃO compartilhar"** (tabela visual sempre à mão) + **Glossário pesquisável** (todos os termos do `Company Glossary.pdf`).

### 4.4. Fila do Turno, Pendentes & Handover
- Lista todos os casos registrados no turno atual + painel dedicado de **Casos Abertos / Pendentes** (inclusive de turnos anteriores até serem fechados).
- Permite **editar um caso pendente** (ex: provedor respondeu → muda para `Closed`, troca a resposta pro template de retorno do provedor, copia atualização e fecha).
- **Cópia em Lote (Batch):** selecionar múltiplos casos e copiar todas as linhas `A–P` de uma vez para colar no Excel Online.
- **Gerador de Shift Handover (1 clique):** gera o `Template 4: Shift handover` (`Open`, `Watching`, `Done`, `Follow-ups`) a partir dos casos do turno!
- **Exportar CSV de backup** do turno/histórico.

### 4.5. Gerenciador de Cenários (CRUD) & Configurações
- Criar, editar, duplicar, favoritar e excluir cenários sem tocar em código.
- Exportar/importar catálogo de cenários em `.json`.
- Configurações de perfil (`Team member`, `Shift` padrão, lista editável de `Operators` e `Providers`, modo de cópia `HTML+TSV` vs `TSV puro` para ajuste fino com Excel Online).
- Seção reservada (desabilitada/placeholder na v1) para **Configuração de IA (CLI / API)** na v2.

---

## 5. Decisões Finais Confirmadas & Plano de Design (Stitch)

- [x] **Perfil / Shift:** Alternância rápida entre `19:00-03:00` (padrão) e `Other` no topo do caso; `Team member` configurável nas Configurações.
- [x] **Coluna `O` (`Current ticket situation`):** Padrão com **horário em que o operador mandou a mensagem/ticket** + **horário em que resolvemos, escalamos pro provedor ou escalamos internamente** (com preenchimento automático do horário atual e edição livre).
- [x] **Visual / Layout:** Tema **Dark** compacto pensado para dividir a tela lado a lado com o navegador (Teams/Backoffice/Excel Online), com suporte a alternar **Claro/Escuro**.
- [x] **Catálogo inicial:** Seguir com os 21 cenários pré-carregados e evoluir sob demanda.
- [x] **Design-first no Stitch:** Criado projeto no Google Stitch (`projects/1354456726061630693`), Design System **GV Ops Dark** (`assets/2292c123a5c14ea283464361ff08afae`, fonte em `.stitch/DESIGN.md`, metadados em `.stitch/metadata.json`) e geradas as 4 telas desktop (PNG + HTML salvos em `.stitch/designs/`):
  1. **Quick Case Workspace** (`20113729ae6d42adb54bf33d7f4f64f6` → `.stitch/designs/quick-case.png` / `.html`)
  2. **Triage & Runbook Assistant** (`b5a4dec6fa8a4d228770bdf497f391ee` → `.stitch/designs/triage-guides.png` / `.html`)
  3. **Shift Queue & Handover** (`80a928f0707e4d87aa16a9d3d99ffd45` → `.stitch/designs/shift-queue.png` / `.html`)
  4. **Scenarios Manager & Settings** (`4b071bc1d10240b4b64b55f36b035cd5` → `.stitch/designs/scenarios-settings.png` / `.html`)

---

## 6. Changelog das Decisões
- **2026-12-13 (v0.1):** Análise dos 7 arquivos da pasta e criação da especificação inicial.
- **2026-12-13 (v0.2):** Definidos ambiente (Linux/Wayland), fluxo real com Excel Online compartilhado (blocos `A–P` e `AS–AZ`), stack (**Python + `uv` + PySide6/Qt6 + SQLite**), estratégia de clipboard dual (`HTML table + TSV` preservando quebras de linha no Excel Online), arquitetura preparada para IA futura (CLI ou API) e desenho completo das telas/cenários da v1.
- **2026-12-13 (v0.3):** Confirmados Shift (`19:00-03:00` / `Other`), formato dual-timestamp da Coluna `O` (hora da mensagem do operador + hora da resolução/escalação), tema Dark com toggle Light/Dark, e criação prévia do Design System (`.stitch/DESIGN.md`) + telas no Google Stitch antes da implementação do front.
- **2026-12-13 (v0.4):** Projeto Stitch `1354456726061630693` criado com Design System `GV Ops Dark` (`assets/2292c123a5c14ea283464361ff08afae`) e 4 telas desktop geradas e baixadas em `.stitch/designs/` + `.stitch/metadata.json`.
- **2026-12-13 (v0.5 — MVP v0.1.0 implementado):** Implementado aplicativo desktop completo em Python (`uv`) + PySide6 + SQLite com as 4 telas fiéis ao Stitch (Dark + Light mode), 21 cenários pré-carregados, construtor dual-timestamp da Coluna `O`, clipboard HTML+TSV (`A–P`, `A–Z`, `AS–AZ`, batch), guardrails de QA em tempo real, assistente de diagnóstico dos 3 runbooks + glossário, Shift Queue + gerador de Handover/Escalation, camada `app/services/ai/` pronta para v2 (CLI/API) e 7 testes automatizados passando.
- **2026-12-13 (v0.6 — Read-Only Watch Folder Sync):** Adicionado `openpyxl` + motor somente-leitura `app/services/sheet_sync.py` (`QFileSystemWatcher` com debounce de 450ms) vigiando `./sheet_sync/` por padrão (configurável em *Profile & Clipboard*). Carrega automaticamente o `.xlsx` ou `.csv` mais recente da planilha `Backlog Cases` sem travar nem alterar o arquivo (com suporte bônus a `Sync Clipboard` via `Ctrl+C` do Excel Online), exibindo a aba **Live Sheet View (Read-Only)** na Shift Queue (filtros *Open Live*, *Live*, *Mine*, *Alerts*, *All*, botão `Load` para abrir no Quick Case), integrando pendentes no **Shift Handover** e disparando alerta de **Ticket Duplicado em Aberto** no Quick Case.

---

## 7. Como Executar & Testar

```bash
# Abrir o aplicativo desktop (Linux / Wayland)
uv run gv-support

# Executar a suíte de testes automatizados (unitários + UI smoke test)
QT_QPA_PLATFORM=offscreen uv run pytest -v
```

### Sincronização Somente-Leitura da Planilha (`./sheet_sync/`)
- Solte qualquer exportação `.xlsx` ou `.csv` do **Backlog Cases** dentro da pasta `./sheet_sync/` (ou use o botão **Open Folder** dentro da aba **Live Sheet View**).
- O app detecta e recarrega automaticamente o arquivo mais recente em modo `read_only` (em memória, sem nunca modificar ou travar a planilha original).
- Também é possível copiar linhas direto no Excel Online (`Ctrl+C`) e clicar em **Sync Clipboard** para atualizar sem baixar arquivo.

### Atalhos de Teclado
- `Ctrl+K` — Focar busca instantânea de cenários (vai direto para **Quick Case**)
- `Ctrl+Enter` — Copiar linha do Excel (`A–P`, ou `A–Z` se opcionais estiverem marcados)
- `Ctrl+Shift+Enter` — Copiar bloco de Follow-up (`AS–AZ`) para casos `Open` / `In Progress` / `Pending`
- `Ctrl+S` — Salvar / atualizar caso na **Shift Queue**
- `Ctrl+1` .. `Ctrl+4` — Alternar rapidamente entre as 4 telas

