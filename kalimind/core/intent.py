"""Rule-based natural-language intent understanding.

The parser is deterministic and conservative. It recognises common Linux
administration requests in English and the languages explicitly supported by
the project (Hindi, Hinglish, Telugu, Kannada and Odia), extracts entities and
flags requests that need clarification. When an optional language model is
available it can refine an intent, but the deterministic parser always remains
the fallback and never invents permissions or commands.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

from kalimind.core.models import Intent
from kalimind.security.policy import RiskLevel

CATEGORY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "container",
        re.compile(
            r"\b(docker|podman|container|containers|docker daemon|docker compose)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "packages",
        re.compile(
            r"\b(install|uninstall|remove|purge|upgrade|update|apt|apt-get|dpkg|package|packages|"
            r"software|repository|ppa)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hardware",
        re.compile(
            r"\b(gpu|nvidia|cuda|vram|driver|cpu|ram|memory|disk|storage|temperature|thermal|"
            r"lscpu|free|df\s|hard drive|ssd)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "network",
        re.compile(
            r"\b(network|wifi|wi-fi|wireless|internet|dns|route|routing|ip address|connectivity|"
            r"ping|resolver|nameserver|firewall|ssh tunnel)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "services",
        re.compile(
            r"\b(systemctl|service|daemon|restart|start|stop|enable|disable|is\s+\S+\s+running)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "files",
        re.compile(
            r"\b(find|search files|large files|disk usage|du\s|permissions|directory|directories|"
            r"folder|home directory|move file|copy file|delete file|list files)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "development",
        re.compile(
            r"\b(python|pip|venv|virtualenv|git|github|repository|code|compile|pytest|tests?|"
            r"project|package\.json|dockerfile|readme)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "logs",
        re.compile(
            r"\b(logs?|journalctl|dmesg|traceback|stack trace|exception|error|debug|failing|failure)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_info",
        re.compile(
            r"\b(system information|system info|uname|kernel|os info|operating system|distro|"
            r"who am i|hostname|uptime|release)\b",
            re.IGNORECASE,
        ),
    ),
)

READ_ONLY_HINTS = re.compile(
    r"\b(show|check|inspect|list|display|tell|what|which|where|explain|how|status|find|"
    r"search|analyse|analyze|report|summar)\b",
    re.IGNORECASE,
)

INSTALL_PATTERN = re.compile(
    r"\b(?:install|uninstall|remove|purge)\s+(?:the\s+)?(?:package\s+)?([A-Za-z0-9][A-Za-z0-9+._:\-]*)",
    re.IGNORECASE,
)

SERVICE_PATTERN = re.compile(
    r"\b(?:systemctl|service)\s+(?:status|restart|start|stop|reload)\s+([A-Za-z0-9_.@\-]+)",
    re.IGNORECASE,
)
SERVICE_RUNNING_PATTERN = re.compile(r"\b(?:is|check(?:\s+whether)?)\s+([A-Za-z0-9_.@\-/]+)\s+(?:service\s+)?running\b", re.IGNORECASE)
SERVICE_MENTION_PATTERN = re.compile(r"\b(?:restart|start|stop|enable|disable|reload)\s+(?:the\s+)?([A-Za-z0-9_.@\-]+)\b", re.IGNORECASE)

PATH_PATTERN = re.compile(r"(?<![\w/])(~?/[A-Za-z0-9._@%+\-/]*[A-Za-z0-9_\-/])")
URL_PATTERN = re.compile(r"\bhttps?://[^\s,;)\]]+", re.IGNORECASE)
HOST_PATTERN = re.compile(r"\b(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+(?:com|net|org|io|dev|in|local)\b", re.IGNORECASE)
FILE_PATTERN = re.compile(r"\b[\w\-/]+\.(?:py|sh|log|conf|yml|yaml|json|txt|md|service|timer)\b", re.IGNORECASE)

DESTRUCTIVE_PATTERN = re.compile(
    r"\b(rm\s+-rf|rm\s+-r|delete|remove\s+all|wipe|format\s+disk|mkfs|dd\s+if=)\b",
    re.IGNORECASE,
)

LANGUAGE_MARKERS: dict[str, tuple[Sequence[str], Sequence[str]]] = {
    "hi": (
        ("क्या", "मेरा", "मेरे", "दिखाओ", "बताओ", "करना", "है", "हैं", "कृपया", "सिस्टम", "नेटवर्क", "ड्राइवर"),
        ("kya", "mera", "mere", "dikhao", "batao", "karo", "hai", "please", "system", "network", "install"),
    ),
    "te": (
        ("మెమ్మ", "నేను", "చూడండి", "చెప్పండి", "బాధ", "విక్రయించండి", "సిస్టమ్", "నెట్‌వర్క్"),
        ("meem", "nenu", "choodandi", "cheppandi", "badha", "sistam"),
    ),
    "kn": (
        ("ಹೇಗೆ", "ನನ್ನ", "ನಿಮ್ಮ", "ಇದೆ", "ಒಂದು", "ಸಿಸ್ಟಂ", "ನೆಟ್‌ವರ್ಕ್", "ಬಿಡು", "ಸ್ಥಾಪಿಸು"),
        ("hege", "nanna", "nimma", "ide", "sistam", "net"),
    ),
    "od": (
        ("କେଉଁ", "ମୋର", "ଦିଅନୁ", "ବାଗ", "ନେଟୱୱର୍କ", "ସିସ୍ଟମ୍"),
        ("keu", "mora", "daibana", "sistam"),
    ),
}


def detect_language(text: str) -> str:
    """Return a BCP-47-ish language code and confidence for known languages."""

    if not text:
        return "en"
    for code, (script_markers, latin_markers) in LANGUAGE_MARKERS.items():
        script_hits = sum(1 for marker in script_markers if marker in text)
        latin_hits = sum(1 for marker in latin_markers if re.search(rf"\b{re.escape(marker)}\b", text, re.IGNORECASE))
        if script_hits >= 1 or latin_hits >= 2:
            return code
    return "en"


def _dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip().strip(".,;:()[]{}")
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


def extract_entities(text: str, known_tools: Optional[Iterable[str]] = None) -> dict[str, list[str]]:
    entities: dict[str, list[str]] = {
        "packages": [],
        "services": [],
        "paths": [],
        "hosts": [],
        "files": [],
        "tools": [],
    }
    entities["packages"] = _dedupe(INSTALL_PATTERN.findall(text))
    entities["services"] = _dedupe(
        SERVICE_PATTERN.findall(text) + SERVICE_RUNNING_PATTERN.findall(text) + SERVICE_MENTION_PATTERN.findall(text)
    )
    entities["paths"] = _dedupe(PATH_PATTERN.findall(text))
    entities["hosts"] = _dedupe(URL_PATTERN.findall(text) + HOST_PATTERN.findall(text))
    entities["files"] = _dedupe(FILE_PATTERN.findall(text))
    if known_tools:
        lowered = text.lower()
        entities["tools"] = [tool for tool in known_tools if re.search(rf"\b{re.escape(tool)}\b", lowered)]
    return entities


def _looks_like_blocked_request(text: str) -> bool:
    lowered = text.lower()
    blocked_terms = (
        "sudoers",
        "passwd file",
        "shadow file",
        "password hash",
        "crack password",
        "brute force",
        "steal credentials",
        "keylogger",
        "backdoor",
        "exploit ",
        "0day",
        "malware",
    )
    return any(term in lowered for term in blocked_terms)


@dataclass
class IntentParseResult:
    intent: Intent
    notes: list[str] = field(default_factory=list)


def parse_intent(
    text: str,
    known_tools: Optional[Iterable[str]] = None,
    context: Optional[Mapping[str, Any]] = None,
) -> IntentParseResult:
    """Parse a request into a structured :class:`Intent`."""

    cleaned = (text or "").strip()
    notes: list[str] = []
    if not cleaned:
        intent = Intent(
            objective="",
            category="unknown",
            requires_clarification=True,
            clarification_question="Please describe what you would like to do.",
            confidence=0.0,
        )
        return IntentParseResult(intent, ["empty request"])

    category = "unknown"
    for candidate, pattern in CATEGORY_PATTERNS:
        if pattern.search(cleaned):
            category = candidate
            break

    entities = extract_entities(cleaned, known_tools)
    language = detect_language(cleaned)
    blocked = _looks_like_blocked_request(cleaned)
    clarification = ""
    risk = RiskLevel.LOW

    if blocked:
        risk = RiskLevel.BLOCKED
        clarification = (
            "Requests that attempt to obtain or modify credentials, hashes or security "
            "bypasses are not supported. I can help with defensive security diagnostics instead."
        )

    lowered = cleaned.lower()
    wants_change = bool(re.search(r"\b(install|uninstall|remove|purge|upgrade|update|delete|wipe|format|restart|stop|start|enable|disable|chmod|chown|write|edit|patch|apply|create|mkdir|move|copy)\b", lowered))

    if category == "packages":
        if re.search(r"\b(install|uninstall|remove|purge)\b", lowered) and not entities["packages"]:
            clarification = "Which package would you like to install or remove?"
            risk = RiskLevel.HIGH
        elif re.search(r"\b(upgrade|update)\b", lowered) and not entities["packages"]:
            if re.search(r"\bupdate\b", lowered) and not re.search(r"\bupgrade\b", lowered):
                clarification = (
                    "By 'update' do you mean refresh the package index (`apt update`) or upgrade "
                    "installed packages (`apt upgrade`)? Both require elevated privileges."
                )
            risk = RiskLevel.HIGH
        elif re.search(r"\b(install|uninstall|remove|purge|upgrade)\b", lowered):
            risk = RiskLevel.HIGH
    elif category == "services":
        risk = RiskLevel.HIGH if wants_change else RiskLevel.LOW
    elif category == "container":
        if wants_change:
            risk = RiskLevel.HIGH
        elif re.search(r"\b(running|status|ps)\b", lowered):
            risk = RiskLevel.LOW
        else:
            risk = RiskLevel.LOW
    elif category == "hardware":
        risk = RiskLevel.LOW
    elif category == "network":
        if wants_change or re.search(r"\b(fix|repair|change|configure|set|reset)\b", lowered) or re.search(r"\b(ping|traceroute|scan)\b", lowered):
            risk = RiskLevel.MEDIUM
        else:
            risk = RiskLevel.LOW
    elif category == "files":
        if wants_change or DESTRUCTIVE_PATTERN.search(cleaned):
            risk = RiskLevel.HIGH
            if re.search(r"\b(rm|delete|remove)\b", lowered) and not entities["paths"]:
                clarification = "Which file or directory should be removed? Please provide an explicit path."
        else:
            risk = RiskLevel.LOW
    elif category == "development":
        if re.search(r"\b(apply|patch|edit|write|create|delete)\b", lowered) or re.search(r"\b(run tests?|pytest|execute)\b", lowered):
            risk = RiskLevel.MEDIUM
        else:
            risk = RiskLevel.LOW
    elif category == "logs" or category == "system_info":
        risk = RiskLevel.LOW

    if wants_change and risk == RiskLevel.LOW and category not in {"logs", "system_info", "hardware"}:
        risk = RiskLevel.MEDIUM

    if category == "unknown" and wants_change:
        risk = RiskLevel.MEDIUM
        clarification = "I can help with that. Could you confirm the exact target (file, package or service) so I can propose a safe plan?"

    if category == "unknown" and not wants_change:
        clarification = "I'm not certain what you would like to do. Could you rephrase the request or name the system area (for example network, packages, storage or services)?"

    if re.search(r"\b(fix|repair|resolve|solve)\b", lowered) and category in {"network", "services"}:
        notes.append("The request asks for a repair; the plan will prefer read-only diagnostics first.")

    expected_output = {
        "system_info": "A concise summary of the operating system, kernel, CPU, memory and storage.",
        "hardware": "Hardware details relevant to the request, including GPU driver state where available.",
        "packages": "Package availability, proposed changes and verification of the resulting state.",
        "network": "Interface, routing, DNS and connectivity findings with a bounded explanation.",
        "services": "Service state, recent relevant log lines and, when approved, the resulting change.",
        "files": "Matching paths, sizes and a short explanation of the findings.",
        "development": "Project inspection results, likely causes and proposed bounded changes.",
        "logs": "The relevant error lines, likely causes and next diagnostic steps.",
        "container": "Container runtime state, relevant container details and log excerpts.",
        "unknown": "A clarifying question or a safe read-only starting point.",
    }.get(category, "A clear result with verification evidence.")

    context_payload = dict(context or {})
    context_payload.setdefault("wants_change", wants_change)
    context_payload.setdefault("language", language)
    context_payload.setdefault("entities", entities)

    intent = Intent(
        objective=cleaned,
        category=category,
        language=language,
        entities=entities,
        context=context_payload,
        risk_hint=risk,
        requires_clarification=bool(clarification),
        clarification_question=clarification,
        expected_output=expected_output,
        constraints=[
            "Never execute destructive commands without explicit approval.",
            "Prefer read-only diagnostics before state-changing operations.",
            "Verify the result after any change.",
        ],
        raw_text=cleaned,
        confidence=0.85 if category != "unknown" else 0.35,
    )
    if clarification:
        notes.append("clarification required")
    return IntentParseResult(intent, notes)


def refine_with_model(
    intent: Intent,
    suggestion: str,
    allowed_categories: Sequence[str] = (),
) -> Optional[Intent]:
    """Apply a model-proposed refinement only when it is structurally valid."""

    if not suggestion:
        return None
    candidate = Intent(
        objective=intent.objective,
        category=str(suggestion).strip().lower().replace(" ", "_")[:60],
        language=intent.language,
        entities=dict(intent.entities),
        context=dict(intent.context),
        risk_hint=intent.risk_hint,
        requires_clarification=intent.requires_clarification,
        clarification_question=intent.clarification_question,
        expected_output=intent.expected_output,
        constraints=list(intent.constraints),
        raw_text=intent.raw_text,
        confidence=min(0.95, intent.confidence + 0.05),
    )
    if allowed_categories and candidate.category not in allowed_categories:
        return None
    if candidate.category in {"", "unknown"}:
        return None
    return candidate
