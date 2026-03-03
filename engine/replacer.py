"""Replacement engine — applies fixes from back to front to preserve offsets."""

from .detector import Issue


def _match_case(original: str, replacement: str) -> str:
    """Match the case of the replacement to the original text."""
    if not original or not replacement:
        return replacement
    if original[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def apply_fixes(text: str, issues: list[Issue]) -> str:
    """
    Apply all suggested fixes to the text.

    Replaces from back to front so character offsets remain valid.
    Uses the first replacement option for each issue.
    Skips issues with empty replacements (document-level warnings).

    Args:
        text: Original text.
        issues: List of Issue objects from analyze_text().

    Returns:
        Modified text with all fixes applied.
    """
    # Filter to issues that have actual text replacements and valid offsets
    fixable = [i for i in issues if i.replacements and i.replacements[0] is not None and i.start >= 0]

    # Sort by start position descending (back to front)
    fixable.sort(key=lambda i: i.start, reverse=True)

    result = text
    for issue in fixable:
        replacement = issue.replacements[0]

        # Skip empty string replacements for phrases — they mean "delete"
        # but we still apply them (replace with empty)
        replacement = _match_case(issue.original, replacement)

        before = result[:issue.start]
        after = result[issue.end:]

        # Handle spacing when replacement is empty (deletion)
        if replacement == "":
            # Clean up double spaces and leading spaces after punctuation
            result = before.rstrip() + " " + after.lstrip()
            result = result.strip()
        else:
            result = before + replacement + after

    # Clean up any double spaces
    while "  " in result:
        result = result.replace("  ", " ")

    return result.strip()
