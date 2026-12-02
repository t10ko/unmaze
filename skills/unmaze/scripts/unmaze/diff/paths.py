"""Classify changed files and decode paths from Git patches."""

from __future__ import annotations

import re
from pathlib import PurePosixPath


LOCKFILE_NAMES = {
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
    "Podfile.lock",
    "mix.lock",
    "pubspec.lock",
    "flake.lock",
}

GENERATED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".snap",
    ".pb.go",
    "_pb2.py",
    "_pb2.pyi",
    ".generated.ts",
    ".generated.tsx",
    ".g.dart",
    ".freezed.dart",
    ".designer.cs",
)


def unquote_git_path(raw: str) -> str:
    """Unquote a git diff path (handles C-style quoted paths with spaces/escapes)."""
    raw = raw.strip()
    if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
        inner = raw[1:-1]
        out = bytearray()
        i = 0
        escapes = {
            "a": 0x07,
            "b": 0x08,
            "t": 0x09,
            "n": 0x0A,
            "v": 0x0B,
            "f": 0x0C,
            "r": 0x0D,
            '"': ord('"'),
            "\\": ord("\\"),
        }
        while i < len(inner):
            ch = inner[i]
            if ch == "\\" and i + 1 < len(inner):
                nxt = inner[i + 1]
                if nxt in escapes:
                    out.append(escapes[nxt])
                    i += 2
                    continue
                if nxt in "01234567" and i + 3 < len(inner):
                    octal = inner[i + 1 : i + 4]
                    if all(c in "01234567" for c in octal):
                        out.append(int(octal, 8))
                        i += 4
                        continue
                out.extend(nxt.encode("utf-8"))
                i += 2
            else:
                out.extend(ch.encode("utf-8"))
                i += 1
        return out.decode("utf-8", errors="replace")
    return raw


def strip_ab_prefix(path: str, prefix: str) -> str:
    if path == "/dev/null":
        return "/dev/null"
    if path.startswith(prefix):
        return path[len(prefix) :]
    return path


def parse_diff_git_paths(rest: str) -> tuple[str, str]:
    """Extract (old_path, new_path) from `diff --git <old> <new>`."""
    rest = rest.strip()
    if rest.startswith('"'):
        i = 1
        while i < len(rest):
            if rest[i] == "\\":
                i += 2
                continue
            if rest[i] == '"':
                break
            i += 1
        first = unquote_git_path(rest[: i + 1])
        second = unquote_git_path(rest[i + 1 :].strip())
        return strip_ab_prefix(first, "a/"), strip_ab_prefix(second, "b/")

    b_indices = [m.start() for m in re.finditer(r" b/", rest)]
    for idx in b_indices:
        left = rest[:idx]
        right = rest[idx + 1 :]
        if left.startswith("a/") and right.startswith("b/") and left[2:] == right[2:]:
            return left[2:], right[2:]
    if b_indices:
        idx = b_indices[-1]
        return strip_ab_prefix(rest[:idx], "a/"), strip_ab_prefix(rest[idx + 1 :], "b/")

    parts = rest.split(None, 1)
    if len(parts) == 2:
        return strip_ab_prefix(parts[0], "a/"), strip_ab_prefix(parts[1], "b/")
    return rest, rest


def classify_file_hint(path: str) -> str:
    """Provide a lightweight non-binding category hint to help orient the agent."""
    p = PurePosixPath(path)
    name = p.name
    lower_path = path.lower()
    lower_name = name.lower()
    parts = [seg.lower() for seg in p.parts]

    if name in LOCKFILE_NAMES or lower_name.endswith(GENERATED_SUFFIXES):
        return "generated_or_lockfile"
    if any(seg in {"dist", "build", "vendor", ".next", "coverage", "__snapshots__"} for seg in parts):
        return "generated_or_lockfile"

    if lower_name.endswith((".md", ".mdx", ".rst", ".adoc")) or any(
        seg in {"docs", "doc", "adr", "adrs", "rfcs"} for seg in parts[:-1]
    ):
        return "docs"

    if (
        any(seg in {"test", "tests", "__tests__", "spec", "specs", "e2e"} for seg in parts)
        or ".test." in lower_name
        or ".spec." in lower_name
        or lower_name.endswith(("_test.py", "_test.go", "_test.rs", "test.java", "tests.cs"))
        or (lower_name.startswith("test_") and lower_name.endswith(".py"))
    ):
        return "test"

    if (
        any(
            seg in {"migrations", "schema", "schemas", "proto", "protos", "graphql", "types", "dto", "contracts"}
            for seg in parts
        )
        or lower_name.endswith((".proto", ".graphql", ".gql", ".sql", ".prisma", ".d.ts"))
        or any(tok in lower_name for tok in ("schema", "types.", "interface", "contract", "dto.", "model."))
    ):
        return "contracts"

    if (
        lower_name
        in {
            "package.json",
            "pyproject.toml",
            "cargo.toml",
            "go.mod",
            "dockerfile",
            "docker-compose.yml",
            "makefile",
            "index.ts",
            "index.tsx",
            "index.js",
            "__init__.py",
            "mod.rs",
        }
        or lower_path.startswith(".github/")
        or any(seg in {"routes", "router", "controllers", "cli", "cmd", "di", "config"} for seg in parts)
        or any(tok in lower_name for tok in ("route", "router", "wiring", "bootstrap", "main.", "app.", "server."))
    ):
        return "wiring"

    return "core"
