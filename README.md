<p align="center">
  <img src="assets/kalimind-logo.svg" width="150" alt="KaliMind AI logo" />
  <br />
  <strong>KaliMind AI</strong>
  <br />
  <sub>A local-first, offline-capable natural-language terminal agent for Kali Linux.</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Kali%20Linux-black.svg?style=flat-square" alt="Kali Linux" />
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.9+" />
  <img src="https://img.shields.io/badge/Version-0.2.0-blueviolet.svg?style=flat-square" alt="Version 0.2.0" />
  <img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="MIT License" />
  <img src="https://img.shields.io/badge/Local--first-Offline%20capable-2ea44f.svg?style=flat-square" alt="Local-first" />
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat-square" alt="PRs welcome" />
</p>

<p align="center">
  <a href="#quick-start">🚀 Get started</a> ·
  <a href="#how-it-works">🧭 How it works</a> ·
  <a href="#commands">💬 Commands</a> ·
  <a href="#security-model">🛡️ Security</a> ·
  <a href="#tests--verification">✅ Tests</a> ·
  <a href="#documentation">📚 Documentation</a>
</p>

<blockquote align="center">
  <strong>Plan first. Approve every change.</strong><br />
  <sub>Local models · deterministic policy · argv-only execution</sub>
</blockquote>

---

## 🧠 What is KaliMind?

KaliMind turns a plain-language request into a **structured plan**, explains that
plan, and only then executes reviewed, argv-only commands. The language model can
suggest and explain; it cannot grant privileges, change a risk classification or
bypass the deterministic policy engine.

```text
you> why is my internet not working?
KaliMind AI  Request: why is my internet not working?
             Category: network
             Proposed plan:
             1. Collect network summary [LOW] -> system_probe.py network
             2. Inspect DNS configuration [LOW] -> cat /etc/resolv.conf
             3. Resolve a hostname [MEDIUM] -> getent hosts example.com
             ...
```

> 💡 **Plan first, execute later.** `kalimind plan` and `kalimind ask` are
> read-only. `kalimind run` executes one step at a time in interactive mode.

<a id="how-it-works"></a>
## 🧭 How it works

KaliMind separates **understanding**, **planning**, **authorization** and
**execution** so each step can be inspected independently:

1. **Understand** — deterministic intent parsing identifies the request category,
   relevant entities and whether a clarification is needed.
2. **Plan** — the planner builds adapter-driven steps with risk levels and, where
   useful, read-only verification probes.
3. **Authorize** — the policy engine evaluates each step; state-changing and
   privileged actions require explicit approval.
4. **Execute** — approved commands run as argument vectors, never through a shell,
   with timeout, cancellation and output limits.
5. **Verify** — an optional postcondition probe checks the result; dry runs skip
   probes and report `verified=False`.
6. **Remember** — verified outcomes can be stored locally in SQLite memory after
   redaction.

```text
request → intent → plan → policy → argv execution → probe → memory
```

The language model can explain and suggest. It cannot approve a command, widen
its risk level or add a step to a plan.

---

## ✨ At a glance

| | |
|---|---|
| 🧰 **Interfaces** | Argparse CLI (`kalimind ...`) plus an optional Textual TUI (`kalimind tui`) |
| 🗺️ **Planning** | Deterministic, adapter-driven plans with risk levels and verification probes |
| ⚙️ **Execution** | Structured `argv` subprocesses with timeout, cancellation, output limits and audit hooks |
| 🛡️ **Security** | Policy engine, command validator, secret redaction, audit log and password-free sudo broker |
| 🧠 **Memory** | Local SQLite store with lexical/FTS retrieval, confidence feedback and redaction before persistence |
| 🤖 **Inference** | Ollama and llama.cpp backends; no cloud inference unless explicitly configured |
| 📦 **Tools** | 18 built-in adapters plus read-only discovery of installed executables and 31 convenience aliases |

---

## 🧩 What is included

### 🖥️ CLI and TUI
A complete argparse-based command surface (`kalimind version`, `status`, `plan`,
`ask`, `run`, `chat`, `tui`, `tools`, `models`, `memory`, `history`, `audit`,
`config`, `doctor`) and an optional Textual interface. The TUI is an optional
extra; without Textual the CLI still works and the TUI reports a clear
installation message.

