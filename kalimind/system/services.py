"""Read-only systemd service inspection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional

from kalimind.system._base import Probe


@dataclass
class ServiceState:
    name: str
    active: bool = False
    state: str = "unknown"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "active": self.active, "state": self.state, "description": self.description}


@dataclass
class ServiceSummary:
    services: List[ServiceState]

    def to_dict(self) -> dict[str, Any]:
        return {"services": [service.to_dict() for service in self.services], "count": len(self.services)}


class ServiceController:
    """Read-only service state inspection."""

    def __init__(self, probe: Optional[Probe] = None) -> None:
        self.probe = probe or Probe()

    def list_services(self) -> ServiceSummary:
        from kalimind.tools.adapters.services import ServiceAdapter

        adapter = ServiceAdapter()
        result = self.probe.run(adapter.build_command("list_units", {}))
        services: List[ServiceState] = []
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) < 3 or parts[0].startswith("●"):
                continue
            state = parts[2] if len(parts) > 2 else "unknown"
            services.append(ServiceState(name=parts[0], active=state == "active", state=state, description=" ".join(parts[3:])))
        return ServiceSummary(services)

    def status(self, unit: str) -> ServiceState:
        from kalimind.tools.adapters.services import ServiceAdapter

        adapter = ServiceAdapter()
        result = self.probe.run(adapter.build_command("is_active", {"unit": unit}))
        state = result.stdout.strip() or ("active" if result.exit_code == 0 else "inactive")
        return ServiceState(name=unit, active=state == "active", state=state)

    def summary(self) -> ServiceSummary:
        return self.list_services()
