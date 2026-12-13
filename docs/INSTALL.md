# Installation

## Supported host

Kali Linux with Python 3.9 or newer. The installer checks `/etc/os-release` and
refuses to run as root. For packaging tests, set `KALIMIND_OS_RELEASE_PATH` to a
synthetic Kali release file; this is the same override used by the test suite.

## User-local install

```bash
git clone https://github.com/mrdineshpathro/KaliMind.git
cd KaliMind
./scripts/install.sh --prefix "$HOME/.local" --extras config,ui
```

The script creates a virtual environment at
`~/.local/share/kalimind/venv`, installs the checked-out project into it, and
writes a wrapper at `~/.local/bin/kalimind`. It never asks for a sudo password and never
modifies system Python packages.

Options:

| Option | Meaning |
| --- | --- |
| `--prefix DIR` | Directory for the `kalimind` wrapper |
| `--method venv\|pipx` | Accepted for compatibility; the bundled script uses venv |
| `--extras LIST` | Optional extras such as `config,ui,tui` |
| `--dry-run` | Print the planned actions and exit |
| `--yes` | Skip the confirmation prompt |

## Updating

For a source checkout, update the repository and rerun the installer:

```bash
git pull --ff-only
./scripts/install.sh --prefix "$HOME/.local" --extras config,ui
```

For a pip-installed copy, `kalimind update` checks the latest GitHub release and,
after confirmation, installs the tagged source archive into the active
interpreter. See the Updates section in [CLI.md](CLI.md) for the prompt,
`--check`, `--yes` and `--json` behavior.

## Development install

```bash
python -m venv /tmp/venv
/tmp/venv/bin/pip install -e ".[dev,ui,config]"
/tmp/venv/bin/python -m kalimind version
```

## Uninstall

```bash
./scripts/uninstall.sh            # wrapper + virtual environment
./scripts/uninstall.sh --purge-data   # also delete local memory/models/plugins
```

The uninstaller refuses root and leaves user data in place unless
`--purge-data` is explicit.
