"""KaliMind AI - local-first autonomous terminal intelligence for Kali Linux.

The package is intentionally dependency-light: the standard library provides the
core agent, security engine, execution layer, memory and system introspection.
Optional extras (``rich``, ``PyYAML``, ``textual``, ``numpy``) only enhance the
experience and are never required for the security-critical code paths.
"""

from kalimind.version import __version__

__all__ = ["__version__"]
