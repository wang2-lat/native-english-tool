"""Tests for the detection and replacement engine."""

import sys
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent.parent))

from engine.detector import analyze_text
from engine.replacer import apply_fixes


class TestWordDetection:
    def test_detects_ai_words(self):
        result = analyze_text("We need to delve into this and leverage our resources.")
        originals = [i.original.lower() for i in result.issues]
        assert any("delve" in o for o in originals)  # "delve into" as phrase or "delve" as word
        assert "leverage" in originals

    def test_detects_grandiose_descriptors(self):
        result = analyze_text("This is a meticulous and multifaceted approach.")
        originals = [i.original.lower() for i in result.issues]
        assert "meticulous" in originals
        assert "multifaceted" in originals

    def test_detects_formal_verbs(self):
        result = analyze_text("We must commence the endeavor immediately.")
        originals = [i.original.lower() for i in result.issues]
        assert "commence" in originals
        assert "endeavor" in originals

    def test_detects_stiff_transitions(self):
        result = analyze_text("Moreover, we should furthermore consider this.")
        originals = [i.original.lower() for i in result.issues]
        assert "moreover" in originals
        assert "furthermore" in originals

    def test_clean_text_has_no_word_issues(self):
        result = analyze_text("I looked into the problem and figured it out pretty quickly.")
        word_issues = [i for i in result.issues if i.type == "word"]
        assert len(word_issues) == 0


class TestPhraseDetection:
    def test_detects_filler_phrases(self):
        result = analyze_text("It is worth noting that in today's fast-paced world, technology matters.")
        originals = [i.original.lower() for i in result.issues if i.type == "phrase"]
        assert any("worth noting" in o for o in originals)
        assert any("fast-paced world" in o for o in originals)

    def test_detects_redundant_phrases(self):
        result = analyze_text("We did this in order to improve and due to the fact that it was needed.")
        originals = [i.original.lower() for i in result.issues if i.type == "phrase"]
        assert any("in order to" in o for o in originals)
        assert any("due to the fact that" in o for o in originals)

    def test_detects_ai_cliches_regex(self):
        result = analyze_text("Education plays a significant role in shaping the future.")
        originals = [i.original.lower() for i in result.issues if i.type == "phrase"]
        assert any("plays a significant role in" in o for o in originals)

    def test_phrase_priority_over_words(self):
        """Phrases should take priority — words within matched phrases should not be double-flagged."""
        result = analyze_text("It is worth noting that we should utilize resources.")
        # "utilize" should be detected as a word issue
        # But words inside "it is worth noting that" should not be separately flagged
        phrase_issues = [i for i in result.issues if i.type == "phrase"]
        word_issues = [i for i in result.issues if i.type == "word"]
        assert len(phrase_issues) >= 1
        assert any(i.original.lower() == "utilize" for i in word_issues)


class TestContractions:
    def test_detects_missing_contractions_casual(self):
        result = analyze_text("It is important and we do not know.", formality="casual")
        contraction_issues = [i for i in result.issues if i.type == "contraction"]
        originals = [i.original.lower() for i in contraction_issues]
        assert "it is" in originals
        assert "do not" in originals

    def test_no_contraction_warnings_formal(self):
        result = analyze_text("It is important and we do not know.", formality="formal")
        contraction_issues = [i for i in result.issues if i.type == "contraction"]
        assert len(contraction_issues) == 0


class TestFixAll:
    def test_fix_all_basic(self):
        text = "We utilize this to facilitate growth."
        result = analyze_text(text)
        fixed = apply_fixes(text, result.issues)
        assert "use" in fixed.lower()

    def test_fix_preserves_case(self):
        text = "Utilize the resources."
        result = analyze_text(text)
        fixed = apply_fixes(text, result.issues)
        # First word should be capitalized
        assert fixed[0].isupper()

    def test_fix_redundant_phrase(self):
        text = "We did this in order to help."
        result = analyze_text(text)
        fixed = apply_fixes(text, result.issues)
        assert "in order to" not in fixed
        assert "to" in fixed.lower()

    def test_fix_all_dirty_text(self):
        text = "We must delve into the multifaceted landscape to leverage our robust capabilities."
        result = analyze_text(text)
        fixed = apply_fixes(text, result.issues)
        assert "delve" not in fixed.lower()
        assert "multifaceted" not in fixed.lower()
        assert "leverage" not in fixed.lower()


class TestScoring:
    def test_clean_scores_higher(self):
        clean = "I looked into the problem and figured it out pretty quickly."
        dirty = "We must delve into the multifaceted landscape to leverage our robust capabilities."
        clean_score = analyze_text(clean).summary.score
        dirty_score = analyze_text(dirty).summary.score
        assert clean_score > dirty_score

    def test_perfect_text_high_score(self):
        text = "I checked the report and found a few mistakes."
        result = analyze_text(text)
        assert result.summary.score >= 90

    def test_ai_text_low_score(self):
        text = ("We must delve into the multifaceted landscape to leverage our robust "
                "capabilities and facilitate seamless integration. Moreover, it is worth "
                "noting that we need to utilize comprehensive strategies in order to "
                "foster innovation.")
        result = analyze_text(text)
        assert result.summary.score < 50


