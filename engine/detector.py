"""Core detection engine — three-pass scanning for non-native English patterns."""

import json
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

DICT_DIR = Path(__file__).parent.parent / "dictionary"


@dataclass
class Issue:
    type: str  # "word" | "phrase" | "contraction" | "structural"
    start: int
    end: int
    original: str
    replacements: list[str]
    category: str
    severity: str  # "high" | "medium" | "low"
    explanation: str


@dataclass
class DocumentWarning:
    type: str = "document_warning"
    id: str = ""
    message: str = ""
    severity: str = "low"


@dataclass
class Summary:
    total_issues: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    score: float = 100.0
    word_count: int = 0
    categories: dict = field(default_factory=dict)


@dataclass
class AnalysisResult:
    issues: list[Issue] = field(default_factory=list)
    warnings: list[DocumentWarning] = field(default_factory=list)
    summary: Summary = field(default_factory=Summary)


def _load_json(filename: str):
    with open(DICT_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)


# Load dictionaries once at module level
_words_dict = _load_json("words.json")
_phrases_dict = _load_json("phrases.json")
_patterns_dict = _load_json("patterns.json")

# Build word lookup
_word_lookup: dict[str, dict] = {}
for entry in _words_dict:
    _word_lookup[entry["word"].lower()] = entry

# Pre-compile phrase patterns
_phrase_patterns: list[tuple[re.Pattern, dict]] = []
for entry in _phrases_dict:
    if entry.get("regex"):
        pattern = re.compile(entry["phrase"], re.IGNORECASE)
    else:
        # Escape the phrase for literal matching, with word boundaries
        escaped = re.escape(entry["phrase"])
        pattern = re.compile(r"\b" + escaped + r"\b", re.IGNORECASE)
    _phrase_patterns.append((pattern, entry))

# Pre-compile contraction patterns
_contraction_patterns: list[tuple[re.Pattern, dict]] = []
for entry in _patterns_dict["contractions"]:
    escaped = re.escape(entry["full"])
    pattern = re.compile(r"\b" + escaped + r"\b", re.IGNORECASE)
    _contraction_patterns.append((pattern, entry))


def _pass1_phrases(text: str) -> list[Issue]:
    """Pass 1: Scan for phrase-level matches (highest priority)."""
    issues = []
    for pattern, entry in _phrase_patterns:
        for match in pattern.finditer(text):
            issues.append(Issue(
                type="phrase",
                start=match.start(),
                end=match.end(),
                original=match.group(),
                replacements=list(entry["replacements"]),
                category=entry["category"],
                severity=entry["severity"],
                explanation=entry["note"],
            ))

    # Resolve overlaps: keep longest match when intervals overlap
    issues.sort(key=lambda i: (i.start, -(i.end - i.start)))
    filtered = []
    last_end = -1
    for issue in issues:
        if issue.start >= last_end:
            filtered.append(issue)
            last_end = issue.end
    return filtered


def _pass2_words(text: str, phrase_intervals: list[tuple[int, int]]) -> list[Issue]:
    """Pass 2: Scan individual words, skipping regions covered by phrase matches."""
    issues = []
    # Find all word tokens with their positions
    for match in re.finditer(r"\b[a-zA-Z]+\b", text):
        word = match.group().lower()
        start, end = match.start(), match.end()

        # Skip if this word falls within a phrase match interval
        in_phrase = False
        for ps, pe in phrase_intervals:
            if start >= ps and end <= pe:
                in_phrase = True
                break
        if in_phrase:
            continue

        if word in _word_lookup:
            entry = _word_lookup[word]
            issues.append(Issue(
                type="word",
                start=start,
                end=end,
                original=match.group(),
                replacements=list(entry["replacements"]),
                category=entry["category"],
                severity=entry["severity"],
                explanation=entry["note"],
            ))
    return issues


