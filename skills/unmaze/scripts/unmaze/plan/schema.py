"""Layer, callout and diagram labels shared by validation and rendering."""

from __future__ import annotations


VALID_LAYERS = {
    "contracts": {"order": 1, "label": "Contracts & Shapes", "short": "Contracts"},
    "core": {"order": 2, "label": "Core Logic", "short": "Core"},
    "wiring": {"order": 3, "label": "Wiring", "short": "Wiring"},
    "verification": {"order": 4, "label": "Tests & Verification", "short": "Tests"},
}

VALID_CALLOUT_KINDS = {
    "decision": {"label": "Decision", "symbol": "◈"},
    "assumption": {"label": "Verify AI Assumption", "symbol": "⚠"},
    "risk": {"label": "Watch Out", "symbol": "!"},
    "question": {"label": "Question", "symbol": "?"},
}

VALID_NODE_STATUS = {"unchanged", "modified", "added", "removed"}
VALID_ANNOTATION_KINDS = {"circle", "arrow", "box"}
VALID_VISUAL_ROLES = {"before", "after"}
