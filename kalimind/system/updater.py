"""Release discovery and safe, user-approved updates.

The updater checks the public GitHub release feed and, when the user approves,
installs the tagged source archive into the interpreter that is running
KaliMind. It never invokes sudo and never modifies files outside the Python
environment.
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from kalimind.version import __version__

GITHUB_REPOSITORY = "mrdineshpathro/KaliMind"
RELEASES_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
REPOSITORY_URL = f"https://github.com/{GITHUB_REPOSITORY}"


@dataclass
class UpdateInfo:
    """Result of comparing the installed version with the latest release."""

    current_version: str
    latest_version: str = ""
    release_tag: str = ""
    available: bool = False
    release_url: str = ""
    published_at: str = ""
    notes: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_version": self.current_version,
            "latest_version": self.latest_version,
            "release_tag": self.release_tag,
            "update_available": self.available,
            "release_url": self.release_url,
            "published_at": self.published_at,
            "notes": self.notes,
            "error": self.error,
        }


def parse_version(value: str) -> tuple[int, ...]:
    """Parse a release tag such as ``v0.1.0`` or ``0.2.0-rc1``."""

    text = str(value or "").strip().lstrip("vV")
    text = text.split("+", 1)[0].split("-", 1)[0]
    parts: list[int] = []
    for part in text.split("."):
        digits = "".join(character for character in part if character.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def is_newer(candidate: str, current: str) -> bool:
    """Return True when *candidate* is a newer semantic version than *current*."""

    candidate_parts = parse_version(candidate)
    current_parts = parse_version(current)
    width = max(len(candidate_parts), len(current_parts))
    candidate_padded = candidate_parts + (0,) * (width - len(candidate_parts))
    current_padded = current_parts + (0,) * (width - len(current_parts))
    return candidate_padded > current_padded


def fetch_latest_release(
    *,
    timeout: float = 5.0,
    opener: Optional[Callable[..., Any]] = None,
) -> UpdateInfo:
    """Query the latest GitHub release without raising on network failures."""

    info = UpdateInfo(current_version=__version__)
    open_url = opener or urllib.request.urlopen
    request = urllib.request.Request(
        RELEASES_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "KaliMind-AI",
        },
    )
    try:
        with open_url(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TypeError) as exc:
        info.error = f"Could not check for updates: {exc}"
        return info

    if not isinstance(payload, dict):
        info.error = "The release feed returned an unexpected response."
        return info

    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    if not tag:
        info.error = "The latest release does not include a version tag."
        return info

    info.latest_version = tag.lstrip("vV")
    info.release_tag = tag
    info.release_url = str(payload.get("html_url") or REPOSITORY_URL)
    info.published_at = str(payload.get("published_at") or "")
    info.notes = str(payload.get("body") or "").strip()[:2_000]
    info.available = is_newer(info.latest_version, __version__)
    return info


def check_for_update(
    *,
    timeout: float = 5.0,
    opener: Optional[Callable[..., Any]] = None,
) -> UpdateInfo:
    """Compatibility alias for :func:`fetch_latest_release`."""

    return fetch_latest_release(timeout=timeout, opener=opener)


def install_release(
    version: str,
    *,
    tag: Optional[str] = None,
    runner: Optional[Callable[[Sequence[str]], Any]] = None,
) -> tuple[bool, str]:
    """Install *version* from the matching GitHub source archive.

    The command uses pip inside the active interpreter and never requests
    privileges. ``runner`` exists so tests can verify the command without
    performing a real installation.
    """

    release_tag = tag or f"v{version}"
    archive = f"{REPOSITORY_URL}/archive/refs/tags/{release_tag}.tar.gz"
    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--no-deps",
        "--no-input",
        "--disable-pip-version-check",
        archive,
    ]
    try:
        if runner is None:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=300)
        else:
            completed = runner(command)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Could not start the installer: {exc}"

    returncode = getattr(completed, "returncode", 1)
    if returncode != 0:
        stderr = str(getattr(completed, "stderr", "") or "").strip()
        stdout = str(getattr(completed, "stdout", "") or "").strip()
        detail = (stderr or stdout or f"pip exited with status {returncode}")[:500]
        return False, detail
    return True, f"Installed KaliMind AI v{version}."
