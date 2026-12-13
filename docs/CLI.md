# CLI reference

The CLI is exposed as `kalimind` and as `python -m kalimind`.

```
kalimind [--no-banner] [--json] COMMAND [options]
```

| Command | Purpose |
| --- | --- |
| `version` | Print version and environment metadata |
| `status` | Show OS, registry, memory, inference and policy status |
| `doctor` | Run read-only diagnostics; exits with a warning when optional backends are absent |
| `plan TEXT` | Print a proposed plan without executing it |
| `ask TEXT` | Explain a request and print the proposed plan |
| `run TEXT` | Execute a plan; `--dry-run` skips execution, `--yes` auto-approves low-risk steps |
| `chat` | Interactive conversation; slash commands include `/help`, `/status`, `/tools`, `/models`, `/memory`, `/audit`, `/exit` |
| `tui` | Launch the optional Textual interface |
| `tools list\|info` | Inspect the registry; `info` accepts aliases such as `apt-get` |
| `models list\|select\|info\|benchmark` | Manage local models |
| `memory list\|search\|stats\|export\|delete\|clear` | Inspect or manage local memory |
| `history` | Show recent task reports |
| `audit` | Show recent audit events |
| `config get\|set\|path` | Read or update configuration |

`--json` is available on subcommands that emit structured data. Exit codes are
`0` for success and `1` for runtime failure; usage errors return `2`.
