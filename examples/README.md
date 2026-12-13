# Examples

Start with the read-only commands; they never modify the host.

```bash
kalimind plan "check my NVIDIA GPU"
kalimind ask "why is my internet not working?"
kalimind run "show disk usage" --dry-run
kalimind status
kalimind doctor
```

`kalimind run` without `--dry-run` executes approved steps. Review the plan
first; high-risk operations always ask for confirmation. See `docs/CLI.md` for
the full command reference and `docs/SECURITY.md` for the approval model.
