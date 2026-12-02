"""Parse a unified diff into files, hunks and numbered rows."""

from __future__ import annotations

import re
from typing import Any

from unmaze.diff.links import compute_deep_link
from unmaze.diff.paths import (
    classify_file_hint,
    parse_diff_git_paths,
    strip_ab_prefix,
    unquote_git_path,
)


HUNK_HEADER_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$"
)
DIFF_GIT_RE = re.compile(r"^diff --git (.+)$")


def parse_unified_diff(
    diff_text: str,
    *,
    repo_web_url: str | None = None,
    host_kind: str | None = None,
    pr_url: str | None = None,
    head_ref: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse unified diff text into `(files, hunks)` with sequential Hunk IDs."""
    lines = diff_text.splitlines()
    files: list[dict[str, Any]] = []
    hunks: list[dict[str, Any]] = []

    cur_file: dict[str, Any] | None = None
    cur_hunk: dict[str, Any] | None = None
    old_ln = 0
    new_ln = 0
    hunk_counter = 0

    def next_hunk_id() -> str:
        nonlocal hunk_counter
        hunk_counter += 1
        return f"H{hunk_counter:03d}"

    def finalize_hunk() -> None:
        nonlocal cur_hunk
        if cur_hunk is None or cur_file is None:
            return
        hunks.append(cur_hunk)
        cur_file["hunk_ids"].append(cur_hunk["id"])
        cur_file["additions"] += cur_hunk["additions"]
        cur_file["deletions"] += cur_hunk["deletions"]
        cur_hunk = None

    def finalize_file() -> None:
        nonlocal cur_file
        finalize_hunk()
        if cur_file is None:
            return
        if not cur_file["hunk_ids"]:
            hid = next_hunk_id()
            status = cur_file["status"]
            display_path = cur_file["path"]
            if cur_file["is_binary"]:
                summary_line = f"[Binary file {status}: {display_path}]"
            elif status == "renamed":
                summary_line = (
                    f"[Pure file rename: {cur_file['old_path']} -> {cur_file['new_path']} (no content changes)]"
                )
            elif status == "added":
                summary_line = f"[Empty file added: {display_path}]"
            elif status == "deleted":
                summary_line = f"[Empty file deleted: {cur_file['old_path']}]"
            else:
                mode_note = cur_file.get("mode_change") or "metadata updated"
                summary_line = f"[File {mode_note}: {display_path}]"

            synthetic = {
                "id": hid,
                "file_path": display_path,
                "old_path": cur_file["old_path"],
                "new_path": cur_file["new_path"],
                "file_status": status,
                "category_hint": cur_file["category_hint"],
                "is_binary": cur_file["is_binary"],
                "is_synthetic": True,
                "header": summary_line,
                "section_context": "",
                "old_start": 0,
                "old_count": 0,
                "new_start": 0,
                "new_count": 0,
                "additions": 0,
                "deletions": 0,
                "deep_link": compute_deep_link(
                    repo_web_url=repo_web_url,
                    host_kind=host_kind,
                    pr_url=pr_url,
                    head_ref=head_ref,
                    status=status,
                    old_path=cur_file["old_path"],
                    new_path=cur_file["new_path"],
                    old_start=0,
                    new_start=0,
                    new_count=0,
                    is_synthetic=True,
                ),
                "context_before": [],
                "context_after": [],
                "lines": [
                    {
                        "kind": "meta",
                        "old_line": None,
                        "new_line": None,
                        "content": summary_line,
                    }
                ],
            }
            hunks.append(synthetic)
            cur_file["hunk_ids"].append(hid)

        files.append(cur_file)
        cur_file = None

    i = 0
    while i < len(lines):
        line = lines[i]

        m_git = DIFF_GIT_RE.match(line)
        if m_git:
            finalize_file()
            old_path, new_path = parse_diff_git_paths(m_git.group(1))
            display_path = new_path if new_path != "/dev/null" else old_path
            cur_file = {
                "path": display_path,
                "old_path": old_path,
                "new_path": new_path,
                "status": "modified",
                "is_binary": False,
                "mode_change": None,
                "category_hint": classify_file_hint(display_path),
                "additions": 0,
                "deletions": 0,
                "hunk_ids": [],
            }
            i += 1
            continue

        if cur_file is None:
            i += 1
            continue

        if cur_hunk is None:
            if line.startswith("new file mode "):
                cur_file["status"] = "added"
                cur_file["mode_change"] = line
                i += 1
                continue
            if line.startswith("deleted file mode "):
                cur_file["status"] = "deleted"
                cur_file["mode_change"] = line
                i += 1
                continue
            if line.startswith(("old mode ", "new mode ")):
                prev = cur_file["mode_change"]
                cur_file["mode_change"] = f"{prev}; {line}" if prev else line
                i += 1
                continue
            if line.startswith("rename from "):
                cur_file["status"] = "renamed"
                cur_file["old_path"] = unquote_git_path(line[len("rename from ") :])
                i += 1
                continue
            if line.startswith("rename to "):
                cur_file["status"] = "renamed"
                cur_file["new_path"] = unquote_git_path(line[len("rename to ") :])
                cur_file["path"] = cur_file["new_path"]
                cur_file["category_hint"] = classify_file_hint(cur_file["path"])
                i += 1
                continue
            if line.startswith("--- "):
                raw_old = unquote_git_path(line[4:])
                parsed_old = strip_ab_prefix(raw_old, "a/")
                if parsed_old == "/dev/null":
                    cur_file["status"] = "added"
                else:
                    cur_file["old_path"] = parsed_old
                i += 1
                continue
            if line.startswith("+++ "):
                raw_new = unquote_git_path(line[4:])
                parsed_new = strip_ab_prefix(raw_new, "b/")
                if parsed_new == "/dev/null":
                    cur_file["status"] = "deleted"
                    cur_file["path"] = cur_file["old_path"]
                else:
                    cur_file["new_path"] = parsed_new
                    cur_file["path"] = parsed_new
                cur_file["category_hint"] = classify_file_hint(cur_file["path"])
                i += 1
                continue
            if line.startswith("Binary files ") or line == "GIT binary patch":
                cur_file["is_binary"] = True
                if line == "GIT binary patch":
                    i += 1
                    while i < len(lines) and not DIFF_GIT_RE.match(lines[i]):
                        i += 1
                    continue
                i += 1
                continue

        m_hunk = HUNK_HEADER_RE.match(line)
        if m_hunk:
            finalize_hunk()
            old_start = int(m_hunk.group(1))
            old_count = int(m_hunk.group(2)) if m_hunk.group(2) is not None else 1
            new_start = int(m_hunk.group(3))
            new_count = int(m_hunk.group(4)) if m_hunk.group(4) is not None else 1
            section_ctx = (m_hunk.group(5) or "").strip()

            old_ln = old_start
            new_ln = new_start
            hid = next_hunk_id()
            status = cur_file["status"]
            cur_hunk = {
                "id": hid,
                "file_path": cur_file["path"],
                "old_path": cur_file["old_path"],
                "new_path": cur_file["new_path"],
                "file_status": status,
                "category_hint": cur_file["category_hint"],
                "is_binary": False,
                "is_synthetic": False,
                "header": line,
                "section_context": section_ctx,
                "old_start": old_start,
                "old_count": old_count,
                "new_start": new_start,
                "new_count": new_count,
                "additions": 0,
                "deletions": 0,
                "deep_link": compute_deep_link(
                    repo_web_url=repo_web_url,
                    host_kind=host_kind,
                    pr_url=pr_url,
                    head_ref=head_ref,
                    status=status,
                    old_path=cur_file["old_path"],
                    new_path=cur_file["new_path"],
                    old_start=old_start,
                    new_start=new_start,
                    new_count=new_count,
                    is_synthetic=False,
                ),
                "context_before": [],
                "context_after": [],
                "lines": [],
            }
            i += 1
            continue

        if cur_hunk is not None:
            if line.startswith("+"):
                cur_hunk["lines"].append(
                    {
                        "kind": "add",
                        "old_line": None,
                        "new_line": new_ln,
                        "content": line[1:],
                    }
                )
                cur_hunk["additions"] += 1
                new_ln += 1
            elif line.startswith("-"):
                cur_hunk["lines"].append(
                    {
                        "kind": "del",
                        "old_line": old_ln,
                        "new_line": None,
                        "content": line[1:],
                    }
                )
                cur_hunk["deletions"] += 1
                old_ln += 1
            elif line.startswith(" "):
                cur_hunk["lines"].append(
                    {
                        "kind": "ctx",
                        "old_line": old_ln,
                        "new_line": new_ln,
                        "content": line[1:],
                    }
                )
                old_ln += 1
                new_ln += 1
            elif line.startswith("\\"):
                cur_hunk["lines"].append(
                    {
                        "kind": "meta",
                        "old_line": None,
                        "new_line": None,
                        "content": line,
                    }
                )
            elif line == "":
                cur_hunk["lines"].append(
                    {
                        "kind": "ctx",
                        "old_line": old_ln,
                        "new_line": new_ln,
                        "content": "",
                    }
                )
                old_ln += 1
                new_ln += 1
            else:
                cur_hunk["lines"].append(
                    {
                        "kind": "meta",
                        "old_line": None,
                        "new_line": None,
                        "content": line,
                    }
                )

        i += 1

    finalize_file()
    return files, hunks