### 🗺️ Planner, executor and verifier
Plans are built from adapter actions rather than free-form command strings.
Each step carries a risk level, an optional approval requirement and—where
appropriate—a read-only postcondition probe. The executor enforces timeouts,
cancellation, output truncation and resource limits. Dry runs skip probes and
report `verified=False` instead of claiming success.

### 🛡️ Security layer
A deterministic policy engine decides whether a command may run. A validator
rejects shell metacharacters and control characters. A redactor removes common
token shapes, credential assignments and private-key blocks. An append-only
audit logger records structured events. A sudo broker handles elevation without
ever storing passwords.

### 🧰 Tool registry
Eighteen adapters cover system information, hardware, processes, files,
packages, network, firewall, services, containers, git, defensive security and
Python development. Read-only discovery finds installed executables and registers
them as documentation-only entries; discovery alone never executes anything.
Common executable names are mapped to adapters—for example `apt-get` →
`packages`, `docker` → `containers` and `nvidia-smi` → `hardware`.

### 🧠 Local memory
SQLite-backed memory stores verified outcomes, failure patterns and user notes.
Retrieval combines lexical matching with optional full-text search. Feedback
adjusts confidence and success/failure counters. Secrets are redacted before
anything reaches disk.

### 🤖 Local inference
Ollama and llama.cpp backends provide model discovery, selection, switching and
benchmarking. GGUF files discovered on disk are marked documentation-only until a
server or reviewed loader is configured; KaliMind never downloads arbitrary model
files.

### 📦 Installer
`scripts/install.sh` creates a user-local virtual environment and a
`kalimind` wrapper. `scripts/uninstall.sh` removes the wrapper and environment
without touching other users; local memory is preserved unless `--purge-data` is
explicitly supplied.

---

<a id="quick-start"></a>
## 🚀 Quick start

```bash
git clone https://github.com/mrdineshpathro/KaliMind.git
cd KaliMind
./scripts/install.sh --prefix "$HOME/.local" --extras config,ui
kalimind version
```

Then try a read-only request first:

```bash
kalimind plan "check my NVIDIA GPU"      # explain only
kalimind ask "why is my internet down?"  # explain only
kalimind run "show disk usage" --dry-run # no process spawned
kalimind run "show disk usage"           # interactive approval per step
kalimind tui                             # optional Textual interface
```

`run` executes one step at a time in `interactive` mode. High-risk operations—
package installation, removal, firewall changes and similar state changes—
require explicit approval. Use `--yes` only after reviewing the plan.

<a id="commands"></a>
### 🧾 Command cheat sheet

| Command | Purpose | Key options |
|---|---|---|
| `kalimind version` | Version and environment metadata | `--json` |
| `kalimind status` | OS, CPU/RAM/GPU, model, registry and memory state | `--json` |
| `kalimind doctor` | Read-only diagnostics for optional backends | `--json` |
| `kalimind benchmark` | Measure local model throughput; synthetic CPU fallback | `--model`, `--json` |
| `kalimind update` | Check for a newer release and install it after confirmation | `--check`, `--yes`, `--json` |
| `kalimind plan TEXT` | Print a non-executing plan | `--mode` |
| `kalimind ask TEXT` | Explain a request and show the proposed plan | `--mode` |
| `kalimind run TEXT` | Execute a plan with per-step approval | `--mode`, `--yes`, `--allow-high`, `--dry-run` |
| `kalimind chat` | Interactive session with slash commands | `--mode`, `--yes`, `--dry-run` |
| `kalimind tui` | Optional Textual interface | — |
| `kalimind tools list` | List registry entries | `--category`, `--installed` |
| `kalimind tools search QUERY` | Search names, aliases and descriptions | — |
| `kalimind tools info TOOL` | Show actions, risk, sudo requirement and arguments | Accepts aliases |
| `kalimind tools refresh` | Re-scan PATH and rebuild the registry | — |
| `kalimind models list` | List discovered local models | — |
| `kalimind models select [MODEL]` | Persist a model selection (interactive picker when omitted) | — |
| `kalimind models info MODEL` | Show backend metadata | — |
| `kalimind models benchmark MODEL` | Benchmark a model | `--json` |
| `kalimind memory list` | List stored memories | `--limit` |
| `kalimind memory search QUERY` | Retrieve matching memories | `--limit` |
| `kalimind memory stats` | Counts by category and feedback | — |
| `kalimind memory export FILE` | Export records to JSON | — |
| `kalimind memory delete ID` | Delete one record | — |
| `kalimind memory clear` | Delete all records after confirmation | — |
| `kalimind history` | Recent task reports | `--limit`, `--json` |
| `kalimind audit` | Recent audit events | `--limit`, `--json` |
| `kalimind config path` | Show the active config path | — |
| `kalimind config show` | Print effective configuration | — |
| `kalimind config set KEY VALUE` | Validate and persist one setting | JSON scalar values |

