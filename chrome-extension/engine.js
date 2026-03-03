/**
 * Native English Detection Engine (JavaScript port)
 * Three-pass scanning: phrases -> words -> structural
 */

// Build word lookup map
const WORD_LOOKUP = {};
for (const entry of WORDS_DICT) {
  WORD_LOOKUP[entry.word.toLowerCase()] = entry;
}

// Pre-compile phrase patterns
const PHRASE_PATTERNS = PHRASES_DICT.map(entry => {
  let pattern;
  if (entry.regex) {
    pattern = new RegExp(entry.phrase, 'gi');
  } else {
    const escaped = entry.phrase.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    pattern = new RegExp('\\b' + escaped + '\\b', 'gi');
  }
  return { pattern, entry };
});

// Pre-compile contraction patterns
const CONTRACTION_PATTERNS = PATTERNS_DICT.contractions.map(entry => {
  const escaped = entry.full.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = new RegExp('\\b' + escaped + '\\b', 'gi');
  return { pattern, entry };
});

/**
 * Pass 1: Scan for phrase-level matches
 */
function scanPhrases(text) {
  const issues = [];

  for (const { pattern, entry } of PHRASE_PATTERNS) {
    pattern.lastIndex = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      issues.push({
        type: 'phrase',
        start: match.index,
        end: match.index + match[0].length,
        original: match[0],
        replacements: [...entry.replacements],
        category: entry.category,
        severity: entry.severity,
        explanation: entry.note,
      });
    }
  }

  // Sort by start position, then by length descending (prefer longer matches)
  issues.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));

  // Remove overlaps: keep longest match
  const filtered = [];
  let lastEnd = -1;
  for (const issue of issues) {
    if (issue.start >= lastEnd) {
      filtered.push(issue);
      lastEnd = issue.end;
    }
  }
  return filtered;
}

/**
 * Pass 2: Scan individual words, skip phrase-covered regions
 */
function scanWords(text, phraseIntervals) {
  const issues = [];
  const wordPattern = /\b[a-zA-Z]+\b/g;
  let match;

  while ((match = wordPattern.exec(text)) !== null) {
    const word = match[0].toLowerCase();
    const start = match.index;
    const end = match.index + match[0].length;

    // Skip if inside a phrase match
    let inPhrase = false;
    for (const [ps, pe] of phraseIntervals) {
      if (start >= ps && end <= pe) {
        inPhrase = true;
        break;
      }
    }
    if (inPhrase) continue;

    const entry = WORD_LOOKUP[word];
    if (entry) {
      issues.push({
        type: 'word',
        start,
        end,
        original: match[0],
        replacements: [...entry.replacements],
        category: entry.category,
        severity: entry.severity,
        explanation: entry.note,
      });
    }
  }
  return issues;
}

/**
 * Pass 3: Structural analysis
 */