class TestEdgeCases:
    def test_empty_text(self):
        result = analyze_text("")
        assert result.summary.total_issues == 0
        assert result.summary.score == 100.0

    def test_single_word(self):
        result = analyze_text("Hello")
        assert result.summary.total_issues == 0

    def test_no_crash_on_special_chars(self):
        result = analyze_text("This costs $100 — really! @user #hashtag")
        assert result is not None

    def test_word_count(self):
        text = "one two three four five"
        result = analyze_text(text)
        assert result.summary.word_count == 5


class TestSecurity:
    """Security-focused tests."""

    def test_xss_payload_not_in_output(self):
        """XSS payloads in input should not produce executable HTML in issue fields."""
        xss = '<script>alert("xss")</script> We leverage this to facilitate growth.'
        result = analyze_text(xss)
        for issue in result.issues:
            assert "<script>" not in issue.original
            for r in issue.replacements:
                assert "<script>" not in r
            assert "<script>" not in issue.explanation

    def test_large_input_does_not_hang(self):
        """Engine should handle large input without hanging (ReDoS guard)."""
        import time
        # 10k words — should still finish in < 5 seconds
        big_text = ("We leverage robust capabilities. " * 2500)
        start = time.time()
        result = analyze_text(big_text)
        elapsed = time.time() - start
        assert elapsed < 5.0, f"Took {elapsed:.1f}s — possible ReDoS"
        assert result.summary.word_count > 0

    def test_adversarial_regex_input(self):
        """Adversarial strings designed to exploit regex backtracking."""
        import time
        # Repeated pattern that could cause catastrophic backtracking
        evil = "a" * 1000 + "!" + "a" * 1000
        start = time.time()
        result = analyze_text(evil)
        elapsed = time.time() - start
        assert elapsed < 3.0, f"Regex backtracking: took {elapsed:.1f}s"

    def test_null_bytes_and_control_chars(self):
        """Input with null bytes and control characters should not crash."""
        text = "We leverage\x00 this to \x01facilitate\x02 growth."
        result = analyze_text(text)
        assert result is not None

    def test_unicode_edge_cases(self):
        """Unicode edge cases: emoji, CJK, RTL."""
        text = "We leverage this \U0001f600 to facilitate \u200b growth \u202e test."
        result = analyze_text(text)
        assert result is not None
        originals = [i.original.lower() for i in result.issues]
        assert "leverage" in originals

    def test_severity_values_are_valid(self):
        """All issues should have valid severity values."""
        text = ("We must delve into the multifaceted landscape to leverage our robust "
                "capabilities and facilitate seamless integration.")
        result = analyze_text(text)
        valid = {"high", "medium", "low"}
        for issue in result.issues:
            assert issue.severity in valid, f"Invalid severity: {issue.severity}"

    def test_replacement_offsets_are_valid(self):
        """Issue start/end offsets must be within text bounds and non-negative."""
        text = "We utilize this in order to facilitate comprehensive growth."
        result = analyze_text(text)
        for issue in result.issues:
            assert issue.start >= 0
            assert issue.end <= len(text)
            assert issue.start < issue.end
            assert text[issue.start:issue.end].lower() == issue.original.lower() or issue.type == "contraction"


class TestAPIValidation:
    """Tests for API-level input validation (via Pydantic models)."""

    def test_pydantic_rejects_oversized_text(self):
        from pydantic import ValidationError
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from app import AnalyzeRequest, MAX_TEXT_LENGTH

        # Should accept normal text
        req = AnalyzeRequest(text="Hello world", formality="casual")
        assert req.text == "Hello world"

        # Should reject oversized text
        try:
            AnalyzeRequest(text="x" * (MAX_TEXT_LENGTH + 1), formality="casual")
            assert False, "Should have raised ValidationError"
        except ValidationError:
            pass

    def test_pydantic_rejects_empty_text(self):
        from pydantic import ValidationError
        from app import AnalyzeRequest
        try:
            AnalyzeRequest(text="", formality="casual")
            assert False, "Should have raised ValidationError"
        except ValidationError:
            pass

    def test_pydantic_rejects_invalid_formality(self):
        from pydantic import ValidationError
        from app import AnalyzeRequest
        try:
            AnalyzeRequest(text="hello", formality="evil_value")
            assert False, "Should have raised ValidationError"
        except ValidationError:
            pass

    def test_pydantic_accepts_valid_formality(self):
        from app import AnalyzeRequest
        for f in ["casual", "formal", "auto"]:
            req = AnalyzeRequest(text="hello", formality=f)
            assert req.formality == f

    def test_llm_request_rejects_oversized_sentence(self):
        from pydantic import ValidationError
        from app import LLMRewriteRequest, MAX_SENTENCE_LENGTH
        try:
            LLMRewriteRequest(sentence="x" * (MAX_SENTENCE_LENGTH + 1))
            assert False, "Should have raised ValidationError"
        except ValidationError:
            pass
