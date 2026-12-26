<div align="center">

<img src="./assets/jarvis-banner.svg" alt="JARVIS — Autonomous Windows Desktop AI Agent" width="100%" />

<br />

<img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=20&duration=2800&pause=1000&color=67E8F9&center=true&vCenter=true&width=760&lines=Multi-Provider+Vision+Desktop+Agent+(Gemini+%7C+Ollama+%7C+Groq+%7C+OpenAI+%7C+HF);Sees+Your+Screen+%E2%80%A2+Reasons+Like+a+Human+%E2%80%A2+Acts+With+Precision;ChatGPT-Style+React+Dashboard+with+Live+SSE+Trace+%26+History;Strict+Visual+Verification+%E2%80%A2+Zero+Blind+Assumptions" alt="Typing animation" />

<br />

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=0b0d12)
![Vite](https://img.shields.io/badge/Vite-5-646CFF?style=for-the-badge&logo=vite&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-Win32%20%2F%20DPI--Aware-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Multi-LLM](https://img.shields.io/badge/Providers-6%20Routers-6366F1?style=for-the-badge&logo=openai&logoColor=white)

<br />

**[Overview](#-project-overview) • [Diagrams](#-architecture--diagrams) • [Features](#-key-features) • [Modules](#-how-each-module-works) • [Quick Start](#-quick-start) • [Providers](#-supported-llm-providers)**

</div>

---

## 🎯 Project Overview

**JARVIS** (powered by the **Livin** automation engine) is an autonomous, vision-guided **Windows desktop AI agent** that operates your computer the way a careful human does.

Instead of relying on brittle hard-coded scripts or fragile selectors, JARVIS continuously **looks at your live screen**, reasons about what is already open or completed, executes native **Win32 mouse, keyboard, clipboard, scroll, and Paint drawing actions**, and **verifies every result visually** before declaring success.

### Problems It Solves
- **Windows DPI mismatch** — Enables per-monitor DPI awareness (`shcore.SetProcessDpiAwareness(2)`) so screenshots, coordinate math, and `SendInput` / `SetCursorPos` all share the exact physical pixel grid (`1920×1080`, etc.).
- **Inaccurate VLM click positions** — Overlays a subtle `0–1000` cyan coordinate ruler grid onto the frame sent to the model and computes exact integer desktop pixels in Python.
- **Premature completion & UI loops** — Blocks `"completed": true` until a fresh post-action screenshot provides explicit `verification_evidence`, and detects repeated or alternating `A → B → A → B` loops automatically.
- **Code editors & restricted portals** — Uses clipboard paste (`copy_to_clipboard` → `Alt+Space` → hover & click **Paste**) so auto-indentation never corrupts code.
- **Reliable canvas drawing** — Implements `paint_tool()` using real `SendInput` `MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE` events with a quick **double-tap-and-drag** gesture so Windows Paint and touch-aware canvases actually render strokes.

---

## 🏗️ Architecture & Diagrams

### 1. High-Level System Architecture

```mermaid
flowchart LR
    U["👤 User<br/>(React Dashboard or CLI)"] -->|"Task / Stop"| S["server.py<br/>HTTP + SSE Backend"]
    S <-->|"Persist Chats"| H[("chat_history.json")]
    S -->|"task, on_event, stop_event"| A["llm_.py<br/>Vision Agent Loop"]
    A -->|"Full Screen Capture"| G["Capture + 0–1000<br/>Coordinate Grid"]
    G -->|"Image + Prompt + History"| R["routers.py<br/>6-Provider LLM Router"]
    R -->|"Structured JSON Plan"| A
    A -->|"Resolved Desktop (x, y)"| T["tools.py<br/>Win32 Input & Paint Tool"]
    T -->|"Executes on Windows"| OS["🖥️ Windows Desktop"]
    OS -.->|"Next Cycle Frame"| G
    A -.->|"Live Cycle Events"| S
    S -.->|"SSE Stream"| U
```

### 2. Autonomous Cycle & Verification Sequence

```mermaid
sequenceDiagram
    actor User
    participant UI as React Frontend
    participant API as server.py (SSE)
    participant Agent as llm_.py
    participant VLM as Vision LLM (routers.py)
    participant Win as tools.py (Win32)

    User->>UI: Send task prompt
    UI->>API: POST /api/conversations/:id/messages
    API-->>UI: runId + SSE event stream opened
    loop Up to max_cycles
        Agent->>Agent: Capture physical screen + draw 0–1000 grid
        Agent->>Agent: Check action_history for loops
        Agent->>VLM: Screenshot + task + history + rules
        VLM-->>Agent: JSON {status, reason, actions, completed, verification_evidence}
        API-->>UI: Stream plan & reasoning live
        alt completed == true & actions == [] & verification_evidence present
            Agent-->>API: Completed & verified
            API-->>UI: Show verified badge
        else actions is empty (page loading)
            Agent->>Agent: Sleep 2s & re-capture next cycle
        else actions returned
            Agent->>Win: Resolve coords & execute (click / type / paste / paint_tool / scroll)
            Win-->>Agent: Executed result or recoverable error
            API-->>UI: Stream action tags & coordinates
        end
    end
```

### 3. Coordinate Conversion Pipeline

```mermaid
flowchart LR
    A["Physical Screen<br/>e.g. 1920 × 1080"] --> B["Capture & Optional Resize<br/>(1280×720 for Ollama;<br/>full res for Gemini)"]
    B --> C["Overlay 0–1000<br/>Cyan Ruler Grid"]
    C --> D["VLM Outputs<br/>bbox: [L, T, R, B]<br/>coord_space: normalized"]
    D --> E["Center Calculation<br/>cx = (L + R) / 2<br/>cy = (T + B) / 2"]
    E --> F["Scale to Desktop<br/>x = round(cx / 1000 × W)<br/>y = round(cy / 1000 × H)"]
    F --> G["Clamp to Bounds<br/>0 ≤ x < W, 0 ≤ y < H"]
    G --> H["Win32 Action<br/>click / drag / paint_tool"]
```

### 4. Human-Like App & State Decision Flow

```mermaid
flowchart TD
    Start["Task requests an app<br/>(e.g., Chrome, WhatsApp, Paint)"] --> TB{"Taskbar visible<br/>in screenshot?"}
    TB -- "No (auto-hidden)" --> Reveal["move_cursor to bottom edge<br/>[450, 995, 550, 1000]"]
    Reveal --> CheckTB{"App icon on<br/>taskbar?"}
    TB -- "Yes" --> CheckTB
    CheckTB -- "Yes (open / minimized / pinned)" --> ClickTB["Click taskbar icon directly"]
    CheckTB -- "No" --> WinKey["Press Win key & search app name"]
    WinKey --> Installed{"Installed?"}
    Installed -- "Yes" --> Launch["Open installed app"]
    Installed -- "No" --> Store["Open Microsoft Store & search"]
    Store --> OnStore{"Available on<br/>Microsoft Store?"}
    OnStore -- "Yes" --> Install["Install from Microsoft Store ONLY"]
    OnStore -- "No" --> Chrome["Open Google Chrome →<br/>Official website"]
```

---

## ✨ Key Features

| Capability | Description |
| :--- | :--- |
| 🎯 **DPI-Aware Full-Screen Vision** | Captures true physical resolution (`1920×1080`, etc.) with per-monitor DPI awareness and overlays a subtle `0–1000` ruler grid on the image sent to the VLM. |
| 🧠 **Human-Like Reasoning** | Always checks existing state first—reveals the auto-hidden Windows taskbar before launching apps, checks paired/connected Bluetooth devices before adding new ones, and takes the shortest path. |
| 🔀 **6-Provider LLM Router** | Switch between **Gemini**, **Ollama (local)**, **Groq**, **OpenAI**, **Hugging Face**, and **OpenRouter** in `routers.py` or live in the React header. |
| 🎨 **Native `paint_tool` (SendInput)** | Single unified drawing tool in `tools.py` using real `SendInput` `MOUSEEVENTF_MOVE \| MOUSEEVENTF_ABSOLUTE` events with **quick first tap → short gap → press-hold-drag** interpolation for reliable strokes in MS Paint and canvases. |
| 📧 **Accurate Gmail & Email Entry** | Spaced keydown/keyup `SendInput` timing (`0.035s`), clipboard paste for exact email addresses, and mandatory verification of **To**, **Subject**, and **Body** before clicking Send. |
| 💻 **Paste-Only Code Editors** | Prevents staircase indentation errors by forbidding `type_text` for code and supporting `copy_to_clipboard` → `Alt+Space` → hover & click **Paste** on restricted portals. |
| 🔁 **Loop Detection & Auto-Retry** | Catches repeated and drifting clicks (`tol=60px`) over recent cycles, injects a `LOOP_WARNING` to force a new strategy, and tolerates transient empty/malformed local-model JSON. |
| 🛡️ **Strict Completion Gate** | Never marks a task complete in the same step as an action—requires a fresh screenshot with explicit `verification_evidence`. |
| 💬 **ChatGPT-Style React Frontend** | Persistent chat history (`chat_history.json`), search, rename/delete, date grouping, expandable cycle traces, provider/model switcher, **Live Screen** auto-refresh drawer, and instant **Stop**. |

---

## 🧩 How Each Module Works

| File | Responsibility |
| :--- | :--- |
| **`llm_.py`** | Core autonomous agent loop: captures screen + draws `0–1000` grid, injects `ENHANCE_SYSTEM_PROMPT`, resolves `normalized` / `screenshot` / `screen` coordinates, detects action loops, enforces completion verification, guards code-editor rules, and emits live events via `on_event`. |
| **`routers.py`** | Unified multi-provider client supporting `gemini` (`google-genai`), `ollama` (local OpenAI-compatible with `think: false` & `60s` timeout), `groq`, `openai`, `hf` (`huggingface_hub`), and `openrouter`. Includes markdown-fence stripping, reasoning fallback, and JSON object extraction. |
| **`tools.py`** | DPI-aware Win32 input layer: `click`, `left_click`, `right_click`, `move_cursor`, `drag` (`SendInput`), `paint_tool` (double-tap-and-drag interpolated `SendInput`), `scroll`, `type_text`, `set_clipboard_text`, `paste_text`, `press_key`, `press_keys`, `long_press_key`, and `get_screen_size`. |
| **`server.py`** | Zero-dependency `ThreadingHTTPServer` backend (`127.0.0.1:8000`) providing REST CRUD for `chat_history.json`, Server-Sent Events (`/api/runs/:id/events`) for live execution streaming, run cancellation (`/api/runs/:id/stop`), provider discovery, and live `/api/screenshot` serving. |
| **`frontend/`** | React 18 + Vite 5 dashboard featuring a collapsible searchable history sidebar (`Sidebar.jsx`), expandable cycle trace cards (`MessageBubble.jsx`), auto-refreshing screenshot drawer (`ScreenPreview.jsx`), and a modern dark glassmorphic theme (`index.css`). |
| **`extract_ui.py`** | Optional `pywinauto` UI Automation inspector for extracting visible native Windows controls, automation IDs, and bounding rectangles from the foreground window. |

---

## 🔌 Supported LLM Providers

| Provider | Key in `routers.py` | Default Model | Environment Variable |
| :--- | :--- | :--- | :--- |
| **Google Gemini** | `gemini` | `gemini-3.1-flash-lite` | `GEMINI_API_KEY` / `gemini_api_key` |
| **Ollama (Local)** | `ollama` | `qwen3.5:4b` | None (`http://localhost:11434/v1`) |
| **Groq** | `groq` | `qwen/qwen3.8-27b` | `GROQ_API_KEY` |
| **OpenAI** | `openai` | `gpt-4o-mini` | `OPENAI_API_KEY` |
| **Hugging Face** | `hf` | `nvidia/nemotron-3-ultra:free` | `HF_TOKEN` / `hugging_face` |
| **OpenRouter** | `openrouter` | `nvidia/nemotron-3-ultra:free` | `OPENROUTER_API_KEY` |

---

## 🚀 Quick Start

### 1. Configure `.env`

Create a `.env` file in the project root with whichever provider key(s) you use:

```env
GEMINI_API_KEY=your_gemini_key
GROQ_API_KEY=your_groq_key
OPENAI_API_KEY=your_openai_key
HF_TOKEN=your_hf_token
OPENROUTER_API_KEY=your_openrouter_key
```

### 2. Run the React Frontend + Backend API

**Terminal 1 — Start the Python backend (`http://127.0.0.1:8000`):**

```powershell
.\venv\Scripts\python.exe server.py
```

**Terminal 2 — Start the React dashboard (`http://localhost:5173`):**

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser and start commanding JARVIS.

### 3. Or Run Standalone in CLI

```powershell
.\venv\Scripts\python.exe llm_.py
```

---

## 🚀 Installation Guide

Choose your operating system below. Both installers create an isolated Python environment, preserve your saved `.livin_data/` keys on updates/reinstalls, and add the `livin` command to your `PATH`.

<table>
<tr>
<th width="50%">🪟 Windows (PowerShell)</th>
<th width="50%">🐧 Linux (Bash)</th>
</tr>
<tr>
<td>

**One-command install (no cloning required):**
```powershell
irm https://raw.githubusercontent.com/RitikM-AiDev/Livin/main/install.ps1 | iex
```

**Launch:** Restart PowerShell and run:
```powershell
livin
```

</td>
<td>

**One-command install (no cloning required):**
```bash
curl -fsSL https://raw.githubusercontent.com/RitikM-AiDev/Livin/main/backend_linux/install.sh | bash
```

**Add to `PATH` and launch:**
```bash
export PATH="$HOME/.local/bin:$PATH"
livin
```

**Recommended Linux packages (Ubuntu/Debian):**
```bash
sudo apt install -y ydotool xauth python3-tk scrot wl-clipboard xclip
```

</td>
</tr>
</table>

> [!TIP]
> On **Ubuntu GNOME Wayland**, Livin automatically runs `backend_linux/display_fix.py` at startup to configure XWayland display access. If GNOME shows a screen-sharing or remote-control permission prompt, click **Allow**.

---

## 🧭 First-Time Setup Guide

When you run `livin` for the first time, the interactive terminal UI (`interface.py`) walks you through onboarding step by step:

```mermaid
flowchart LR
    A["1. Screen Recording\nPermission (yes/no)"] --> B["2. Mouse & Keyboard\nControl Permission (yes/no)"]
    B --> C["3. Telegram Bot\nToken & URL"]
    C --> D["4. Choose LLM Provider\n& Paste API Key"]
    D --> E["5. Auto-Start server.py\nhttp://127.0.0.1:47321"]
    E --> F["Ready! Run tasks in\nterminal or /teleConnect"]
```

All permissions are saved locally as evidence in **`.livin_data/screen_permission.json`**, and all API keys + Telegram config are stored in **`.livin_data/config.json`**. If any required item is ever removed, Livin automatically re-prompts only for the missing step.

### 🤖 Creating Your Telegram Bot (`@BotFather`)

1. Open Telegram and search for **[@BotFather](https://t.me/BotFather)**.
2. Send `/newbot`.
3. Enter a display name (e.g., `Livin`).
4. Enter a unique username ending in `bot` (e.g., `LivinAssistantBot`).
5. Copy **both**:
   - The **Bot API Token** (e.g., `123456789:ABCdef...`)
   - The **Bot Connection URL** (e.g., `https://t.me/LivinAssistantBot`)
6. Paste them when prompted in the Livin terminal (token input is hidden).

> 📺 **Reference Video:** [How to Create a Telegram Bot with BotFather](https://www.youtube.com/watch?v=DRilJ2Xj_9U)

> [!NOTE]
> The Telegram bot stays **OFF by default** when `livin` starts. Run **`/teleConnect`** inside the terminal anytime you want to start listening for Telegram messages. Incoming Telegram messages and completion replies appear in **both** Telegram and the terminal.

---

## 🔑 Supported API Keys

During initial setup, choose **one** LLM provider key. You can add or update any key later using **`/apikeys`**:

| # | Key ID | Provider | Required? |
| :-: | :--- | :--- | :-: |
| 1 | `gemini` | Google Gemini | Pick 1 LLM |
| 2 | `groq` | Groq | Pick 1 LLM |
| 3 | `grok` | xAI Grok | Pick 1 LLM |
| 4 | `openai` | OpenAI | Pick 1 LLM |
| 5 | `claude` | Anthropic Claude | Pick 1 LLM |
| 6 | `openrouter` | OpenRouter | Pick 1 LLM |
| 7 | `serper` | Serper.dev (Web Search) | **Optional** |

---

## ⌨️ Terminal Slash Commands

Type `/` inside `livin` to open the interactive command menu:

| Command | Action |
| :--- | :--- |
| `/help` | Show all available commands |
| `/apikeys` | Add or update any LLM key or optional Serper.dev key |
| `/teleConnect` | Start and connect the Telegram bot server |
| `/pair` | Update saved Telegram bot URL & token |
| `/status` | Check permissions, Telegram state, server health & saved keys |
| `/stop` | Cancel & stop **all** current and previous running tasks |
| `/new` | Clear the terminal screen & start a fresh conversation |
| `/exit` | Quit Livin and cleanly stop `server.py` (and Telegram bot) |

---

## 🗑️ Uninstall & Reinstall

<details>
<summary><b>Windows (PowerShell)</b></summary>

**Stop any running Livin server:**
```powershell
Get-NetTCPConnection -LocalPort 8000,47321 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
```

**Uninstall (keep API keys, Telegram config & permissions):**
```powershell
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\Livin\backend", "$env:LOCALAPPDATA\Livin\bin" -ErrorAction SilentlyContinue
```

**Full wipe (removes everything including `.livin_data/`):**
```powershell
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\Livin" -ErrorAction SilentlyContinue
$bin = "$env:LOCALAPPDATA\Livin\bin"
$p = [Environment]::GetEnvironmentVariable("Path", "User")
$newP = (($p -split ';') | Where-Object { $_ -and $_ -ne $bin }) -join ';'
[Environment]::SetEnvironmentVariable("Path", $newP, "User")
```

</details>

<details>
<summary><b>Linux (Bash)</b></summary>

**Uninstall (keep API keys, Telegram config & permissions):**
```bash
rm -rf "$HOME/.local/share/livin/backend" "$HOME/.local/share/livin/backend_linux" "$HOME/.local/share/livin/.venv" "$HOME/.local/bin/livin"
```

**Full wipe (removes everything including `.livin_data/`):**
```bash
rm -rf "$HOME/.local/share/livin" "$HOME/.local/bin/livin"
```

</details>

---

## 📁 Project Structure

```text
Livin/
├── assets/
│   └── jarvis-banner.svg          # Animated HUD & arc-reactor banner
├── backend/                       # Windows backend
│   ├── interface.py               # Textual TUI + onboarding + live SSE view
│   ├── server.py                  # HTTP/SSE API server (default port 47321)
│   ├── llm_.py                    # Vision agent loop, grounding & safety rules
│   ├── routers.py                 # Multi-LLM provider router
│   ├── setup_store.py             # Local API key, Telegram & permission storage
│   ├── tools.py                   # Win32 GDI capture, SendInput mouse/keyboard
│   ├── install.bat                # Windows local installer
│   ├── telegram/telegram_bot.py   # On-demand Telegram bot (/teleConnect)
│   └── ui_extractor/              # Windows UIA element extractor
├── backend_linux/                 # Linux backend
│   ├── display_fix.py             # Auto XWayland display auth fix (GNOME Wayland)
│   ├── interface.py               # Textual TUI (Linux)
│   ├── server.py                  # HTTP/SSE API server (default port 47321)
│   ├── llm_.py                    # Vision agent loop (Linux UI-only + Ctrl+T/C/V)
│   ├── tools.py                   # PyAutoGUI + ydotool mouse/screenshot tools
│   ├── install.sh                 # Linux installer
│   ├── telegram/telegram_bot.py   # On-demand Telegram bot (/teleConnect)
│   └── ui_extractor/              # Linux AT-SPI2 element extractor
├── install.ps1                    # Windows one-command GitHub installer
└── README.md
```

---

## 🛠️ Built-In Agent Actions

```text
click(x, y, button)          double_click(x, y)          left_click(x, y)
right_click(x, y)            move_cursor(x, y)           drag(start_x, ..., end_y)
paint_tool(points=[...])     scroll(direction, amount)   type_text(text)
paste_text(text, replace)    copy_to_clipboard(text)     press_key(key)
press_keys(keys)             long_press_key(key, dur)    reveal_taskbar()
maximize_active_window()     screenshot(region, ...)     record_screen(...)
stop_recording()             serper_search(query)        write_file(path, content)
wait(seconds)
```

---

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:06b6d4,50:6366f1,100:a855f7&height=110&section=footer" width="100%" alt="footer wave" />

**Made with ⚡ precision for Windows & Linux desktop automation.**

</div>

