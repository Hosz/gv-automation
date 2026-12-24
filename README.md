# GV Support Desk (`gv-automation`)

**Desktop L1 / NOC Technical Support Cockpit & Excel Online Automation**  
*Built with Python 3.12+, PySide6 (Qt 6), SQLite & openpyxl — available for Linux (Wayland/X11) & Windows.*

<p>
  <a href="#-português-br"><strong>🇧🇷 Português (BR)</strong></a> &nbsp;·&nbsp;
  <a href="#-english"><strong>🇺🇸 English</strong></a>
</p>

---

## 🇧🇷 Português (BR)

### Visão Geral

O **GV Support Desk** é uma aplicação desktop nativa e orientada a teclado para operações de **Suporte Técnico N1 / NOC**, projetada para rodar confortavelmente lado a lado com o navegador (Microsoft Teams, Backoffice e Excel Online).

Ele elimina a digitação repetitiva na planilha `Backlog Cases`, centraliza cenários recorrentes com respostas padronizadas, aplica **guardrails de QA em tempo real** e oferece ferramentas integradas de triagem, conversão BRT ↔ UTC, sincronização somente-leitura da planilha e geração automática de *Shift Handover* e *Escalation*.

---

### Principais Funcionalidades

- **Quick Case Workspace (Registro Rápido + 21 Cenários Prontos):**
  - Busca instantânea (`Ctrl+K`, `Enter` aplica o primeiro resultado), filtros por categoria e favoritos (*Starred*).
  - **Barra Dinâmica de Variáveis:** detecta automaticamente placeholders (`[Player ID]`, `[Round ID]`, `[Game]`, etc.) com indicador visual de preenchimento (`X/Y required` → `Y/Y filled`) e atualização em tempo real do *Issue Summary*, *Reasoning* e *Conclusion*.
  - **Construtor Dual-Timestamp (Coluna O):** monta automaticamente a linha do tempo em BRT (`Operator (HH:MM) > Team > Resolved / Provider / Internal (HH:MM)`) com botões `Now` e pills de estágio.
- **Clipboard Excel Online Seguro (Preserva Formatação da Tabela):**
  - Envia por padrão **TSV Valores Puros (`text/plain` RFC-4180, sem `text/html`)** diretamente via `QClipboard` nativo no Wayland — preserva **100% da formatação customizada** da planilha (bordas, cores de tabela, fontes, validações de dropdown e formatos de data/número) ao colar com `Ctrl+V` na célula `A`.
  - Também oferece modo **TSV Single-Line** (achata quebras de linha caso o navegador divida células multilinha) e modo legado **HTML + TSV** em *Profile & Clipboard*.
  - Copia exatamente os blocos **`A–P`** (16 colunas obrigatórias), **`A–Z`** (com opcionais técnicos `Q–Z`) e **`AS–AZ`** (8 colunas de *Open-Case Follow-up*), **nunca atravessando a zona protegida de fórmulas/revisão (`AA–AR`)**.
- **Guardrails de QA em Tempo Real:**
  - Detecta placeholders não preenchidos, campos obrigatórios vazios, caso envolvendo saldo/dinheiro sem escalação, incidente geral (`>= 3` operadores) sem escalação, regra de **5.000 EUR/USD em 30 dias** (Evolution), `Closed` com texto mencionando `waiting/pending`, vazamento de logs internos do provedor, promessas não confirmadas, insinuação de fraude e **tickets duplicados em aberto** na planilha sincronizada.