Global flags such as `--yes`, `--allow-high`, `--dry-run`, `--mode`,
`--config`, `--no-banner` and `--json` are placed before the subcommand. See
[`docs/CLI.md`](docs/CLI.md) for full argument details, execution-mode semantics,
slash commands and exit codes.

### ▶️ Examples

Start with read-only commands. The examples below assume a supported Kali host;
a missing optional tool is reported as unavailable rather than guessed at.

**Inspect the environment**

```bash
kalimind version
kalimind --json version
kalimind status
kalimind status --json
kalimind doctor
kalimind --json doctor
```

**Plan before running**

```bash
# Explain a request and print the proposed plan
kalimind plan "check my NVIDIA GPU"

# Same idea for a question rather than a command request
kalimind ask "why is my internet not working?"

# Machine-readable plan
kalimind --json plan "show disk usage"

# Machine-readable explanation (global --json before ask)
kalimind --json ask "what is using port 80?"
```

**Execute with approval gates**

```bash
# See exactly what would run; no process is spawned
kalimind run "show disk usage" --dry-run

# Machine-readable dry-run report
kalimind --json run "show disk usage" --dry-run

# Interactive execution: read-only steps run, changes ask for approval
kalimind run "show disk usage"

# Auto-approve LOW and MEDIUM steps; HIGH steps still prompt
kalimind run "show disk usage" --yes

# Also auto-approve HIGH steps (use only after reviewing the plan)
kalimind run "install nmap" --yes --allow-high
```

`--dry-run` reports postcondition probes as unverified rather than claiming
success. A high-risk command such as `install` is not approved by `--yes` alone.

**Interactive chat**

```bash
kalimind chat
kalimind chat --mode plan
kalimind chat --dry-run
```

Inside `chat`, use `/help` for the full list. Common commands:

```text
/status          show system status
/model           show the active model
/model qwen3:8b  select a model for future sessions
/mode plan       switch subsequent requests to planning mode
/plan            make the next request plan-only
/tools           list registered tools
/memory          show memory statistics
/audit           show recent audit events
/exit            leave the session
```

**Tool registry**

```bash
# List all registry entries
kalimind tools list

# Filter by category or installed availability
kalimind tools list --category network
kalimind tools list --installed

# Search names, aliases and descriptions
kalimind tools search "firewall"

# Inspect an adapter; aliases such as apt-get are accepted
kalimind tools info apt-get
kalimind tools --json info docker

# Re-scan PATH and package metadata
kalimind tools refresh
```

**Updates**

```bash
kalimind update --check        # report whether a newer release exists
kalimind update                # show release notes and ask before installing
kalimind --yes update          # non-interactive update
kalimind update --json --check # machine-readable status
```

**Models**

```bash
kalimind models list
kalimind models --json list
kalimind models select                 # numbered picker of discovered models
kalimind models select llama3:8b       # explicit selection
kalimind models info llama3:8b
kalimind models benchmark llama3:8b
kalimind models benchmark llama3:8b --json
```

**Local memory**

```bash
kalimind memory list
kalimind memory list --limit 10
kalimind memory search "DNS resolver"
kalimind memory search "disk pressure" --limit 5
kalimind memory stats
kalimind memory --json stats
kalimind memory export memories.json
kalimind memory delete mem-000123
kalimind memory clear
```

**History, audit and configuration**

```bash
kalimind history --limit 10
kalimind history --json
kalimind audit --limit 10
kalimind audit --json

kalimind config path
kalimind config show
kalimind config set inference.model qwen3:8b
kalimind config set execution.max_task_steps 8
kalimind config set execution.dry_run true
```

**Optional TUI**

```bash
kalimind tui
```

The TUI requires the optional `textual` dependency. Without it, the CLI remains
fully usable and the TUI reports the missing extra.

---

## 🛡️ Security model

