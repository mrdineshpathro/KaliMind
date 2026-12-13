# Command reference

KaliMind AI is invoked as either `kalimind` or `python -m kalimind`. The CLI is
built with `argparse`; every command prints human-readable output by default and
emits JSON when `--json` is supplied.

```text
kalimind [global options] COMMAND [command options]
```

Global options must appear before the subcommand:

| Option | Effect |
|---|---|
| `--config PATH` | Load YAML or JSON configuration from `PATH` instead of the default file |
| `--no-banner` | Suppress the startup banner |
| `--json` | Emit machine-readable JSON where the command supports it |
| `--mode MODE` | Override the execution mode for this invocation |
| `--model NAME` | Override the active model name |
| `--theme NAME` | Select a terminal colour theme |
| `--yes` | Approve `LOW` and `MEDIUM` risk operations without prompting |
| `--allow-high` | With `--yes`, also approve `HIGH` risk operations |
| `--dry-run` | Plan and report without spawning commands |
| `--debug` | Enable verbose diagnostics |
| `-v`, `--verbose` | Increase verbosity (repeatable) |
| `--version` | Print the version and exit |
| `-h`, `--help` | Show argparse help |

`--yes` does **not** approve `HIGH` risk operations by itself. High-risk actions
still require an explicit prompt unless `--allow-high` is also supplied. A
command’s risk classification comes from the deterministic policy engine and
cannot be widened by model text.

### Exit codes

| Code | Meaning |
|---:|---|
| `0` | Success |
| `1` | Runtime or configuration failure |
| `2` | Invalid command usage for a subcommand |
| `3` | Unsupported host, or refusal to run as root |

## 🧭 Execution modes

The `--mode` flag accepts the same values as `ExecutionMode`:

| Mode | Behavior |
|---|---|
| `chat` | Explanation only; no commands are executed |
| `suggest` | Suggests commands with explanations; no execution |
| `plan` | Displays the proposed workflow without executing it |
| `interactive` | Executes read-only diagnostics; state-changing steps require approval |
| `auto` | Executes bounded low-risk work; changes still require approval |
| `offline` | Disables network operations |
| `safe` | Read-only operations only |
| `debug` | Verbose diagnostics; the same safety rules apply |

`plan`, `ask` and `chat` default to non-executing modes. `run` defaults to
`interactive`.

## 🚀 One-shot commands

### `version`

```bash
kalimind version
kalimind --json version
```

Prints the name, version, build date, author, repository, Python version and
platform. `--json` emits the same fields as a JSON object.

### `status`

```bash
kalimind status
kalimind status --json
```

Reports operating system, kernel, architecture, CPU, RAM, GPU, active model,
execution mode, network reachability, memory-database availability, registry
size and recent task count. `tool_registry` includes adapters; the separate
`documentation_only_tools` field counts discovered executables that are not
executable adapters.

### `doctor`

```bash
kalimind doctor
kalimind --json doctor
```

Runs read-only diagnostics for Python, disk space, memory, GPU, Ollama,
llama.cpp, Docker, Git identity, sudo availability and the SQLite memory
database. Optional backends that are absent produce `INFO` or `WARN`; the overall
status is `WARN` when any warning is present. `doctor` is allowed to run on
non-Kali hosts for diagnostic purposes.

### `benchmark`

```bash
kalimind benchmark
kalimind benchmark --model llama3:8b --json
```

Benchmarks the selected or named local model. If no model backend is reachable,
it reports the failure and runs a clearly labelled synthetic CPU micro-benchmark;
that result is not model performance. Measured results are written to the local
benchmark history and include a note that results depend on hardware, model and
load.

## 🧰 Tool registry

```bash
kalimind tools list
kalimind tools list --category network
kalimind tools list --installed
kalimind tools search "firewall"
kalimind tools info apt-get
kalimind tools refresh
```

| Subcommand | Details |
|---|---|
| `list` | Lists registered tools with category, status (`adapter` or `documentation-only`) and version. `--category` filters; `--installed` keeps only tools whose executable is currently available. |
| `search QUERY` | Searches tool names, aliases and descriptions. |
| `info TOOL` | Shows every action, its risk level, whether it requires sudo, its argument schema and any documentation source. `TOOL` may be an alias such as `apt-get` or `docker`. |
| `refresh` | Rebuilds the registry from PATH/package metadata, replaces the registry and agent, and reports the old and new entry counts. |

