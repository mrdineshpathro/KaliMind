#!/usr/bin/env bash
# Install KaliMind AI on Kali Linux.
#
# The installer never runs as root, never stores a sudo password and never
# performs privileged system changes. Package installation stays inside the
# user's environment (a virtual environment or pipx).
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${HOME}/.local"
INSTALL_METHOD="venv"
EXTRAS=""
DRY_RUN=0
ASSUME_YES=0
OS_RELEASE="${KALIMIND_OS_RELEASE_PATH:-/etc/os-release}"

usage() {
    cat <<'USAGE'
Usage: install.sh [options]

Options:
  --prefix DIR          Install scripts under DIR/bin (default: ~/.local)
  --method venv|pipx    Installation method (default: venv)
  --extras LIST         Optional extras, e.g. "config,ui,tui" (default: none)
  --dry-run             Show what would happen without changing anything
  --yes                 Do not prompt for confirmation
  -h, --help            Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix) PREFIX="$2"; shift 2 ;;
        --method) INSTALL_METHOD="$2"; shift 2 ;;
        --extras) EXTRAS="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        --yes) ASSUME_YES=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ${EUID:-$(id -u)} -eq 0 ]]; then
    echo "Refusing to run the installer as root. Run it as your normal user." >&2
    exit 1
fi

if [[ ! -f "$OS_RELEASE" ]]; then
    echo "Cannot detect the operating system: ${OS_RELEASE} is missing." >&2
    exit 1
fi

# shellcheck disable=SC1091
source "$OS_RELEASE"
if [[ "${ID:-}" != "kali" && "${ID_LIKE:-}" != *"kali"* ]]; then
    echo "KaliMind AI targets Kali Linux (detected ID=${ID:-unknown}). Refusing to install." >&2
    exit 1
fi

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python 3.9+ is required." >&2
    exit 1
fi

PYTHON_VERSION="$("$PYTHON" -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')"
if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
    echo "Python 3.9 or newer is required (found ${PYTHON_VERSION})." >&2
    exit 1
fi

VENV_DIR="${HOME}/.local/share/kalimind/venv"
BIN_DIR="$PREFIX/bin"
TARGET="${BIN_DIR}/kalimind"

echo "KaliMind AI installer"
echo "  Python:       ${PYTHON} (${PYTHON_VERSION})"
echo "  Install:      ${INSTALL_METHOD}"
echo "  Prefix:       ${PREFIX}"
echo "  Virtualenv:   ${VENV_DIR}"

if [[ $DRY_RUN -eq 1 ]]; then
    echo "[dry-run] Would create ${VENV_DIR} and install the checked-out KaliMind project${EXTRAS:+"[${EXTRAS}]"}"
    echo "[dry-run] Would create ${TARGET}"
    exit 0
fi

if [[ $ASSUME_YES -ne 1 ]]; then
    read -r -p "Proceed? [y/N] " answer
    [[ "${answer:-}" =~ ^[Yy]$ ]] || { echo "Installation cancelled."; exit 1; }
fi

mkdir -p "$PREFIX" "$HOME/.local/share/kalimind"
if [[ ! -d "$VENV_DIR" ]]; then
    "$PYTHON" -m venv "$VENV_DIR"
fi

PIP="${VENV_DIR}/bin/pip"
"$PIP" install --upgrade pip >/dev/null
if [[ -n "$EXTRAS" ]]; then
    "$PIP" install --upgrade "${PROJECT_DIR}[${EXTRAS}]"
else
    "$PIP" install --upgrade "$PROJECT_DIR"
fi

mkdir -p "$BIN_DIR"
cat > "$TARGET" <<'WRAPPER'
#!/usr/bin/env bash
exec "$HOME/.local/share/kalimind/venv/bin/python" -m kalimind "$@"
WRAPPER
chmod +x "$TARGET"

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
    echo
    echo "Add this to your shell profile:"
    echo "  export PATH=\"${BIN_DIR}:\$PATH\""
fi

echo
echo "KaliMind AI installed. Run: kalimind version"