- **Live Sheet View — Sincronização Somente-Leitura (`./sheet_sync/` + Clipboard) & Ticket Details:**
  - Monitora automaticamente arquivos `.xlsx` ou `.csv` em `./sheet_sync/` via `QFileSystemWatcher` (leitura 100% em memória, sem travar nem alterar o arquivo original) e suporta **Sync Clipboard** (`Ctrl+C` direto do Excel Online).
  - **Painel Ticket Details (clique na linha ou duplo-clique para expandir):** exibe todas as informações completas do caso (`A–P`, `Q–Z`, `AS–AZ`, notas do revisor `AA–BB`) e extrai automaticamente **hyperlinks clicáveis** inseridos na planilha (`Insert Link` em `.xlsx`, fórmulas `=HYPERLINK(...)`, HTML do clipboard e URLs inline — ex. Evolution ServiceDesk) com botões **Open** e **Copy**.
  - Interface totalmente **responsiva** (a partir de `800×600` para uso lado a lado com Teams/Excel Online), com headers alinhados e painéis adaptativos. *(A integração opcional Excel Online via Microsoft Graph permanece pronta no código atrás de `EXCEL_ONLINE_UI_ENABLED = False`.)*
- **Triage & Runbook Assistant:**
  - Árvore interativa de diagnóstico por sintomas de log (*Game Launch*, *Game Round*, *Round Check*) com botão direto para aplicar o cenário sugerido.
  - **Conversor BRT ↔ UTC**, construtor de **First Reply (Step 0)**, cartão de **Política de Compartilhamento**, validador rápido da **regra 5k** e **Glossário pesquisável**.
- **Shift Queue & Handover Composer:**
  - Fila local em SQLite com filtros do turno, seleção múltipla e **cópia em lote (Batch)** para `A–P` e `AS–AZ`, exportação CSV e gerador automático de **Shift Handover (Template 4)** e **Escalation (Template 3)**.
- **Design Tátil & Feedback de Sistema (`GV Ops Dark` + `Light`):**
  - Tema escuro de baixa fadiga visual + alternância instantânea para tema claro.
  - Microinterações táteis nativas: pulso no clique, depressão física de botões, confirmação inline nos próprios botões (`Copied Excel A-P`, `Saved #ID`), destaque nos campos atualizados, toasts animados com barra de progresso e pausa no hover, relógios `BRT`/`UTC` clicáveis para copiar e transições suaves.
- **Integração Nativa com Antigravity CLI (`agy`) e Subprocess CLIs:**
  - **AI Auto-Fill Multimodal (`Ctrl+Shift+A`):** aceita qualquer combinação de **mensagem do operador**, **notas/contexto livre do analista (PT ou EN)** e **prints/screenshots** (`Ctrl+V` direto do clipboard, botão *Paste Print*, seleção de arquivos ou *drag & drop* — isolados em diretório temporário somente-leitura via `--add-dir`). Extrai via `--json-schema` todos os IDs, operador, provedor, valores, horário BRT, cenário correspondente e, quando há contexto/prints de investigação, preenche também `Case State`, `Actions Taken`, `Escalated To`, `Reasoning` (Coluna K), `Next Action` e rascunho de `Conclusion` (Coluna L).
  - **AI Polish + Undo:** revisa a resposta de `Conclusion` em inglês formal N1 respeitando estritamente os guardrails (preserva placeholders/IDs, nunca vaza logs internos nem promete prazos), com botão **Undo** instantâneo.
  - **Retroalimentação Contínua & Memória da Planilha (`Ctrl+Shift+L`):** indexa automaticamente no SQLite cada atualização da planilha (`sheet_sync/` ou *Sync Clipboard*) sem gastar IA, injeta os casos aprovados (`Pass`) mais parecidos + regras de QA aprendidas no *AI Auto-Fill* e *AI Polish*, e oferece a janela **AI Sheet Learning** (com revisão/aprovação humana antes de salvar) para propor novos cenários recorrentes, refinar templates/dicas com base nos apontamentos do revisor (`Needs work`/`Fail`), criar regras de QA permanentes e normalizar operadores/provedores.
  - Execução assíncrona em `QThread` (sem travar a UI) + presets rápidos em *Scenarios & Settings → AI Connector* (`agy Hydrogen Fast`, `Carbon`, `Neon`, `gemini`, `claude`, `ollama`) com salvamento automático no SQLite.