Discovery is read-only. A discovered executable is registered as
`documentation-only`; it is never executed merely because it was found. Execution
requires an adapter with an explicit action contract.

## 🤖 Models

```bash
kalimind models list
kalimind models --json list
kalimind models select
kalimind models select llama3:8b
kalimind models info llama3:8b
kalimind models benchmark llama3:8b
kalimind models benchmark llama3:8b --json
```

- `list` shows models discovered from local backends, including size, family,
  quantization and whether each is currently selected.
- `select [MODEL]` persists the choice to the configuration file; the current
  session is unchanged. When `MODEL` is omitted, the discovered runnable models
  are listed and a numbered choice is requested. The prompt fails closed: if
  stdin is closed or the prompt is interrupted, nothing is changed and the
  command exits with status 1. Explicit model names still require at least one
  discovered model.
- `info` queries available backends for model metadata such as family and
  context length.
- `benchmark` measures generation throughput locally. Results are hardware- and
  load-dependent and are not cross-machine comparisons.

Non-runnable GGUF files discovered on disk are listed as documentation-only; they
are not selected for generation unless a server or reviewed loader makes them
runnable.

## ⬆️ Updates

```bash
kalimind update --check
kalimind update
kalimind --yes update
kalimind update --json --check
```

- `update` queries the latest GitHub release for
  `mrdineshpathro/KaliMind` and compares its tag with the installed version.
- When the installed version is current, it prints `up to date` and exits `0`.
- When a newer release exists, it prints both versions, the release date and the
  first lines of the release notes, then asks `Update now? [y/N]`. Declining
  exits `0` and changes nothing.
- On approval, KaliMind downloads the tagged source archive and runs
  `pip install --upgrade --no-deps --no-input` in the active interpreter. It
  does not use sudo, does not edit configuration or memory, and does not
  install new dependency versions.
- `--check` reports the comparison without prompting or installing.
- `--json` emits `current_version`, `latest_version`, `update_available`,
  `release_url`, `published_at`, `notes` and `error`. In JSON mode the command
  does not prompt unless `--yes` is also supplied; the `updated` field reports
  whether installation succeeded.
- `--yes` skips the confirmation. It works both as `kalimind --yes update` and
  as `kalimind update --yes`.
- Network failures, API rate limits, malformed release metadata and failed
  pip invocations exit `1` without changing the installation. A release check is
  not performed silently by unrelated commands.

The updater relies on HTTPS and the GitHub release metadata. It does not verify
detached signatures or checksums, and installing a source archive executes that
release's build tooling; review the release notes before approving.

## 🧠 Memory

```bash
kalimind memory list
kalimind memory search "DNS resolver"
kalimind memory stats
kalimind memory export memories.json
kalimind memory delete mem-000123
kalimind memory clear
```

| Subcommand | Details |
|---|---|
| `list` | Lists stored records with ID, category, confidence and title; `--limit` controls the number shown (default 20). |
| `search QUERY` | Retrieves relevant records and prints the formatted retrieval context; `--limit` controls retrieval depth (default 10). |
| `stats` | Reports total entries, per-category counts and feedback-entry count. |
| `export DESTINATION` | Writes a JSON export of memory records. |
| `delete MEMORY_ID` | Deletes one record; accepts either the numeric database ID or a `mem-...` identifier and returns an error if it does not exist. |
| `clear` | Deletes all records after an interactive confirmation. |

Memory is local-only. Content is sanitized and redacted before persistence; a
stored command is historical data and is not trusted for execution.

## 🕓 History and audit

```bash
kalimind history --limit 10
kalimind history --json
kalimind audit --limit 10
kalimind audit --json
```

`history` lists recent task records with task ID, status, objective, mode,
timestamp and step details. `audit` prints recent structured audit events with
timestamp, event name and a bounded JSON summary of remaining fields. Audit
logging is best-effort and append-only by convention; it is not a
cryptographically tamper-proof ledger.

## ⚙️ Configuration

```bash
kalimind config path
kalimind config show
kalimind config set inference.model qwen3:8b
kalimind config set execution.max_task_steps 8
```