function scanStructural(text, formality) {
  const issues = [];
  const warnings = [];
  const words = text.split(/\s+/).filter(w => w.length > 0);
  const wordCount = words.length;

  // Contraction detection
  if (formality === 'casual' || formality === 'auto') {
    for (const { pattern, entry } of CONTRACTION_PATTERNS) {
      pattern.lastIndex = 0;
      let match;
      while ((match = pattern.exec(text)) !== null) {
        issues.push({
          type: 'contraction',
          start: match.index,
          end: match.index + match[0].length,
          original: match[0],
          replacements: [entry.contracted],
          category: 'contraction',
          severity: entry.severity,
          explanation: `In casual writing, '${entry.contracted}' sounds more natural than '${entry.full}'`,
        });
      }
    }
  }

  // Structural rules
  for (const rule of PATTERNS_DICT.structural_rules) {
    if (rule.id === 'em_dash_overuse') {
      const count = (text.match(/—/g) || []).length + (text.match(/--/g) || []).length;
      if (wordCount > 0 && count / Math.max(wordCount, 1) * 500 > rule.threshold_per_500_words) {
        warnings.push({
          type: 'document_warning',
          id: rule.id,
          message: rule.message.replace('{count}', count).replace('{words}', wordCount),
          severity: rule.severity,
        });
      }
    } else if (rule.id === 'paragraph_uniformity') {
      const paragraphs = text.split(/\n\n+/).map(p => p.trim()).filter(p => p.length > 0);
      if (paragraphs.length >= rule.min_paragraphs) {
        const lengths = paragraphs.map(p => p.split(/\s+/).length);
        const mean = lengths.reduce((a, b) => a + b, 0) / lengths.length;
        if (mean > 0) {
          const variance = lengths.reduce((a, b) => a + (b - mean) ** 2, 0) / lengths.length;
          const stdev = Math.sqrt(variance);
          const cv = stdev / mean;
          if (cv < rule.cv_threshold) {
            warnings.push({
              type: 'document_warning',
              id: rule.id,
              message: rule.message.replace('{cv}', cv.toFixed(2)),
              severity: rule.severity,
            });
          }
        }
      }
    } else if (rule.id === 'triple_list_abuse') {
      const pat = new RegExp(rule.pattern, 'g');
      const count = (text.match(pat) || []).length;
      if (count > rule.threshold) {
        warnings.push({
          type: 'document_warning',
          id: rule.id,
          message: rule.message.replace('{count}', count),
          severity: rule.severity,
        });
      }
    } else if (rule.id === 'hedge_overuse') {
      let count = 0;
      const textLower = text.toLowerCase();
      for (const hw of rule.words) {
        const pat = new RegExp('\\b' + hw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b', 'g');
        count += (textLower.match(pat) || []).length;
      }
      if (wordCount > 0 && count / Math.max(wordCount, 1) * 500 > rule.threshold_per_500_words) {
        warnings.push({
          type: 'document_warning',
          id: rule.id,
          message: rule.message.replace('{count}', count).replace('{words}', wordCount),
          severity: rule.severity,
        });
      }
    } else if (rule.id === 'repeated_sentence_starts') {
      const sentences = text.split(/[.!?]+\s+/).map(s => s.trim()).filter(s => s.length > 0);
      let i = 0;
      while (i < sentences.length - rule.min_consecutive + 1) {
        const firstWord = (sentences[i].split(/\s+/)[0] || '').toLowerCase();
        let consec = 1;
        for (let j = i + 1; j < sentences.length; j++) {
          const jw = (sentences[j].split(/\s+/)[0] || '').toLowerCase();
          if (jw === firstWord) consec++;
          else break;
        }
        if (consec >= rule.min_consecutive) {
          warnings.push({
            type: 'document_warning',
            id: rule.id,
            message: rule.message.replace('{count}', consec).replace('{word}', firstWord),
            severity: rule.severity,
          });
          i += consec;
        } else {
          i++;
        }
      }
    }
  }

  return { issues, warnings };
}

/**
 * Calculate nativeness score (0-100)
 */
function calculateScore(issues, wordCount) {
  const weights = { high: 3, medium: 1.5, low: 0.5 };
  const penalty = issues.reduce((sum, i) => sum + (weights[i.severity] || 1), 0);
  if (wordCount === 0) return 100;
  return Math.max(0, Math.round((100 - (penalty / wordCount * 100) * 8) * 10) / 10);
}

/**
 * Main analysis function
 */
function analyzeText(text, formality = 'casual') {
  if (!text.trim()) {
    return { issues: [], warnings: [], summary: { total_issues: 0, high: 0, medium: 0, low: 0, score: 100, word_count: 0, categories: {} } };
  }

  const wordCount = text.split(/\s+/).filter(w => w.length > 0).length;

  // Pass 1
  const phraseIssues = scanPhrases(text);
  const phraseIntervals = phraseIssues.map(i => [i.start, i.end]);

  // Pass 2
  const wordIssues = scanWords(text, phraseIntervals);

  // Pass 3
  const { issues: structIssues, warnings } = scanStructural(text, formality);

  // Combine and sort
  const allIssues = [...phraseIssues, ...wordIssues, ...structIssues].sort((a, b) => a.start - b.start);

  // Summary
  const categories = {};
  let high = 0, medium = 0, low = 0;
  for (const issue of allIssues) {
    categories[issue.category] = (categories[issue.category] || 0) + 1;
    if (issue.severity === 'high') high++;
    else if (issue.severity === 'medium') medium++;
    else low++;
  }

  return {
    issues: allIssues,
    warnings,
    summary: {
      total_issues: allIssues.length,
      high, medium, low,
      score: calculateScore(allIssues, wordCount),
      word_count: wordCount,
      categories,
    },
  };
}

/**
 * Apply all fixes (back to front)
 */
function applyFixes(text, issues) {
  const fixable = issues
    .filter(i => i.replacements && i.replacements.length > 0 && i.start >= 0)
    .sort((a, b) => b.start - a.start);

  let result = text;
  for (const issue of fixable) {
    let replacement = issue.replacements[0];
    // Match case
    if (replacement && issue.original[0] === issue.original[0].toUpperCase()) {
      replacement = replacement[0].toUpperCase() + replacement.slice(1);
    }

    const before = result.substring(0, issue.start);
    const after = result.substring(issue.end);

    if (replacement === '') {
      result = before.trimEnd() + ' ' + after.trimStart();
    } else {
      result = before + replacement + after;
    }
  }

  return result.replace(/  +/g, ' ').trim();
}

// Export for use in other scripts
if (typeof window !== 'undefined') {
  window.NativeEnglish = { analyzeText, applyFixes };
}