def _pass3_structural(text: str, formality: str = "casual") -> tuple[list[Issue], list[DocumentWarning]]:
    """Pass 3: Structural analysis — contractions, patterns, document-level checks."""
    issues = []
    warnings = []
    words = text.split()
    word_count = len(words)

    # Contraction detection (only in casual/auto mode)
    if formality in ("casual", "auto"):
        for pattern, entry in _contraction_patterns:
            for match in pattern.finditer(text):
                # Avoid matching inside words or contractions
                issues.append(Issue(
                    type="contraction",
                    start=match.start(),
                    end=match.end(),
                    original=match.group(),
                    replacements=[entry["contracted"]],
                    category="contraction",
                    severity=entry["severity"],
                    explanation=f"In casual writing, '{entry['contracted']}' sounds more natural than '{entry['full']}'",
                ))

    # Structural rules
    for rule in _patterns_dict["structural_rules"]:
        rule_id = rule["id"]

        if rule_id == "em_dash_overuse":
            count = text.count("—") + text.count("--")
            threshold = rule["threshold_per_500_words"]
            if word_count > 0 and count / max(word_count, 1) * 500 > threshold:
                warnings.append(DocumentWarning(
                    id=rule_id,
                    message=rule["message"].format(count=count, words=word_count),
                    severity=rule["severity"],
                ))

        elif rule_id == "paragraph_uniformity":
            paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
            if len(paragraphs) >= rule["min_paragraphs"]:
                lengths = [len(p.split()) for p in paragraphs]
                mean = statistics.mean(lengths)
                if mean > 0:
                    stdev = statistics.stdev(lengths) if len(lengths) > 1 else 0
                    cv = stdev / mean
                    if cv < rule["cv_threshold"]:
                        warnings.append(DocumentWarning(
                            id=rule_id,
                            message=rule["message"].format(cv=cv),
                            severity=rule["severity"],
                        ))

        elif rule_id == "triple_list_abuse":
            pattern = re.compile(rule["pattern"])
            count = len(pattern.findall(text))
            if count > rule["threshold"]:
                warnings.append(DocumentWarning(
                    id=rule_id,
                    message=rule["message"].format(count=count),
                    severity=rule["severity"],
                ))

        elif rule_id == "hedge_overuse":
            hedge_words = rule["words"]
            count = 0
            text_lower = text.lower()
            for hw in hedge_words:
                count += len(re.findall(r"\b" + re.escape(hw) + r"\b", text_lower))
            threshold = rule["threshold_per_500_words"]
            if word_count > 0 and count / max(word_count, 1) * 500 > threshold:
                warnings.append(DocumentWarning(
                    id=rule_id,
                    message=rule["message"].format(count=count, words=word_count),
                    severity=rule["severity"],
                ))

        elif rule_id == "repeated_sentence_starts":
            sentences = re.split(r"[.!?]+\s+", text)
            sentences = [s.strip() for s in sentences if s.strip()]
            min_consec = rule["min_consecutive"]
            i = 0
            while i < len(sentences) - min_consec + 1:
                first_word = sentences[i].split()[0].lower() if sentences[i].split() else ""
                consec = 1
                for j in range(i + 1, len(sentences)):
                    jw = sentences[j].split()[0].lower() if sentences[j].split() else ""
                    if jw == first_word:
                        consec += 1
                    else:
                        break
                if consec >= min_consec:
                    warnings.append(DocumentWarning(
                        id=rule_id,
                        message=rule["message"].format(count=consec, word=first_word),
                        severity=rule["severity"],
                    ))
                    i += consec
                else:
                    i += 1

    return issues, warnings


def _calculate_score(issues: list[Issue], word_count: int) -> float:
    """Calculate a 0-100 nativeness score."""
    severity_weights = {"high": 3, "medium": 1.5, "low": 0.5}
    penalty = sum(severity_weights.get(i.severity, 1) for i in issues)
    if word_count == 0:
        return 100.0
    score = max(0, 100 - (penalty / word_count * 100) * 8)
    return round(score, 1)


def _build_summary(issues: list[Issue], warnings: list[DocumentWarning], word_count: int) -> Summary:
    """Build summary statistics."""
    categories: dict[str, int] = {}
    high = medium = low = 0
    for issue in issues:
        cat = issue.category
        categories[cat] = categories.get(cat, 0) + 1
        if issue.severity == "high":
            high += 1
        elif issue.severity == "medium":
            medium += 1
        else:
            low += 1

    return Summary(
        total_issues=len(issues),
        high=high,
        medium=medium,
        low=low,
        score=_calculate_score(issues, word_count),
        word_count=word_count,
        categories=categories,
    )


def analyze_text(text: str, formality: str = "casual") -> AnalysisResult:
    """
    Analyze text for non-native English patterns.

    Args:
        text: The text to analyze.
        formality: "casual" | "formal" | "auto". Controls contraction suggestions.

    Returns:
        AnalysisResult with issues, warnings, and summary.
    """
    if not text.strip():
        return AnalysisResult()

    word_count = len(text.split())

    # Pass 1: Phrase scanning
    phrase_issues = _pass1_phrases(text)
    phrase_intervals = [(i.start, i.end) for i in phrase_issues]

    # Pass 2: Word scanning
    word_issues = _pass2_words(text, phrase_intervals)

    # Pass 3: Structural analysis
    structural_issues, warnings = _pass3_structural(text, formality)

    # Combine all issues, sorted by position
    all_issues = phrase_issues + word_issues + structural_issues
    all_issues.sort(key=lambda i: i.start)

    # Build summary
    summary = _build_summary(all_issues, warnings, word_count)

    return AnalysisResult(
        issues=all_issues,
        warnings=warnings,
        summary=summary,
    )