- **Scanner de Atualizações & Instalação Direta no PC (`App & Updates`):**
  - Verifica automaticamente no startup (e sob demanda pelo botão `vX.Y.Z · Updates` no sidebar ou na aba *Scenarios & Settings → App & Updates*) se há uma nova versão publicada no GitHub Releases.
  - **Auto-Update em 1 Clique com Verificação SHA-256:** baixa o pacote da plataforma (Windows `.exe` ou Linux `.tar.gz`), valida o hash em `SHA256SUMS.txt`, instala no lugar e reinicia o aplicativo automaticamente sem perder seu banco de dados.
  - **Instalação Direta como App Próprio no PC:** registra atalho no Menu Iniciar / Menu de Aplicativos, Área de Trabalho e *Apps e Recursos* do Windows (`HKCU`, sem precisar de administrador/sudo), via botão **Install App on This PC**, flags CLI (`--install`, `--uninstall`, `--check-update`) ou comando único de instalação direta.

---

### Atalhos de Teclado

| Atalho | Ação |
|---|---|
| `Ctrl+K` | Focar busca instantânea de cenários no **Quick Case** (`Enter` aplica o 1º item) |
| `Ctrl+Shift+A` | Abrir **AI Auto-Fill** para extrair campos/cenário de uma mensagem do Teams |
| `Ctrl+Shift+L` | Abrir **AI Sheet Learning** para retroalimentar cenários, regras QA e lookups a partir da planilha |
| `Ctrl+Enter` | Copiar linha formatada para o Excel Online (`A–P` ou `A–Z`) |
| `Ctrl+Shift+Enter` | Copiar bloco *Open-Case Follow-up* (`AS–AZ`) |
| `Ctrl+S` | Salvar / atualizar caso na **Shift Queue** |
| `Ctrl+1` .. `Ctrl+4` | Alternar entre *Quick Case*, *Triage & Guides*, *Shift Queue* e *Scenarios & Settings* |

---

### Estrutura do Projeto

```text
gv-automation/
├── app/
│   ├── main.py                      # Entrypoint PySide6 + filtro tátil global
│   ├── config.py                    # Caminhos, constantes de domínio e colunas Excel
│   ├── db/
│   │   ├── database.py              # Camada SQLite (casos, cenários, lookups, settings)
│   │   ├── models.py                # Dataclasses de domínio
│   │   └── seed.py                  # 21 cenários iniciais, diagnósticos e glossário
│   ├── services/
│   │   ├── clipboard_excel.py       # Exportação HTML Table + TSV (A–P, A–Z, AS–AZ)
│   │   ├── guardrails.py            # Motor de validação QA em tempo real
│   │   ├── handover.py              # Geradores de Shift Handover, Escalation e CSV
│   │   ├── sheet_sync.py            # Leitor read-only (.xlsx/.csv/clipboard) + Watch Folder
│   │   ├── template_engine.py       # Placeholders, Coluna O, Step 0 e BRT ↔ UTC
│   │   └── ai/                      # Interface abstrata + stubs CLI/API (v2)
│   └── ui/
│       ├── assets/                  # SVGs de controles (checkboxes e chevrons Dark/Light)
│       ├── icons.py                 # Fábrica de ícones SVG monocromáticos HiDPI
│       ├── motion.py                # Motor de microinterações, pulsos e transições Qt
│       ├── theme.py                 # Tokens e QSS 'GV Ops Dark' + variante Light
│       ├── main_window.py           # Shell lateral fixo, relógios ao vivo e atalhos
│       ├── views/                   # 4 telas principais do workspace
│       └── widgets/                 # Toast animado, GuardrailBanner, VariableBar, Dialogs
├── packaging/                       # Spec PyInstaller cross-platform (Windows & Linux)
├── scripts/
│   ├── install-windows.ps1          # Instalador direto 1-linha Windows (PowerShell + SHA-256)
│   └── install-linux.sh             # Instalador direto Linux (remoto, release ou .venv local)
├── .github/workflows/release.yml    # Pipeline automático de GitHub Releases (Windows + Linux)
├── sheet_sync/                      # Pasta monitorada (arquivos .xlsx/.csv ignorados no Git)
├── tests/                           # Testes unitários, sheet sync e smoke tests de UI
├── .stitch/                         # Design System (DESIGN.md) e telas de referência
├── PROJECT_SPEC.md                  # Especificação técnica e operacional detalhada
└── pyproject.toml                   # Metadados e dependências (uv / hatchling)
```

