"""Local network diagnostics without scanning or exploitation."""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from kalimind.system._base import Probe
from kalimind.utils.fs import read_text


@dataclass
class InterfaceInfo:
    name: str
    addresses: List[str] = field(default_factory=list)
    operstate: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "addresses": list(self.addresses), "operstate": self.operstate}


@dataclass
class RouteInfo:
    destination: str
    gateway: str = ""
    interface: str = ""
    metric: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "destination": self.destination,
            "gateway": self.gateway,
            "interface": self.interface,
            "metric": self.metric,
        }


@dataclass
class ListeningSocket:
    protocol: str
    local_address: str
    state: str = "LISTEN"

    def to_dict(self) -> dict[str, Any]:
        return {"protocol": self.protocol, "local_address": self.local_address, "state": self.state}


@dataclass
class NetworkReport:
    interfaces: List[InterfaceInfo] = field(default_factory=list)
    routes: List[RouteInfo] = field(default_factory=list)
    default_gateway: str = ""
    dns_resolvers: List[str] = field(default_factory=list)
    listening_sockets: List[ListeningSocket] = field(default_factory=list)
    wifi: Dict[str, Any] = field(default_factory=dict)
    hostname: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "interfaces": [interface.to_dict() for interface in self.interfaces],
            "routes": [route.to_dict() for route in self.routes],
            "default_gateway": self.default_gateway,
            "dns_resolvers": list(self.dns_resolvers),
            "listening_sockets": [socket.to_dict() for socket in self.listening_sockets],
            "wifi": dict(self.wifi),
            "hostname": self.hostname,
        }


class NetworkInspector:
    def __init__(self, probe: Optional[Probe] = None) -> None:
        self.probe = probe or Probe()

    def inspect(self) -> NetworkReport:
        from kalimind.tools.adapters.network import NetworkAdapter

        adapter = NetworkAdapter()
        report = NetworkReport(hostname=socket.gethostname())
        try:
            address_result = self.probe.run(adapter.build_command("addresses", {}))
        except Exception:
            address_result = None
        if address_result.stdout.strip().startswith("["):
            try:
                payload = json.loads(address_result.stdout)
                for entry in payload:
                    info = InterfaceInfo(
                        name=entry.get("ifname", entry.get("name", "unknown")),
                        operstate=entry.get("operstate", entry.get("flags", "")),
                    )
                    for address in entry.get("addr_info", []):
                        info.addresses.append(address.get("local", ""))
                    report.interfaces.append(info)
            except ValueError:
                report.interfaces = self._interfaces_from_socket()
        else:
            report.interfaces = self._interfaces_from_socket()
        try:
            route_result = self.probe.run(adapter.build_command("routes", {}))
        except Exception:
            route_result = None
        if route_result.stdout.strip().startswith("["):
            try:
                payload = json.loads(route_result.stdout)
                for entry in payload:
                    route = RouteInfo(
                        destination=entry.get("dst", "default"),
                        gateway=entry.get("gateway", ""),
                        interface=entry.get("dev", ""),
                        metric=str(entry.get("metric", "")),
                    )
                    report.routes.append(route)
                    if route.destination == "default" and route.gateway:
                        report.default_gateway = route.gateway
            except ValueError:
                pass
        report.dns_resolvers = self._dns_resolvers()
        try:
            report.listening_sockets = self._listening_sockets(adapter)
        except Exception:
            report.listening_sockets = []
        try:
            report.wifi = self._wifi(adapter)
        except Exception:
            report.wifi = {}
        return report

    def resolve(self, host: str, timeout: float = 5.0) -> List[str]:
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            addresses = sorted({str(info[4][0]) for info in infos})
            return addresses
        except OSError:
            return []

    def connectivity(self, host: str = "1.1.1.1", port: int = 443, timeout: float = 3.0) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def _interfaces_from_socket(self) -> List[InterfaceInfo]:
        try:
            return [InterfaceInfo(name=entry[1]) for entry in socket.if_nameindex()]
        except OSError:
            return []

    def _dns_resolvers(self) -> List[str]:
        resolvers: List[str] = []
        for line in read_text(Path("/etc/resolv.conf"), max_bytes=64_000).splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                resolvers.append(parts[1])
        return resolvers

    def _listening_sockets(self, adapter: Any) -> List[ListeningSocket]:

        result = self.probe.run(adapter.build_command("listening", {}))
        sockets: List[ListeningSocket] = []
        for line in result.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) >= 4 and parts[0].upper() == "LISTEN":
                local = parts[3]
                protocol = "tcp6" if ":" in local and local.count(":") > 1 else "tcp"
                sockets.append(ListeningSocket(protocol=protocol, local_address=local))
        return sockets[:50]

    def _wifi(self, adapter: Any) -> Dict[str, Any]:

        result = self.probe.run(adapter.build_command("wifi", {}))
        text = result.stdout.strip()
        info: Dict[str, Any] = {"raw": text[:500] if text else ""}
        for line in text.splitlines():
            if line.startswith("SSID:"):
                info["ssid"] = line.split(":", 1)[1].strip()
            elif line.startswith("freq:"):
                info["frequency"] = line.split(":", 1)[1].strip()
        return info
