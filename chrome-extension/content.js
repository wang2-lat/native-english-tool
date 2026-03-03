/**
 * Content script — handles in-page text analysis,
 * highlighting, tooltips, and the floating results panel.
 */

(function () {
  'use strict';

  let tooltip = null;
  let panel = null;
  let currentHighlights = [];

  // ---- Tooltip ----

  function ensureTooltip() {
    if (tooltip) return tooltip;
    tooltip = document.createElement('div');
    tooltip.className = 'net-tooltip';
    document.body.appendChild(tooltip);

    document.addEventListener('click', (e) => {
      if (!e.target.closest('.net-tooltip') && !e.target.closest('.net-highlight')) {
        tooltip.classList.remove('visible');
      }
    });
    return tooltip;
  }

  function showTooltip(el, issue) {
    const tip = ensureTooltip();
    const catLabel = issue.category.replace(/_/g, ' ');

    let repsHtml = issue.replacements.map(r => {
      if (r === '') {
        return `<button class="net-rep-btn delete" data-rep="">Remove</button>`;
      }
      return `<button class="net-rep-btn" data-rep="${r.replace(/"/g, '&quot;')}">${r}</button>`;
    }).join('');

    tip.innerHTML = `
      <div class="net-cat">${catLabel} · ${issue.severity}</div>
      <div class="net-explain">${issue.explanation}</div>
      <div class="net-replacements">${repsHtml}</div>
    `;

    // Position
    const rect = el.getBoundingClientRect();
    let left = rect.left;
    let top = rect.bottom + 6;
    if (left + 360 > window.innerWidth) left = window.innerWidth - 370;
    if (left < 10) left = 10;
    if (top + 180 > window.innerHeight) top = rect.top - 180;

    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
    tip.classList.add('visible');

    // Handle replacement clicks
    tip.querySelectorAll('.net-rep-btn').forEach(btn => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const rep = btn.dataset.rep;
        applyReplacementToElement(el, rep, issue);
        tip.classList.remove('visible');
      };
    });
  }

  function applyReplacementToElement(el, replacement, issue) {
    // Match case
    if (replacement && issue.original[0] === issue.original[0].toUpperCase()) {
      replacement = replacement[0].toUpperCase() + replacement.slice(1);
    }

    if (replacement === '') {
      // Remove the element and clean up whitespace
      const parent = el.parentNode;
      const text = document.createTextNode(' ');
      parent.replaceChild(text, el);
      parent.normalize();
    } else {
      const text = document.createTextNode(replacement);
      el.parentNode.replaceChild(text, el);
      el.parentNode.normalize();
    }
  }

  // ---- Panel ----

  function ensurePanel() {
    if (panel) return panel;
    panel = document.createElement('div');
    panel.className = 'net-panel';
    panel.innerHTML = `
      <div class="net-panel-header">
        <h3>Native English Tool</h3>
        <button class="net-panel-close">&times;</button>
      </div>
      <div class="net-panel-body"></div>
    `;
    document.body.appendChild(panel);
    panel.querySelector('.net-panel-close').onclick = () => {
      panel.classList.remove('visible');
      removeAllHighlights();
    };
    return panel;
  }

  function showPanel(result) {
    const p = ensurePanel();
    const body = p.querySelector('.net-panel-body');
    const s = result.summary;

    let scoreColor = '#30d158';
    if (s.score < 50) scoreColor = '#f44336';
    else if (s.score < 75) scoreColor = '#ff9800';

    let issueListHtml = result.issues
      .filter(i => i.type !== 'structural')
      .slice(0, 30)
      .map(i => `
        <li class="net-issue-item" data-start="${i.start}" data-end="${i.end}">
          <span class="net-issue-original">${i.original}</span>
          <span class="net-issue-arrow">&rarr;</span>
          <span class="net-issue-replacement">${i.replacements[0] || '(remove)'}</span>
        </li>
      `).join('');

    let warningsHtml = result.warnings.map(w =>
      `<div class="net-warning-item">${w.message}</div>`
    ).join('');

    body.innerHTML = `
      <div class="net-panel-score">
        <div>
          <div class="net-score-number" style="color:${scoreColor}">${Math.round(s.score)}</div>
          <div class="net-score-label">Nativeness Score</div>
        </div>
        <div class="net-severity-row">
          <span><span class="net-sev-dot high"></span>${s.high} high</span>
          <span><span class="net-sev-dot medium"></span>${s.medium} medium</span>
          <span><span class="net-sev-dot low"></span>${s.low} low</span>
        </div>
      </div>
      ${s.total_issues > 0 ? `<ul class="net-issue-list">${issueListHtml}</ul>` : '<p style="color:#30d158;font-size:13px;">Looks great! No issues found.</p>'}
      ${warningsHtml}
    `;

    p.classList.add('visible');
  }

  // ---- Highlighting ----

  function removeAllHighlights() {
    for (const el of currentHighlights) {
      if (el.parentNode) {
        const text = document.createTextNode(el.textContent);
        el.parentNode.replaceChild(text, el);
        el.parentNode.normalize();
      }
    }
    currentHighlights = [];
  }

  /**
   * Analyze selected text or a textarea/input content
   */
  function analyzeSelection(text) {
    if (!text || !text.trim()) return;

    const result = window.NativeEnglish.analyzeText(text, 'casual');
    showPanel(result);
  }

  /**
   * Analyze and highlight text within an editable element (textarea, contenteditable)
   */
  function analyzeEditable(element) {
    let text = '';
    if (element.tagName === 'TEXTAREA' || element.tagName === 'INPUT') {
      text = element.value;
    } else if (element.isContentEditable) {
      text = element.innerText;
    }
    if (!text.trim()) return;

    const result = window.NativeEnglish.analyzeText(text, 'casual');
    showPanel(result);
  }

  // ---- Message handling from background/popup ----

  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg.action === 'analyze-selection') {
      analyzeSelection(msg.text);
      sendResponse({ ok: true });
    } else if (msg.action === 'analyze-page-selection') {
      const sel = window.getSelection();
      if (sel && sel.toString().trim()) {
        analyzeSelection(sel.toString());
      }
      sendResponse({ ok: true });
    } else if (msg.action === 'analyze-text') {
      // From popup
      const result = window.NativeEnglish.analyzeText(msg.text, msg.formality || 'casual');
      sendResponse(result);
    } else if (msg.action === 'fix-all') {
      const result = window.NativeEnglish.analyzeText(msg.text, msg.formality || 'casual');
      const fixed = window.NativeEnglish.applyFixes(msg.text, result.issues);
      sendResponse({ fixed });
    }
    return true; // async response
  });

})();