The core guarantees are implemented in code, not prompts:

1. **No unrestricted shell.** Commands run as
   `subprocess.Popen([executable, *arguments])` with `shell=False`. Shell
   metacharacters (`; | & < > $ \``) and control characters are rejected before
   launch.
2. **No AI privilege escalation.** `CommandSpec` has no approval field. Approval
   is a separate executor argument; command metadata cannot widen a risk level or
   mark a command approved.
3. **No privileged-by-default execution.** Sudo operations require explicit
   approval and a separate broker. Passwords are read with `getpass`, used once,
   never stored, and cleared from local buffers.
4. **Protected paths and blocked patterns.** Operations targeting `/`, `/etc`,
   `/usr`, `/boot`, `/dev`, `/proc`, `/sys`, `/root` and destructive patterns
   such as `rm -rf /`, raw-device writes, shutdown commands and fork bombs are
   denied.
5. **Kali-only execution.** The runtime reads `/etc/os-release` and refuses to
   execute commands on unsupported distributions.
6. **Local-first privacy.** Telemetry and external inference default to `false`.
   No data leaves the machine unless the user explicitly configures a remote
   backend.
7. **No root process.** The CLI and agent facade refuse to run as root; the
   installer and uninstaller likewise refuse root invocations.

The full threat model is in [`docs/SECURITY.md`](docs/SECURITY.md). Known
limitations and untested hardware-dependent paths are documented in
[`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md).

---

<a id="tests--verification"></a>
## ✅ Tests & verification

The suite is hermetic: it mocks sudo, Kali release metadata, Ollama and hardware
probes so it can run on ordinary development machines.

```bash
python -m venv /tmp/venv
/tmp/venv/bin/pip install pytest pytest-asyncio PyYAML ruff mypy
/tmp/venv/bin/pytest tests
```

As of **2026-12-13**, the suite contains **127 tests** covering:

- 🧭 policy decisions and approval boundaries
- 🧱 argv-only execution, validation and cancellation
- 🗺️ planning, verification and dry-run behavior
- 🗄️ SQLite memory, feedback and persistence
- 🔐 redaction, audit logging and sudo safety
- 🤖 interactive model selection and release-check/update behavior
- ⚡ token-by-token streaming of local model explanations
- ⚙️ configuration, plugins and inference selection
- 🖥️ TUI smoke tests and end-to-end CLI behavior

The development host used for this run was **Debian 12** without Kali Linux,
Ollama, an NVIDIA GPU or real sudo. Those paths are covered by mocks and are
explicitly listed as unverified in `docs/KNOWN_LIMITATIONS.md`; no hardware or
performance claims are fabricated.

---

## 🗂️ Project layout

```text
kalimind/            Python package: cli, core, security, tools, memory,
                     inference, system, ui, config, plugins, utils
tests/
├── unit/            pure logic: policy, validator, planner, executor, memory
├── security/        regression tests for policy, validation and sudo safety
├── integration/     end-to-end CLI behavior with mocked Kali metadata
└── fixtures/        synthetic os-release file
docs/                architecture, security, CLI, configuration and testing docs
scripts/             user-local installer and uninstaller
assets/              brand logo and static artwork
.github/workflows/   CI quality and security regression gates
examples/            read-only command examples
```

---

<a id="documentation"></a>
## 📚 Documentation

| Guide | Contents |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Request flow, layers and command specification |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Trust boundaries, guarantees and operational cautions |
| [`docs/INSTALL.md`](docs/INSTALL.md) | Installation, development setup and removal |
| [`docs/CLI.md`](docs/CLI.md) | Full command reference |
| [`docs/CONFIG.md`](docs/CONFIG.md) | Safe defaults, validation and forbidden settings |
| [`docs/TESTING.md`](docs/TESTING.md) | Test layout and hermetic test strategy |
| [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md) | Explicitly unverified paths |

---

## 🤝 Contributing

Issues and pull requests are welcome. Before opening a PR, run the quality gates
locally:

```bash
python -m pytest tests --disable-warnings
ruff check .
mypy kalimind --ignore-missing-imports --no-error-summary
```

Keep changes focused, add tests for behavior changes, and update the relevant
documentation when commands or configuration change.

---

## 📄 License

MIT. See [`LICENSE`](LICENSE) and [`pyproject.toml`](pyproject.toml) for package
metadata.
