"""Git queries and branch storage shared by both skills."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


def git_output(args: list[str], cwd: str) -> str | None:
    try:
        res = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=False, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout.strip()


def git_state_dir(cwd: str) -> Path | None:
    common = git_output(["rev-parse", "--git-common-dir"], cwd)
    if not common:
        return None
    common_path = Path(common)
    if not common_path.is_absolute():
        common_path = (Path(cwd) / common_path).resolve()
    return common_path / "unmaze"


def current_branch(cwd: str) -> str | None:
    branch = git_output(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    return branch if branch and branch != "HEAD" else None


def pushed_sha(cwd: str) -> str | None:
    """The commit the remote branch points at (what reviewers see), else local HEAD."""
    return git_output(["rev-parse", "@{upstream}"], cwd) or git_output(["rev-parse", "HEAD"], cwd)


def slugify(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")[:80] or "review"


def run_cmd(
    cmd: list[str], cwd: str | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=check,
    )
