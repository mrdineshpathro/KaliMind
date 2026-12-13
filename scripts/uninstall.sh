#!/usr/bin/env bash
# Remove KaliMind AI from this user's environment.
#
# The uninstaller never invokes sudo, never deletes another user's data and
# keeps the memory database unless --purge-data is supplied.
set -euo pipefail

PURGE_DATA=0
ASSUME_YES=0
DRY_RUN=0

usage() {
    cat <<'USAGE'
Usage: uninstall.sh [options]

Options:
  --purge-data   Also delete ~/.local/share/kalimind (memory, models, plugins)
  --yes          Do not prompt for confirmation
  --dry-run      Show what would be removed without changing anything
  -h, --help     Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --purge-data) PURGE_DATA=1; shift ;;
        --yes) ASSUME_YES=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ${EUID:-$(id -u)} -eq 0 ]]; then
    echo "Refusing to run the uninstaller as root." >&2
    exit 1
fi

TARGETS=("${HOME}/.local/bin/kalimind")
VENV_DIR="${HOME}/.local/share/kalimind/venv"

echo "KaliMind AI uninstaller"
echo "  Script: ${TARGETS[0]}"
echo "  Data:   ${HOME}/.local/share/kalimind"

if [[ $DRY_RUN -eq 0 && $ASSUME_YES -ne 1 ]]; then
    read -r -p "Proceed? [y/N] " answer
    [[ "${answer:-}" =~ ^[Yy]$ ]] || { echo "Uninstall cancelled."; exit 1; }
fi

for target in "${TARGETS[@]}"; do
    if [[ -e "$target" || -L "$target" ]]; then
        if [[ $DRY_RUN -eq 1 ]]; then
            echo "[dry-run] Would remove ${target}"
        else
            rm -f "$target"
            echo "Removed ${target}"
        fi
    else
        echo "Not present: ${target}"
    fi
done

if [[ -d "$VENV_DIR" ]]; then
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "[dry-run] Would remove ${VENV_DIR}"
    else
        rm -rf "$VENV_DIR"
        echo "Removed ${VENV_DIR}"
    fi
fi

if [[ $PURGE_DATA -eq 1 ]]; then
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "[dry-run] Would remove ${HOME}/.local/share/kalimind"
    else
        rm -rf "${HOME}/.local/share/kalimind"
        echo "Removed local data directory."
    fi
else
    echo "Local data kept at ${HOME}/.local/share/kalimind (use --purge-data to remove)."
fi

echo "Done."
