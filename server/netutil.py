"""Resolve the configured bind host."""
from __future__ import annotations

import ipaddress
import re
import subprocess

TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


class HostResolutionError(RuntimeError):
    pass


def tailscale_ipv4() -> str:
    """The host's Tailscale IPv4: ``tailscale ip -4``, else any 100.64.0.0/10 interface address."""
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5, check=True).stdout
        for line in out.split():
            if ipaddress.ip_address(line) in TAILSCALE_NET:
                return line
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, timeout=5, check=True).stdout
        for match in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)", out):
            if ipaddress.ip_address(match.group(1)) in TAILSCALE_NET:
                return match.group(1)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    raise HostResolutionError("no Tailscale IPv4 address found (is tailscale up?)")


def resolve_host(host: str) -> str:
    """Map the special values ``tailscale`` and ``all`` to concrete addresses."""
    if host == "tailscale":
        return tailscale_ipv4()
    if host == "all":
        return "0.0.0.0"
    return host
