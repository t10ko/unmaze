"""Render prose with inline code and concept links."""

from __future__ import annotations

import re
from typing import Any

from unmaze.markup import esc
from unmaze.plan.concepts import BRACKET_CONCEPT_RE, normalize_concept_id


PROSE_TOKEN_RE = re.compile(r"\[\[([^\]]+)\]\]|`([^`\n]+)`")
SENTENCE_BREAK_RE = re.compile(r"[.!?](?:\s|$)|\n")


def fmt_prose(value: Any, concept_lookup: dict[str, str] | None = None) -> str:
    """Escape prose safely while turning semantic `[[concept-id|phrase]]` and `` `Term` `` into clickable links.

    Deduplicates repeated mentions of the exact same concept within a single sentence
    (preferring explicit `[[concept-id|phrase]]` tags over implicit backtick aliases in the
    same sentence), while resetting at every sentence boundary so every new sentence, bullet,
    table cell, caption, or highlight note stays clickable.
    """
    if value is None:
        return ""
    text = str(value)
    lookup = concept_lookup or {}

    # Split into (sentence_chunk, delimiter) pairs so explicit `[[cid|...]]` inside a sentence
    # takes priority over an earlier implicit `` `alias` `` in that same sentence.
    parts = re.split(r"([.!?](?:\s|$)|\n)", text)
    out: list[str] = []
    for chunk_idx in range(0, len(parts), 2):
        sent = parts[chunk_idx]
        delim = parts[chunk_idx + 1] if chunk_idx + 1 < len(parts) else ""
        explicit_cids_in_sent: set[str] = set()
        for bm in BRACKET_CONCEPT_RE.finditer(sent):
            raw_b = bm.group(1).strip().split("|", 1)[0].strip()
            norm_b = normalize_concept_id(raw_b)
            resolved = lookup.get(norm_b) or lookup.get(raw_b.lower())
            if resolved:
                explicit_cids_in_sent.add(resolved)

        seen_in_sentence: set[str] = set()
        pos = 0
        for m in PROSE_TOKEN_RE.finditer(sent):
            start, end = m.span()
            if start > pos:
                out.append(esc(sent[pos:start]))
            if m.group(1) is not None:
                raw_ref = m.group(1).strip()
                if "|" in raw_ref:
                    cid_part, label_part = raw_ref.split("|", 1)
                    cid_key = normalize_concept_id(cid_part)
                    display = label_part.strip()
                else:
                    cid_key = normalize_concept_id(raw_ref)
                    display = raw_ref
                is_code_lbl = display.startswith("`") and display.endswith("`") and len(display) > 2
                if is_code_lbl:
                    display = display[1:-1]
                cid = lookup.get(cid_key) or lookup.get(raw_ref.split("|", 1)[0].strip().lower())
                if cid and cid not in seen_in_sentence:
                    seen_in_sentence.add(cid)
                    cls = "concept-link concept-link-code" if is_code_lbl else "concept-link"
                    out.append(
                        f'<button type="button" class="{cls}" data-concept="{esc(cid)}">'
                        f"{esc(display)}</button>"
                    )
                elif is_code_lbl:
                    out.append(f'<code class="inline-code">{esc(display)}</code>')
                else:
                    out.append(esc(display))
            else:
                code_txt = m.group(2)
                key_low = code_txt.strip().lower()
                cid = lookup.get(key_low) or lookup.get(key_low.removesuffix("()"))
                if cid and cid not in seen_in_sentence and cid not in explicit_cids_in_sent:
                    seen_in_sentence.add(cid)
                    out.append(
                        f'<button type="button" class="concept-link concept-link-code" data-concept="{esc(cid)}">'
                        f"{esc(code_txt)}</button>"
                    )
                else:
                    out.append(f'<code class="inline-code">{esc(code_txt)}</code>')
            pos = end

        if pos < len(sent):
            out.append(esc(sent[pos:]))
        if delim:
            out.append(esc(delim))
    return "".join(out)


CONCEPT_LINK_HTML_RE = re.compile(
    r'<button type="button" class="(concept-link(?: concept-link-code)?)" data-concept="([^"]+)">(.*?)</button>',
    re.DOTALL,
)


def dedupe_concept_links(panel_html: str) -> str:
    """Keep only the first clickable mention of each concept per panel (step or overview).

    Later mentions in the same panel render as plain text (or plain inline code), so a step
    doesn't turn every other phrase into a link. The chips row and modals stay untouched.
    """
    seen: set[str] = set()

    def _repl(m: re.Match[str]) -> str:
        cls, cid, label = m.group(1), m.group(2), m.group(3)
        if cid not in seen:
            seen.add(cid)
            return m.group(0)
        return f'<code class="inline-code">{label}</code>' if "concept-link-code" in cls else label

    return CONCEPT_LINK_HTML_RE.sub(_repl, panel_html)