- `path` prints the active configuration file path.
- `show` prints the effective configuration as JSON.
- `set KEY VALUE` parses `VALUE` as JSON when possible (so `true`, `8`, `0.5` and
  quoted strings work), validates the resulting configuration, and writes it back
  to the same file. Invalid or forbidden settings are rejected.

Security-sensitive settings such as `execution.shell`,
`execution.allow_arbitrary_shell`, `security.disable_policy`,
`security.allow_prompt_injection` and `privacy.telemetry_enabled` are forbidden
and cannot be enabled through configuration.

## 🧭 Planning and execution

### `plan`

```bash
kalimind plan "check my NVIDIA GPU"
kalimind plan "install nmap" --mode plan
kalimind --json plan "why is my internet down?"
```

`plan` uses non-executing planning mode by default. It prints each numbered step,
its risk level, the command that would be run (or `(no command)` for explanatory
steps) and any verification description. `--mode` can override the mode, but
planning output remains non-executing unless the selected mode explicitly
executes commands.

### `ask`

```bash
kalimind ask "what is using port 80?"
kalimind ask "why is my disk full?" --mode plan
```

`ask` defaults to `chat` mode: it explains the request and returns a proposed
plan without executing it. `--mode plan` produces the same planning view without
execution.

`--stream` prints the local model's explanation incrementally, token by token,
as chunks arrive from the backend. The deterministic plan block is still printed
after the explanation. Without `--stream`, the explanation is buffered and
printed once complete.

### `run`

```bash
kalimind run "check disk usage"
kalimind run "install nmap"
kalimind run "check my GPU" --dry-run
kalimind run "restart nginx" --yes
kalimind run "restart nginx" --yes --allow-high
```

`run` defaults to `interactive` mode. Each step is shown with its status and exit
code; state-changing steps invoke the approval prompt. `--dry-run` produces a
report with `verified=False` for postcondition probes and never spawns a process.
`--yes` auto-approves `LOW` and `MEDIUM` steps; `--allow-high` additionally
auto-approves `HIGH` steps. High-risk operations are never approved implicitly by
model output.

### `chat`

```bash
kalimind chat
kalimind chat --mode plan
kalimind chat --dry-run
```

Starts an interactive `kalimind>` prompt. Local model explanations stream
incrementally as they arrive; the deterministic plan block follows once the
explanation completes. Slash commands control the session:

| Slash command | Effect |
|---|---|
| `/help` | List available slash commands |
| `/clear` | Clear the terminal display |
| `/status` | Show system status |
| `/model [name]` | Show the active model or select a new one |
| `/models` | List discovered models |
| `/memory` | Show memory statistics |
| `/tools` | List registered tools |
| `/history` | Show recent tasks |
| `/config` | Show key configuration values |
| `/mode MODE` | Change the execution mode for subsequent requests |
| `/plan` | Make the next request plan-only |
| `/stop` | Request cancellation of the current bounded step |
| `/debug` | Toggle debug output |
| `/doctor` | Run diagnostics |
| `/audit` | Show recent audit events |
| `/exit`, `/quit`, `/q` | Leave the session |

Natural-language messages in `chat` use the selected mode. In `interactive`
mode, state-changing steps still request approval.

## 🖥️ TUI

```bash
kalimind tui
```

Launches the optional Textual interface. Textual is not installed by default;
when it is absent, the command exits with a clear message explaining that the
`tui` extra is required. The TUI provides chat, system, tools, models, memory and
audit screens plus keyboard shortcuts.

## 📄 JSON output

`--json` is available on commands that produce structured data. Placement
depends on the parser: global commands use `kalimind --json doctor` or
`kalimind --json version`; parent subcommands use `kalimind tools --json list`,
`kalimind models --json list` and `kalimind memory --json stats`; leaf
subcommands accept it directly, for example `kalimind status --json`,
`kalimind benchmark --json`, `kalimind history --json` and
`kalimind audit --json`. JSON output is emitted as a single indented object or
array and is suitable for scripts; it never includes credentials because
redaction is applied before persistence and display.

## 🧯 Safety notes

- Planning and explanation modes never execute commands.
- Execution is always argument-vector based; shell operators are rejected.
- Model-generated text cannot change a command’s risk level or grant approval.
- `HIGH` risk operations require explicit approval unless `--allow-high` is
  combined with `--yes`.
- `--dry-run` is the safest way to inspect a plan; it reports probe results as
  unverified rather than claiming success.
