# analyzers/market_environment_analyzer.py
from typing import List, Dict, Any, Optional, Tuple
import re

from .base_analyzer import BasePageAnalyzer, _extract_page_number_from_text

try:
    # Optional dependency (recommended). If missing, we fall back to a simple heuristic.
    import language_tool_python  # type: ignore
    _LT_AVAILABLE = True
except Exception:
    print("Failed to import the tool")
    _LT_AVAILABLE = False


NUM_ONLY = re.compile(r'^\s*\d+\s*$')


class MarketEnvironmentAnalyzer(BasePageAnalyzer):
    """
    Analyzer for 'market_environment_content' pages.

    Validations:
      1) Page-number parity + (only-if-both) sequence (matches your current rule).
      2) Grammar/spelling checks on draft text.
         - Uses LanguageTool if available.
         - Falls back to a conservative heuristic if not.
    """

    def __init__(self):
        self.page_type = 'market_environment_content'
        self._tool = None
        if _LT_AVAILABLE:
            # Lazy-init LanguageTool; keep English US by default
            try:
                self._tool = language_tool_python.LanguageToolPublicAPI('en-US')  # public API
            except Exception:
                # Fallback to local JVM version if the public API fails / rate-limited
                try:
                    self._tool = language_tool_python.LanguageTool('en-US')
                except Exception:
                    self._tool = None

    async def analyze(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        draft_pages,      # list[int] or int
        previous_pages,   # list[int] or int
        **kwargs
    ) -> List[Dict[str, Any]]:
        differences: List[Dict[str, Any]] = []

        # ---- Structured logging (mirrors Title / TOC style) ----
        print(f"\n=== MARKET ENVIRONMENT ANALYSIS ===")
        print(f"Draft elements: {len(draft_elements)}, Previous elements: {len(previous_elements)}")
        print(f"DEBUG: draft_pages={draft_pages}, type={type(draft_pages)}")
        print(f"DEBUG: previous_pages={previous_pages}, type={type(previous_pages)}")
        print(f"DEBUG: expected_page_no={draft_pages}")

        draft_page_no = self._first_page_no(draft_pages)
        # previous_page_no = self._first_page_no(previous_pages)  # not needed beyond logging

        # 1) Page-number parity + sequence (only if both show a number)
        pn_diffs = self._check_page_numbering_parity_and_sequence(
            draft_elements,
            previous_elements,
            expected_page_no=draft_page_no
        )
        differences.extend(pn_diffs)
        if pn_diffs:
            print(f"📑 Page numbering checks produced {len(pn_diffs)} issue(s)")
        else:
            print(f"✅ Page numbering validation passed for market environment page(s)")

        # 2) Grammar/spelling on draft page text
        grammar_issues = self._run_grammar_check(draft_elements, draft_pages)
        differences.extend(grammar_issues)
        if grammar_issues:
            print(f"✏️ Grammar validation found {len(grammar_issues)} issue(s)")
        else:
            print(f"✅ Grammar validation passed with no issues")

        # Summary
        print(f"Found {len(differences)} total market environment issues for batch AI analysis")
        for diff in differences:
            desc = diff.get('raw_difference') or diff.get('description') or ''
            anchor_page = getattr(diff.get('draft_element') or {}, 'page', None)
            print(f"  - {diff.get('type', 'unknown')}: {desc}"
                  f"{'' if anchor_page is None else f' [anchored page={anchor_page}]'}")

        return differences

    # ----------------- Grammar / spelling -----------------

    def _run_grammar_check(self, draft_elements: List[Any], draft_pages) -> List[Dict[str, Any]]:
        """
        Run grammar/spelling checks on the draft text.
        - If LanguageTool is available, use it.
        - Otherwise, run a minimal heuristic checker.
        Returns differences anchored to the best draft element for each finding.
        """
        text, spans = self._concatenate_with_spans(draft_elements)
        if not text.strip():
            return []

        if self._tool:
            try:
                matches = self._tool.check(text)
            except Exception:
                matches = []
        else:
            matches = self._fallback_matches(text)

        diffs: List[Dict[str, Any]] = []
        for m in matches:
            # language_tool_python Match object: offset, errorLength, message, ruleId, replacements[]
            try:
                offset = getattr(m, 'offset', None)
                length = getattr(m, 'errorLength', None)
                message = getattr(m, 'message', '') or 'Grammar/style issue'
                rule_id = getattr(m, 'ruleId', 'LT_RULE')
                replacements = getattr(m, 'replacements', [])
            except Exception:
                # Fallback for our synthetic matches
                offset = m.get('offset')
                length = m.get('errorLength')
                message = m.get('message', 'Grammar/style issue')
                rule_id = m.get('ruleId', 'HEURISTIC')
                replacements = m.get('replacements', [])

            if offset is None or length is None:
                continue

            # Map offset to the element that contains this range
            el = self._element_for_offset(spans, offset, length)
            if el is None:
                # If we can't resolve, anchor to a sensible large text element
                el = self._best_text_element(draft_elements)

            suggestion = ''
            if isinstance(replacements, list) and len(replacements) > 0:
                # Use top 1-2 suggestions if short
                sample = ', '.join([r for r in replacements[:2]])
                if sample:
                    suggestion = f" Suggestion: {sample}"

            raw_excerpt = text[offset: offset + length]
            # Determine type label
            tlabel = 'grammar_issue'
            if rule_id and 'MORFOLOGIK_RULE' in str(rule_id).upper():
                tlabel = 'spelling_issue'

            diffs.append({
                'type': tlabel,
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': None,
                'raw_difference': f"{message}{suggestion} (excerpt: \"{raw_excerpt}\")",
                'category': 'content',
                'severity': 'low',
                'draft_element': el,
                'ai_hint': {
                    'ruleId': rule_id,
                    'offset': offset,
                    'length': length
                }
            })

        return diffs

    def _fallback_matches(self, text: str) -> List[Dict[str, Any]]:
        """
        Very conservative, offline fallback:
          - Flag ALL-CAPS words longer than 3 chars (often acronyms, so low severity).
          - Flag repeated punctuation like '??', '!!', '...'
          - Flag 'teh' -> 'the' common misspelling
        Produces a list shaped like language_tool_python matches.
        """
        matches: List[Dict[str, Any]] = []

        # repeated punctuation
        for m in re.finditer(r'(\?{2,}|!{2,}|\.{3,})', text):
            matches.append({
                'offset': m.start(),
                'errorLength': m.end() - m.start(),
                'message': 'Repeated punctuation',
                'ruleId': 'HEURISTIC_PUNCT_REP',
                'replacements': []
            })

        # common misspelling
        for m in re.finditer(r'\bteh\b', text, flags=re.IGNORECASE):
            matches.append({
                'offset': m.start(),
                'errorLength': m.end() - m.start(),
                'message': 'Possible misspelling of “the”',
                'ruleId': 'HEURISTIC_THE',
                'replacements': ['the']
            })

        # ALL-CAPS words (exclude short 2-3 letter common acronyms by length rule)
        for m in re.finditer(r'\b[A-Z]{4,}\b', text):
            matches.append({
                'offset': m.start(),
                'errorLength': m.end() - m.start(),
                'message': 'All-caps word; verify if acronym is intended',
                'ruleId': 'HEURISTIC_ALLCAPS',
                'replacements': []
            })

        return matches

    # ----------------- Page-number logic (parity + sequence) -----------------

    def _check_page_numbering_parity_and_sequence(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        *,
        expected_page_no: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Your rule:
          - If previous shows a page number, draft must also show one.
          - If previous shows NO page number, draft must also NOT show one.
          - Only if BOTH pages show a number do we validate draft's number
            against expected_page_no (sequence check).
        """
        diffs: List[Dict[str, Any]] = []

        draft_num, draft_num_el = self._find_page_number_value_and_element(draft_elements)
        prev_num,  prev_num_el  = self._find_page_number_value_and_element(previous_elements)

        if prev_num is None and draft_num is not None:
            diffs.append({
                'type': 'unexpected_page_number',
                'severity': 'info',
                'description': 'Draft shows a page number but previous did not.',
                'page_type': self.page_type,
                'category': 'structure',
                'draft_element': draft_num_el,
                'previous_element': prev_num_el,
            })
            return diffs

        if prev_num is not None and draft_num is None:
            diffs.append({
                'type': 'missing_page_number',
                'severity': 'warning',
                'description': 'Draft is missing a page number that existed in the previous version.',
                'page_type': self.page_type,
                'category': 'structure',
                'draft_element': draft_num_el,
                'previous_element': prev_num_el,
            })
            return diffs

        if prev_num is None and draft_num is None:
            # parity satisfied — no sequence check
            return diffs

        # Both have a number → optionally run sequence check (expected_page_no).
        if expected_page_no is not None and draft_num != expected_page_no:
            diffs.append({
                'type': 'page_number_sequence_error',
                'severity': 'warning',
                'description': f'Page displays {draft_num}, expected {expected_page_no}.',
                'page_type': self.page_type,
                'category': 'structure',
                'draft_element': draft_num_el,
                'previous_element': prev_num_el,
                'details': {
                    'draft_number': draft_num,
                    'expected_number': expected_page_no
                }
            })

        return diffs

    def _find_page_number_value_and_element(
        self, elements: List[Any]
    ) -> Tuple[Optional[int], Optional[Any]]:
        """Return (page_number_value, element) if any element looks like a page number."""
        for el in elements or []:
            txt = (getattr(el, 'content', '') or '').strip()
            n = _extract_page_number_from_text(txt)
            if n is not None:
                return n, el
        return None, None

    # ----------------- Text/anchor helpers -----------------

    def _concatenate_with_spans(self, elements: List[Any]) -> Tuple[str, List[Tuple[int, int, Any]]]:
        """
        Join element contents into one string with single-space separators, and
        return (text, spans), where spans = list of (start_offset, end_offset, element).
        """
        pieces: List[str] = []
        spans: List[Tuple[int, int, Any]] = []
        cursor = 0

        for el in elements or []:
            txt = (getattr(el, 'content', '') or '')
            t = txt.strip()
            # Skip empty / numeric-only (likely page numbers)
            if not t or NUM_ONLY.match(t):
                continue

            start = cursor
            pieces.append(t)
            cursor += len(t)
            end = cursor
            spans.append((start, end, el))

            # Add a space separator between elements in the flat text
            pieces.append(' ')
            cursor += 1

        return ''.join(pieces).rstrip(), spans

    def _element_for_offset(
        self,
        spans: List[Tuple[int, int, Any]],
        offset: int,
        length: int
    ) -> Optional[Any]:
        """
        Given a (global) offset+length in the concatenated text, return the element whose span
        contains the majority of that range.
        """
        target_start = offset
        target_end = offset + max(0, length)

        best_el = None
        best_overlap = 0

        for (start, end, el) in spans:
            # overlap of [start, end) with [target_start, target_end)
            overlap = max(0, min(end, target_end) - max(start, target_start))
            if overlap > best_overlap:
                best_overlap = overlap
                best_el = el

        return best_el

    def _best_text_element(self, elements: List[Any]) -> Optional[Any]:
        """Fallback: choose the largest text element (by bbox area *and* text length)."""
        best = None
        best_score = -1.0
        for el in elements or []:
            txt = (getattr(el, 'content', '') or '').strip()
            if not txt:
                continue
            try:
                pos = getattr(el, 'position', None)
                area = (pos.width * pos.height) if pos else 0.0
            except Exception:
                area = 0.0
            score = len(txt) + 0.001 * area
            if score > best_score:
                best = el
                best_score = score
        return best

    # ----------------- misc helpers -----------------

    def _first_page_no(self, pages) -> Optional[int]:
        """Accept int or list[int]; return the first page number (1-based)."""
        if pages is None:
            return None
        if isinstance(pages, int):
            return pages
        if isinstance(pages, (list, tuple)) and pages:
            return pages[0]
        return None
