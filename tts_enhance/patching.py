"""Anchored find/replace patches that tolerate CRLF/LF and are safe to apply twice."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

PENDING = "pending"
ALREADY = "already applied"
CHANGED = "mod changed"


class PatchError(Exception):
    """A patch's expected text isn't there (the mod changed), so nothing was applied."""


@dataclass(frozen=True)
class Patch:
    find: str          # "\n" line endings; converted to the target's style when matching
    replace: str
    count: int = 1


def _line_ending_after(text: str, index: int) -> str:
    j = text.find("\n", index)
    return "\r\n" if j > 0 and text[j - 1] == "\r" else "\n"


def check_patch(target: str, patch: Patch) -> tuple[str, str | None, str | None]:
    """(status, find text as it appears in target, replace text in the same line-ending style)."""
    for nl in ("\r\n", "\n"):
        f = patch.find.replace("\n", nl)
        r = patch.replace.replace("\n", nl)
        if f in r:  # insertion: the replacement keeps the anchor, so look for it outside the new text
            if r in target and f not in target.replace(r, "\0"):
                return ALREADY, None, None
        elif r in target and f not in target:  # trim, delete or swap
            return ALREADY, None, None
    for nl in ("\r\n", "\n"):
        f = patch.find.replace("\n", nl)
        n = target.count(f)
        if n == 0:
            continue
        if n != patch.count:
            return CHANGED, None, None
        if "\n" not in patch.find:  # one-line anchor: use the ending of the line it sits on
            nl = _line_ending_after(target, target.index(f))
        return PENDING, f, patch.replace.replace("\n", nl)
    return CHANGED, None, None


def apply_patches(target: str, patches: Sequence[Patch]) -> tuple[str, list[str]]:
    """Apply every patch or none. Returns (new text, status per patch)."""
    plan = []
    for i, p in enumerate(patches, 1):
        status, f, r = check_patch(target, p)
        if status == CHANGED:
            raise PatchError(f"patch {i}: expected text not found exactly {p.count} time(s)")
        plan.append((status, f, r))
    out = target
    for status, f, r in plan:
        if status == PENDING:
            out = out.replace(f, r)
    for i, ((status, _, _), p) in enumerate(zip(plan, patches), 1):
        if status == PENDING and check_patch(out, p)[0] != ALREADY:
            raise PatchError(f"patch {i}: overlaps another patch in the same enhancement")
    return out, [s for s, _, _ in plan]
