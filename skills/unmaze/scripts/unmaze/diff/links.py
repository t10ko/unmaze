"""Build repository, hunk and individual line links."""

from __future__ import annotations

import hashlib
import re

from unmaze.markup import safe_http_url


def normalize_repo_web_url(remote_url: str) -> tuple[str | None, str | None]:
    """Convert git remote URL to (web_base_url, host_kind)."""
    raw = remote_url.strip()
    if not raw:
        return None, None

    ssh_match = re.match(r"^git@([^:]+):(.+?)(?:\.git)?/?$", raw)
    if ssh_match:
        host, repo_path = ssh_match.group(1), ssh_match.group(2)
        web = f"https://{host}/{repo_path}"
    else:
        ssh_url_match = re.match(r"^ssh://(?:git@)?([^/]+)/(.+?)(?:\.git)?/?$", raw)
        if ssh_url_match:
            host, repo_path = ssh_url_match.group(1), ssh_url_match.group(2)
            web = f"https://{host}/{repo_path}"
        else:
            http_match = re.match(r"^https?://(?:[^@/]+@)?([^/]+)/(.+?)(?:\.git)?/?$", raw)
            if not http_match:
                return None, None
            host, repo_path = http_match.group(1), http_match.group(2)
            web = f"https://{host}/{repo_path}"

    lower_host = host.lower()
    if "github" in lower_host:
        kind = "github"
    elif "gitlab" in lower_host:
        kind = "gitlab"
    elif "bitbucket" in lower_host:
        kind = "bitbucket"
    else:
        kind = "generic"
    return web, kind


def compute_deep_link(
    *,
    repo_web_url: str | None,
    host_kind: str | None,
    pr_url: str | None,
    head_ref: str | None,
    status: str,
    old_path: str,
    new_path: str,
    old_start: int,
    new_start: int,
    new_count: int,
    is_synthetic: bool,
) -> str | None:
    target_path = old_path if status == "deleted" else new_path
    if not target_path or target_path == "/dev/null":
        return None

    if pr_url and host_kind == "github":
        digest = hashlib.sha256(target_path.encode("utf-8")).hexdigest()
        base = pr_url.rstrip("/")
        if is_synthetic:
            return f"{base}/files#diff-{digest}"
        if status == "deleted" or (new_count == 0 and old_start > 0):
            return f"{base}/files#diff-{digest}L{max(1, old_start)}"
        return f"{base}/files#diff-{digest}R{max(1, new_start)}"

    if pr_url and host_kind == "gitlab":
        digest = hashlib.sha1(target_path.encode("utf-8")).hexdigest()
        base = pr_url.rstrip("/")
        if is_synthetic:
            return f"{base}/diffs#{digest}"
        return f"{base}/diffs#{digest}_{max(1, old_start)}_{max(1, new_start)}"

    if pr_url and host_kind == "bitbucket":
        base = pr_url.rstrip("/")
        return f"{base}/diff#chg-{target_path}"

    if repo_web_url and head_ref and status != "deleted":
        if host_kind == "github":
            if is_synthetic or new_start <= 0:
                return f"{repo_web_url}/blob/{head_ref}/{target_path}"
            end_line = max(new_start, new_start + max(new_count, 1) - 1)
            return f"{repo_web_url}/blob/{head_ref}/{target_path}#L{new_start}-L{end_line}"
        if host_kind == "gitlab":
            if is_synthetic or new_start <= 0:
                return f"{repo_web_url}/-/blob/{head_ref}/{target_path}"
            end_line = max(new_start, new_start + max(new_count, 1) - 1)
            return f"{repo_web_url}/-/blob/{head_ref}/{target_path}#L{new_start}-{end_line}"
        if host_kind == "bitbucket":
            if is_synthetic or new_start <= 0:
                return f"{repo_web_url}/src/{head_ref}/{target_path}"
            return f"{repo_web_url}/src/{head_ref}/{target_path}#lines-{new_start}"

    return pr_url


def compute_row_pr_url(
    raw_deep_url: str | None,
    *,
    pr_old_line: int | None,
    pr_new_line: int | None,
    prefer_side: str = "auto",
) -> str | None:
    """Build an exact single-line PR/MR/blob deep link (`#diff-<sha256>R<new>` or `L<old>`)."""
    deep_url = safe_http_url(raw_deep_url)
    if not deep_url:
        return None

    m_gh = re.match(r"^(https?://[^#]+#diff-[0-9a-f]{64})", deep_url)
    if m_gh:
        base = m_gh.group(1)
        if prefer_side == "left" and pr_old_line is not None:
            return f"{base}L{pr_old_line}"
        if pr_new_line is not None:
            return f"{base}R{pr_new_line}"
        if pr_old_line is not None:
            return f"{base}L{pr_old_line}"
        return None

    m_gl = re.match(r"^(https?://[^#]+/diffs#[0-9a-f]{40})", deep_url)
    if m_gl and (pr_new_line is not None or pr_old_line is not None):
        ol = pr_old_line if pr_old_line is not None else pr_new_line
        nl = pr_new_line if pr_new_line is not None else pr_old_line
        return f"{m_gl.group(1)}_{ol}_{nl}"

    if "/blob/" in deep_url and pr_new_line is not None:
        blob_base = deep_url.split("#", 1)[0]
        return f"{blob_base}#L{pr_new_line}"

    return None