---

### Instalação Direta no PC (Recomendado — Sem Baixar Releases Manualmente)

Instale o **GV Support Desk** diretamente no computador como um app próprio (sem precisar instalar Python nem baixar arquivos manualmente). Depois de instalado, o próprio app faz **scan de updates** automaticamente e se atualiza em 1 clique com verificação SHA-256:

- **Windows (x64 — PowerShell, 1 comando, sem precisar de Admin):**
  ```powershell
  irm https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-windows.ps1 | iex
  ```
  Instala em `%LOCALAPPDATA%\GVSupportDesk\app\GVSupportDesk.exe`, cria atalho no **Menu Iniciar** e na **Área de Trabalho** e registra em *Configurações → Aplicativos* (desinstalação limpa preservando `%LOCALAPPDATA%\GVSupportDesk\gv_support.db`).

- **Linux (x64 — Terminal, 1 comando, sem precisar de `sudo`):**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-linux.sh | bash
  ```
  Instala em `~/.local/share/gv-support-desk/bin/` e aparece imediatamente no menu do sistema (KDE Kickoff / KRunner / GNOME) com o ícone oficial. Para remover preservando seus dados: `gv-support-desk --uninstall`.

> **Prefere download manual?** Os arquivos também continuam em **[GitHub Releases](https://github.com/Hosz/gv-automation/releases)** — ao abrir o executável portátil, você pode clicar em **Install App on This PC** em *Scenarios & Settings → App & Updates* (ou rodar `--install`) para fixá-lo permanentemente no PC.

### Instalação via Código-Fonte (Desenvolvimento)

**Pré-requisitos:** Python **3.12+** e [`uv`](https://docs.astral.sh/uv/) instalados.

```bash
# 1. Clonar o repositório
git clone git@github.com:Hosz/gv-automation.git
cd gv-automation

# 2. Instalar dependências
uv sync --extra dev

# 3. Abrir o aplicativo desktop
uv run gv-support

