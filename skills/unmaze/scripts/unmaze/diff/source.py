"""Collect local and remote diff inputs and their metadata."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from unmaze.diff.links import normalize_repo_web_url
from unmaze.git import run_cmd


FIGMA_URL_RE = re.compile(r"https?://(?:www\.)?figma\.com/(?:design|file|proto|board)/[^\s)>\"]+")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^\s)]+)\)")
HTML_IMG_RE = re.compile(r"<img\b[^>]*?\bsrc=[\"'](https?://[^\"']+)[\"'][^>]*>", re.IGNORECASE)
# Issue-tracker links (Jira `/browse/KEY-1`, Linear `/issue/KEY-1`, GitHub/GitLab `/issues/1`,
# Shortcut `/story/1`, Azure DevOps `/_workitems/edit/1`, generic `/tickets/1`).
TICKET_URL_RE = re.compile(
    r"https?://[^\s)>\]\"']+/(?:browse|issues?|story|_workitems/edit|tickets?)/[A-Za-z0-9][\w.-]*"
)


def extract_visual_refs_from_text(text: str) -> dict[str, list[dict[str, str]]]:
    """Extract Figma URLs and embedded screenshot URLs from PR descriptions or commit text."""
    if not text:
        return {"figma_urls": [], "image_urls": []}

    seen_figma: set[str] = set()
    figma_list: list[dict[str, str]] = []
    for m in FIGMA_URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;]")
        if url not in seen_figma:
            seen_figma.add(url)
            figma_list.append({"url": url})

    seen_img: set[str] = set()
    img_list: list[dict[str, str]] = []
    for m in MD_IMAGE_RE.finditer(text):
        alt, url = m.group(1).strip(), m.group(2).strip()
        if url not in seen_img:
            seen_img.add(url)
            img_list.append({"url": url, "alt": alt})
    for m in HTML_IMG_RE.finditer(text):
        url = m.group(1).strip()
        if url not in seen_img:
            seen_img.add(url)
            img_list.append({"url": url, "alt": ""})

    return {"figma_urls": figma_list, "image_urls": img_list}


def extract_ticket_links_from_text(text: str, limit: int = 5) -> list[str]:
    """Extract issue-tracker URLs from a PR description, in order, without duplicates."""
    if not text:
        return []
    found: list[str] = []
    for m in TICKET_URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:")
        if url not in found:
            found.append(url)
        if len(found) >= limit:
            break
    return found


def detect_default_branch(cwd: str) -> str:
    res = run_cmd(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], cwd=cwd, check=False)
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip().split("/")[-1]
    for candidate in ("main", "master", "develop", "trunk"):
        chk = run_cmd(["git", "rev-parse", "--verify", candidate], cwd=cwd, check=False)
        if chk.returncode == 0:
            return candidate
    return "HEAD~1"


def collect_diff_source(args: argparse.Namespace) -> dict[str, Any]:
    cwd = os.path.abspath(args.repo)
    meta: dict[str, Any] = {
        "source_type": "unknown",
        "title": args.title or "",
        "pr_number": None,
        "pr_url": args.pr_url,
        "repo_web_url": args.repo_url,
        "host_kind": None,
        "base_ref": None,
        "head_ref": None,
        "head_sha": None,
        "detected_visuals": {"figma_urls": [], "image_urls": []},
        "detected_tickets": [],
        # Branch the reviewed changes live on, and the parse_diff args that rebuild the same review later.
        "head_branch": None,
        "refresh_args": None,
    }

    git_check = run_cmd(["git", "rev-parse", "--is-inside-work-tree"], cwd=cwd, check=False)
    in_git = git_check.returncode == 0

    if in_git and not meta["repo_web_url"]:
        rem = run_cmd(["git", "remote", "get-url", "origin"], cwd=cwd, check=False)
        if rem.returncode == 0 and rem.stdout.strip():
            web_url, host_kind = normalize_repo_web_url(rem.stdout.strip())
            meta["repo_web_url"] = web_url
            meta["host_kind"] = host_kind
    elif meta["repo_web_url"]:
        web_url, host_kind = normalize_repo_web_url(meta["repo_web_url"])
        meta["repo_web_url"] = web_url or meta["repo_web_url"]
        meta["host_kind"] = host_kind

    if meta["pr_url"] and not meta["host_kind"]:
        _, host_kind = normalize_repo_web_url(meta["pr_url"])
        meta["host_kind"] = host_kind

    if args.patch:
        meta["source_type"] = "patch"
        if args.patch == "-":
            diff_text = sys.stdin.read()
            meta["title"] = meta["title"] or "Stdin Diff Review"
        else:
            patch_path = Path(args.patch)
            diff_text = patch_path.read_text(encoding="utf-8", errors="replace")
            meta["title"] = meta["title"] or f"Patch Review: {patch_path.name}"
        return {"meta": meta, "diff_text": diff_text}

    if args.pr:
        meta["source_type"] = "github_pr"
        pr_target = str(args.pr).strip()
        view_res = run_cmd(
            [
                "gh",
                "pr",
                "view",
                pr_target,
                "--json",
                "number,title,url,body,baseRefName,headRefName,headRefOid",
            ],
            cwd=cwd if in_git else None,
            check=False,
        )
        if view_res.returncode != 0:
            raise RuntimeError(
                f"Failed to fetch PR metadata via `gh pr view {pr_target}`:\n{view_res.stderr.strip()}"
            )
        pr_info = json.loads(view_res.stdout)
        meta["pr_number"] = pr_info.get("number")
        meta["title"] = meta["title"] or f"PR #{pr_info.get('number')}: {pr_info.get('title', '')}"
        meta["pr_url"] = meta["pr_url"] or pr_info.get("url")
        meta["base_ref"] = pr_info.get("baseRefName")
        meta["head_ref"] = pr_info.get("headRefOid") or pr_info.get("headRefName")
        meta["head_sha"] = pr_info.get("headRefOid")
        meta["head_branch"] = pr_info.get("headRefName")
        meta["detected_visuals"] = extract_visual_refs_from_text(pr_info.get("body") or "")
        meta["detected_tickets"] = extract_ticket_links_from_text(pr_info.get("body") or "")
        meta["refresh_args"] = ["--pr", pr_info.get("url") or pr_target]
        if meta["pr_url"]:
            pr_repo_match = re.match(r"^(https?://[^/]+/[^/]+/[^/]+)/pull/\d+", meta["pr_url"])
            if pr_repo_match:
                meta["repo_web_url"] = pr_repo_match.group(1)
                meta["host_kind"] = "github"

        diff_res = run_cmd(["gh", "pr", "diff", pr_target], cwd=cwd if in_git else None, check=False)
        if diff_res.returncode != 0:
            raise RuntimeError(
                f"Failed to fetch PR diff via `gh pr diff {pr_target}`:\n{diff_res.stderr.strip()}"
            )
        return {"meta": meta, "diff_text": diff_res.stdout}

    if not in_git:
        raise RuntimeError(
            f"Directory `{cwd}` is not a git repository. Pass `--patch <file>` or run inside a git repository."
        )

    head_sha_res = run_cmd(["git", "rev-parse", "HEAD"], cwd=cwd, check=False)
    head_sha = head_sha_res.stdout.strip() if head_sha_res.returncode == 0 else None
    branch_res = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, check=False)
    cur_branch = branch_res.stdout.strip() if branch_res.returncode == 0 else "HEAD"
    meta["head_sha"] = head_sha
    meta["head_ref"] = head_sha or cur_branch
    meta["head_branch"] = cur_branch if cur_branch != "HEAD" else None

    if args.staged:
        meta["source_type"] = "staged"
        meta["title"] = meta["title"] or f"Staged Changes on `{cur_branch}`"
        diff_res = run_cmd(["git", "diff", "--cached", "--find-renames"], cwd=cwd)
        return {"meta": meta, "diff_text": diff_res.stdout}

    if args.working:
        meta["source_type"] = "working_tree"
        meta["title"] = meta["title"] or f"Working Tree Changes on `{cur_branch}`"
        diff_res = run_cmd(["git", "diff", "HEAD", "--find-renames"], cwd=cwd)
        return {"meta": meta, "diff_text": diff_res.stdout}

    git_range = args.range
    if not git_range:
        default_branch = detect_default_branch(cwd)
        if cur_branch != default_branch and cur_branch != "HEAD":
            gh_probe = run_cmd(
                ["gh", "pr", "view", "--json", "number,title,url,body,baseRefName,headRefOid"],
                cwd=cwd,
                check=False,
            )
            if gh_probe.returncode == 0 and gh_probe.stdout.strip():
                try:
                    pr_info = json.loads(gh_probe.stdout)
                    meta["pr_number"] = pr_info.get("number")
                    meta["pr_url"] = meta["pr_url"] or pr_info.get("url")
                    meta["detected_visuals"] = extract_visual_refs_from_text(pr_info.get("body") or "")
                    meta["detected_tickets"] = extract_ticket_links_from_text(pr_info.get("body") or "")
                    if pr_info.get("url"):
                        meta["refresh_args"] = ["--pr", pr_info["url"]]
                    if pr_info.get("title") and not meta["title"]:
                        meta["title"] = f"PR #{pr_info.get('number')}: {pr_info.get('title')}"
                    if meta["pr_url"] and "github" in meta["pr_url"]:
                        meta["host_kind"] = "github"
                    default_branch = pr_info.get("baseRefName") or default_branch
                except json.JSONDecodeError:
                    pass
            git_range = f"{default_branch}...HEAD"
        else:
            wt = run_cmd(["git", "diff", "HEAD", "--find-renames"], cwd=cwd, check=False)
            if wt.returncode == 0 and wt.stdout.strip():
                meta["source_type"] = "working_tree"
                meta["title"] = meta["title"] or f"Uncommitted Changes on `{cur_branch}`"
                return {"meta": meta, "diff_text": wt.stdout}
            git_range = "HEAD~1..HEAD"

    meta["source_type"] = "git_range"
    meta["base_ref"] = git_range
    if not meta["refresh_args"]:
        meta["refresh_args"] = ["--range", git_range]
    meta["title"] = meta["title"] or f"Changes in `{git_range}` ({cur_branch})"
    if ".." in git_range:
        rhs = git_range.split("..")[-1].strip() or "HEAD"
        rhs_sha = run_cmd(["git", "rev-parse", rhs], cwd=cwd, check=False)
        if rhs_sha.returncode == 0 and rhs_sha.stdout.strip():
            meta["head_sha"] = rhs_sha.stdout.strip()
            meta["head_ref"] = meta["head_sha"]

    diff_res = run_cmd(["git", "diff", "--find-renames", git_range], cwd=cwd, check=False)
    if diff_res.returncode != 0:
        raise RuntimeError(f"`git diff {git_range}` failed:\n{diff_res.stderr.strip()}")
    return {"meta": meta, "diff_text": diff_res.stdout}
