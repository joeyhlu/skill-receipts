"""robots.txt rules, matched the way RFC 9309 says: the longest matching rule wins.

Python's urllib.robotparser takes the first matching rule instead. For a file that
opens with ``Allow: /`` and then disallows ``/api/`` it reports everything as allowed.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit


class Robots:
    def __init__(self, text: str, agent: str):
        groups: dict[str, list[tuple[bool, str]]] = {}
        names: list[str] = []
        in_rules = False
        for line in text.splitlines():
            key, _, value = line.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if in_rules:
                    names, in_rules = [], False
                names.append(value.lower())
                groups.setdefault(value.lower(), [])
            elif key in ("allow", "disallow"):
                in_rules = True
                if value:
                    for name in names:
                        groups[name].append((key == "allow", value))
        named = [n for n in groups if n != "*" and n in agent.lower()]
        self._rules = groups[max(named, key=len)] if named else groups.get("*", [])

    def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best = (-1, True)
        for allowed, pattern in self._rules:
            if _matches(pattern, path):
                best = max(best, (len(pattern), allowed))
        return best[1]


def _matches(pattern: str, path: str) -> bool:
    end = pattern.endswith("$")
    body = ".*".join(re.escape(part) for part in pattern.rstrip("$").split("*"))
    return re.match(body + ("$" if end else ""), path) is not None
