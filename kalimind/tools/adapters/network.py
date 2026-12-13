"""Network diagnostics adapters (read-only plus bounded probes)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg, string_arg


class NetworkAdapter(AdapterBase):
    name = "network"
    category = "network_diagnostics"
    description = "Local interface, routing, DNS, socket and firewall inspection."
    documentation_source = "man ip, man ss, man getent, man nft"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("ip") is not None or resolve_executable("ss") is not None or resolve_executable("cat") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "addresses": ActionSpec("addresses", "List network interfaces and assigned addresses."),
            "routes": ActionSpec("routes", "Show the IPv4 routing table."),
            "routes6": ActionSpec("routes6", "Show the IPv6 routing table."),
            "listening": ActionSpec("listening", "List locally listening TCP and UDP sockets."),
            "ping": ActionSpec(
                "ping",
                "Send a small number of ICMP echo requests.",
                arguments={"host": string_arg("host", "Target host.", default="1.1.1.1"), "count": int_arg("count", "Echo requests.", default=3), "timeout": int_arg("timeout", "Seconds per request.", default=2)},
                risk=RiskLevel.MEDIUM,
                network=True,
            ),
            "resolve": ActionSpec("resolve", "Resolve a hostname through the system resolver.", arguments={"host": string_arg("host", "Hostname to resolve.", default="example.com")}, risk=RiskLevel.MEDIUM, network=True),
            "dns_config": ActionSpec("dns_config", "Show the configured DNS resolvers."),
            "firewall_nft": ActionSpec("firewall_nft", "List the active nftables ruleset."),
            "firewall_ufw": ActionSpec("firewall_ufw", "Show the UFW firewall status."),
            "wifi": ActionSpec("wifi", "Show wireless interface and connection details."),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "addresses":
            return self._build(self._resolve("ip"), ["-brief", "address"], risk=RiskLevel.LOW, purpose="List addresses", action=action)
        if action == "routes":
            return self._build(self._resolve("ip"), ["route"], risk=RiskLevel.LOW, purpose="Show routes", action=action)
        if action == "routes6":
            return self._build(self._resolve("ip"), ["-6", "route"], risk=RiskLevel.LOW, purpose="Show IPv6 routes", action=action)
        if action == "listening":
            return self._build(self._resolve("ss"), ["-lnt"], risk=RiskLevel.LOW, purpose="List listening sockets", action=action)
        if action == "ping":
            count = int(arguments.get("count", 3) or 3)
            timeout = int(arguments.get("timeout", 2) or 2)
            return self._build(
                self._resolve("ping"),
                ["-c", str(count), "-W", str(timeout), str(arguments.get("host", "1.1.1.1"))],
                risk=RiskLevel.MEDIUM,
                network=True,
                purpose=f"Ping {arguments.get('host', '1.1.1.1')}",
                action=action,
                timeout=max(5.0, count * timeout + 2),
            )
        if action == "resolve":
            executable = self._resolve("getent")
            return self._build(executable, ["hosts", str(arguments.get("host", "example.com"))], risk=RiskLevel.MEDIUM, network=True, purpose="Resolve hostname", action=action)
        if action == "dns_config":
            return self._build(self._resolve("cat"), ["/etc/resolv.conf"], risk=RiskLevel.LOW, purpose="Show DNS configuration", action=action)
        if action == "firewall_nft":
            return self._build(self._resolve("nft"), ["list", "ruleset"], risk=RiskLevel.LOW, purpose="List nftables rules", action=action)
        if action == "firewall_ufw":
            return self._build(self._resolve("ufw"), ["status", "verbose"], risk=RiskLevel.LOW, purpose="Show UFW status", action=action)
        if action == "wifi":
            executable = self._resolve("iw", "iwgetid")
            if executable.endswith("iwgetid"):
                return self._build(executable, [], risk=RiskLevel.LOW, purpose="Show wireless identity", action=action)
            return self._build(executable, ["dev"], risk=RiskLevel.LOW, purpose="List wireless interfaces", action=action)
        raise ToolArgumentError(f"Unsupported network action: {action}")

    def documentation(self) -> str:
        return "ip, ss, getent, cat /etc/resolv.conf, nft list ruleset, ufw status and iw are used read-only; ping is a bounded probe."


class FirewallAdapter(AdapterBase):
    name = "firewall"
    category = "security"
    description = "Inspect and (with approval) modify local firewall rules."
    documentation_source = "man ufw, man nft"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("ufw") is not None or resolve_executable("nft") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "ufw_status": ActionSpec("ufw_status", "Show UFW status and rules."),
            "ufw_enable": ActionSpec("ufw_enable", "Enable the UFW firewall.", risk=RiskLevel.HIGH, requires_sudo=True),
            "ufw_disable": ActionSpec("ufw_disable", "Disable the UFW firewall.", risk=RiskLevel.HIGH, requires_sudo=True),
            "nft_list": ActionSpec("nft_list", "List the active nftables ruleset."),
            "nft_add": ActionSpec(
                "nft_add",
                "Add a rule to a table/chain.",
                arguments={
                    "table": string_arg("table", "Table name.", required=True),
                    "chain": string_arg("chain", "Chain name.", required=True),
                    "expression": string_arg("expression", "Rule expression without shell metacharacters.", required=True),
                },
                risk=RiskLevel.HIGH,
                requires_sudo=True,
            ),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "ufw_status":
            return self._build(self._resolve("ufw"), ["status", "verbose"], risk=RiskLevel.LOW, purpose="Show UFW status", action=action)
        if action == "ufw_enable":
            return self._build(self._resolve("ufw"), ["--force", "enable"], risk=RiskLevel.HIGH, sudo=True, purpose="Enable UFW", action=action)
        if action == "ufw_disable":
            return self._build(self._resolve("ufw"), ["--force", "disable"], risk=RiskLevel.HIGH, sudo=True, purpose="Disable UFW", action=action)
        if action == "nft_list":
            return self._build(self._resolve("nft"), ["list", "ruleset"], risk=RiskLevel.LOW, purpose="List nftables rules", action=action)
        if action == "nft_add":
            return self._build(
                self._resolve("nft"),
                ["add", "rule", str(arguments["table"]), str(arguments["chain"]), str(arguments["expression"])],
                risk=RiskLevel.HIGH,
                sudo=True,
                purpose="Add firewall rule",
                action=action,
            )
        raise ToolArgumentError(f"Unsupported firewall action: {action}")

    def documentation(self) -> str:
        return "ufw status and nft list ruleset are read-only; changes require approval."