# (Opcional) Instalar atalho no menu desktop do Linux usando a .venv local
./scripts/install-linux.sh
```

#### Executar os Testes

```bash
QT_QPA_PLATFORM=offscreen uv run pytest -v
```

---

### Privacidade e Dados Locais

Para evitar vazamento acidental de planilhas reais, documentos internos ou bancos locais, o `.gitignore` bloqueia automaticamente:

- `private/` — pasta local dedicada para documentos pessoais, PDFs de runbooks e planilhas de referência;
- `data/` e `*.db` / `*.sqlite*` — banco SQLite local (`data/gv_support.db`);
- `sheet_sync/*` (exceto `sheet_sync/README.txt`) — arquivos `.xlsx`/`.csv` soltos na pasta monitorada;
- Qualquer arquivo `*.pdf`, `*.csv`, `*.xlsx`, `*.xls`, backups exportados e `.env*`.

---

### Licença

Distribuído sob a licença **MIT**. Consulte o arquivo [LICENSE](LICENSE) para mais detalhes.

---
---

## 🇺🇸 English

### Overview

**GV Support Desk** is a native, keyboard-first desktop cockpit for **L1 Technical Support & NOC** operations, designed to run comfortably side-by-side with a browser (Microsoft Teams, Backoffice, and Excel Online).

It eliminates repetitive data entry into the `Backlog Cases` spreadsheet, centralizes recurring incident scenarios with standardized client replies, enforces **real-time QA guardrails**, and integrates log troubleshooting runbooks, BRT ↔ UTC time conversion, read-only spreadsheet sync, and one-click *Shift Handover* / *Escalation* generation.

---

### Key Features

- **Quick Case Workspace (Fast Logging + 21 Pre-loaded Scenarios):**
  - Instant search (`Ctrl+K`, press `Enter` to apply the top match), category chips, and Starred favorites.
  - **Dynamic Variable Bar:** automatically extracts `[Placeholder]` tokens (`[Player ID]`, `[Round ID]`, `[Game]`, etc.) with live completion pills (`X/Y required` → `Y/Y filled`) and instant live rendering across *Issue Summary*, *Reasoning*, and *Conclusion*.
  - **Column O Dual-Timestamp Builder:** generates standardized BRT timelines (`Operator (HH:MM) > Team > Resolved / Provider / Internal (HH:MM)`) with one-click `Now` stamps and stage pills.
- **Formatting-Safe Excel Online Clipboard (Values-Only TSV):**
  - Defaults to **plain-text RFC-4180 TSV (`text/plain` only, zero `text/html`)** via native Qt `QClipboard` on Wayland — preserves **100% of custom Excel table styles**, borders, fills, fonts, dropdown validations, and date/number formats when pasting into cell `A` with `Ctrl+V`.
  - Also includes **TSV Single-Line** (flattens internal newlines if a browser splits multi-line plain-text cells) and legacy **HTML + TSV** modes under *Profile & Clipboard*.
  - Copies exact **`A–P`** (16 mandatory columns), **`A–Z`** (with optional `Q–Z` technical block), and **`AS–AZ`** (8 *Open-Case Follow-up* columns) while **never touching the protected formula/reviewer zone (`AA–AR`)**.
- **Real-Time QA Guardrails:**
  - Flags unfilled placeholders, missing mandatory fields, un-escalated money/balance cases, un-escalated general incidents (`>= 3` operators), **Evolution 5,000 EUR/USD 30-day threshold** checks, `Closed` cases with `waiting/pending` notes, internal provider log leaks, unconfirmed promises, fraud wording, and **duplicate open tickets** found in the synced spreadsheet.
- **Live Sheet View — Read-Only Sync (`./sheet_sync/` + Clipboard) & Ticket Details:**
  - Watches `./sheet_sync/` automatically for `.xlsx` or `.csv` exports via `QFileSystemWatcher` (100% in-memory read-only parsing — zero file locks or modifications) and supports **Sync Clipboard** (`Ctrl+C` directly from Excel Online).
  - **Ticket Details Inspector (click any row or double-click to expand):** shows full ticket metadata (`A–P`, `Q–Z`, `AS–AZ`, reviewer QA checks `AA–BB`) and automatically extracts **clickable hyperlinks** from `.xlsx` cells (`Insert Link`), `=HYPERLINK(...)` formulas, clipboard HTML, and inline URLs (e.g., Evolution ServiceDesk) with 1-click **Open** and **Copy**.
  - Fully **responsive desktop layout** (down to `800×600` for split-screen alongside Teams/Excel Online) with adaptive panes and aligned tab headers. *(Optional Microsoft Graph Excel Online live sync remains intact in code behind `EXCEL_ONLINE_UI_ENABLED = False`.)*
- **Triage & Runbook Assistant:**
  - Interactive log-symptom diagnostic tree (*Game Launch*, *Game Round*, *Round Check*) that applies the suggested scenario directly to *Quick Case*.
  - **BRT ↔ UTC Converter**, **Quick First Reply (Step 0)** builder, **Share Policy** reference card, **Evolution 5k** calculator, and searchable **Company Glossary**.
- **Shift Queue & Handover Composer:**
  - Local SQLite shift queue with filters, multi-select **batch Excel copy** (`A–P` and `AS–AZ`), CSV backup export, and auto-populated **Shift Handover (Template 4)** & **Escalation (Template 3)** composer.
- **Tactile Interaction Design & System Feedback (`GV Ops Dark` + `Light`):**
  - Low-fatigue dark cockpit theme with instant Light mode toggle.
  - Native tactile microinteractions: click-point pulses, mechanical keycap press depth, inline button confirmations (`Copied Excel A-P`, `Saved #ID`), subtle field-update highlights, hover-pausable animated toasts with countdown bars, click-to-copy live `BRT`/`UTC` clocks, and smooth collapsible/view transitions.
- **Native Antigravity CLI (`agy`) & Subprocess AI Integration:**
  - **Multimodal AI Auto-Fill (`Ctrl+Shift+A`):** accepts any combination of **operator Teams message**, **free-form analyst notes/context (EN or PT)**, and **screenshots/prints** (`Ctrl+V` straight from clipboard, *Paste Print*, file picker, or drag & drop — isolated into a temporary read-only staging folder via `--add-dir`). Extracts IDs, operator, provider, amounts, BRT time, matching scenario, and — when investigation notes/prints are supplied — also drafts `Case State`, `Actions Taken`, `Escalated To`, `Reasoning` (Column K), `Next Action`, and guardrail-safe `Conclusion` (Column L).
  - **AI Polish + Undo:** refines the `Conclusion` reply into crisp, guardrail-safe formal L1 English (preserving all `[Placeholders]` and IDs, never leaking provider logs or promising timelines) with 1-click **Undo**.
  - **Continuous AI Feedback & Sheet Memory (`Ctrl+Shift+L`):** automatically indexes synced spreadsheet updates into SQLite (zero AI cost), feeds the closest approved historical cases + active learned QA rules into *AI Auto-Fill* and *AI Polish*, and provides the human-in-the-loop **AI Sheet Learning** dialog to review & approve recurring new scenarios, template/tip refinements from reviewer feedback, permanent QA rules, and normalized operators/providers.
  - Non-blocking background execution via `QThread` + one-click presets in *Scenarios & Settings → AI Connector* (`agy Hydrogen Fast`, `Carbon`, `Neon`, `gemini`, `claude`, `ollama`) with automatic SQLite persistence.
- **Built-In Update Scanner & Direct PC Installation (`App & Updates`):**
  - Automatically scans GitHub Releases in the background on startup (and on demand via the sidebar `vX.Y.Z · Updates` pill or *Scenarios & Settings → App & Updates*).
  - **1-Click SHA-256 Verified Self-Update:** downloads the OS package (Windows `.exe` or Linux `.tar.gz`), verifies its `SHA256SUMS.txt` digest, swaps the installed app in place, and relaunches cleanly while preserving all user data.
  - **Direct Native PC Installation:** registers Start Menu / Application Menu entries, optional Desktop shortcut, and Windows Apps & Features (`HKCU`, no admin/sudo required) via the in-app **Install App on This PC** button, CLI flags (`--install`, `--uninstall`, `--check-update`), or 1-line direct bootstrap installers.

---

### Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+K` | Focus instant scenario search in **Quick Case** (`Enter` applies the first match) |
| `Ctrl+Shift+A` | Open **AI Auto-Fill** to extract fields & scenario from a Teams message |
| `Ctrl+Shift+L` | Open **AI Sheet Learning** to review & apply new scenarios, QA rules, and lookups from the synced sheet |
| `Ctrl+Enter` | Copy formatted Excel Online row (`A–P` or `A–Z`) |
| `Ctrl+Shift+Enter` | Copy *Open-Case Follow-up* block (`AS–AZ`) |
| `Ctrl+S` | Save / update case in **Shift Queue** |
| `Ctrl+1` .. `Ctrl+4` | Switch between *Quick Case*, *Triage & Guides*, *Shift Queue*, and *Scenarios & Settings* |

---

### Project Structure

```text
gv-automation/
├── app/
│   ├── main.py                      # PySide6 entrypoint + global tactile event filter
│   ├── config.py                    # Paths, domain constants, and Excel column specs
│   ├── db/
│   │   ├── database.py              # SQLite persistence (cases, scenarios, lookups, settings)
│   │   ├── models.py                # Domain dataclasses
│   │   └── seed.py                  # 21 starter scenarios, diagnostics, and glossary
│   ├── services/
│   │   ├── clipboard_excel.py       # HTML Table + TSV builder (A–P, A–Z, AS–AZ)
│   │   ├── guardrails.py            # Real-time QA guardrail evaluator
│   │   ├── handover.py              # Shift Handover, Escalation, and CSV generators
│   │   ├── sheet_sync.py            # Read-only .xlsx/.csv/clipboard sync + Watch Folder
│   │   ├── template_engine.py       # Placeholders, Column O, Step 0, and BRT ↔ UTC
│   │   └── ai/                      # Abstract AI provider interface + CLI/API stubs (v2)
│   └── ui/
│       ├── assets/                  # Custom SVG control assets (Dark/Light checkboxes & chevrons)
│       ├── icons.py                 # HiDPI monochrome stroke SVG icon factory
│       ├── motion.py                # Tactile microinteractions, pulses, and Qt animations
│       ├── theme.py                 # 'GV Ops Dark' & Light tokens + QSS stylesheet builder
│       ├── main_window.py           # Fixed left navigation shell, live clocks, shortcuts
│       ├── views/                   # 4 primary workspace views
│       └── widgets/                 # Animated toast, GuardrailBanner, VariableBar, Dialogs
├── packaging/                       # Cross-platform PyInstaller spec (Windows & Linux)
├── scripts/
│   ├── install-windows.ps1          # Direct 1-line Windows installer (PowerShell + SHA-256)
│   └── install-linux.sh             # Direct Linux installer (remote release, tarball, or local .venv)
├── .github/workflows/release.yml    # Automated GitHub Releases workflow (Windows + Linux)
├── sheet_sync/                      # Read-only watch folder (.xlsx/.csv gitignored)
├── tests/                           # Unit, sheet sync, and headless UI smoke tests
├── .stitch/                         # Design System (DESIGN.md) and reference screens
├── PROJECT_SPEC.md                  # Full operational & technical specification
└── pyproject.toml                   # Project metadata & dependencies (uv / hatchling)
```

---

### Direct PC Installation (Recommended — No Manual Release Downloads)

Install **GV Support Desk** directly onto your computer as a native desktop app (no Python required). Once installed, it automatically scans for new releases and updates itself in 1 click with SHA-256 verification:

- **Windows (x64 — PowerShell 1-liner, no Admin needed):**
  ```powershell
  irm https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-windows.ps1 | iex
  ```
  Installs to `%LOCALAPPDATA%\GVSupportDesk\app\GVSupportDesk.exe`, adds Start Menu & Desktop shortcuts, and registers in Windows Apps & Features (uninstall preserves `%LOCALAPPDATA%\GVSupportDesk\gv_support.db`).

- **Linux (x64 — Terminal 1-liner, no `sudo` needed):**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-linux.sh | bash
  ```
  Installs to `~/.local/share/gv-support-desk/bin/` and appears immediately in your desktop menu (KDE Kickoff / KRunner / GNOME Overview). To uninstall while keeping data: `gv-support-desk --uninstall`.

> **Manual download?** Prebuilt packages remain available on **[GitHub Releases](https://github.com/Hosz/gv-automation/releases)** — you can also click **Install App on This PC** under *Scenarios & Settings → App & Updates* (or pass `--install`) anytime.

### Setup from Source (Development)

**Prerequisites:** Python **3.12+** and [`uv`](https://docs.astral.sh/uv/).

```bash
# 1. Clone the repository
git clone git@github.com:Hosz/gv-automation.git
cd gv-automation

# 2. Install dependencies
uv sync --extra dev

# 3. Launch the desktop application
uv run gv-support

# (Optional) Install Linux desktop menu entry backed by the local .venv
./scripts/install-linux.sh
```

#### Run Tests

```bash
QT_QPA_PLATFORM=offscreen uv run pytest -v
```

---

### Privacy & Local Data Protection

To prevent accidental leaks of real spreadsheets, internal runbook PDFs, or local databases, `.gitignore` strictly excludes:

- `private/` — dedicated local folder for personal documents, internal PDFs, and reference exports;
- `data/` and `*.db` / `*.sqlite*` — local SQLite database (`data/gv_support.db`);
- `sheet_sync/*` (except `sheet_sync/README.txt`) — spreadsheets dropped into the watch folder;
- All `*.pdf`, `*.csv`, `*.xlsx`, `*.xls`, exported backup files, and `.env*`.

---

### License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for full details.
