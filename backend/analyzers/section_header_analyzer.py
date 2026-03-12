# analyzers/section_header_analyzer.py
import re
from difflib import SequenceMatcher
from typing import List, Dict, Any, Optional, Tuple
from .base_analyzer import BasePageAnalyzer, _extract_page_number_from_text

NUM_ONLY = re.compile(r'^\s*\d+\s*$')

class SectionHeaderAnalyzer(BasePageAnalyzer):
    """
    Validates a 'section_header' page:
      1) Page-numbering parity vs previous (and sequence if both show a number).
      2) Section title consistency (Draft vs Previous), tolerant to case/punctuation.
    """
    def __init__(self):
        self.page_type = 'section_header'

    async def analyze(
        self,
        draft_elements,
        previous_elements,
        draft_pages,                   # int or [int]
        previous_pages,                # int or [int]
        **kwargs
    ) -> List[Dict[str, Any]]:
        differences: List[Dict[str, Any]] = []

        # ---------- Logging (match title page style) ----------
        print(f"\n=== SECTION HEADER ANALYSIS ===")
        print(f"Draft elements: {len(draft_elements)}, Previous elements: {len(previous_elements)}")
        print(f"DEBUG: draft_pages={draft_pages}, type={type(draft_pages)}")
        print(f"DEBUG: previous_pages={previous_pages}, type={type(previous_pages)}")

        draft_page_no = self._first_page_no(draft_pages)
        previous_page_no = self._first_page_no(previous_pages)
        print(f"DEBUG: expected_page_no={[draft_page_no] if draft_page_no is not None else None}")
        # ------------------------------------------------------

        # --- 1) Page-numbering parity & (optional) sequence check
        page_num_diffs = self._check_page_numbering_parity_and_sequence(
            draft_elements, previous_elements, expected_page_no=draft_page_no
        )
        for d in page_num_diffs:
            # Anchor to the detected page-number element if we have one; otherwise, best-effort anchor
            if d.get('draft_element') is None and draft_elements:
                d['draft_element'] = draft_elements[0]
            if d.get('previous_element') is None and previous_elements:
                d['previous_element'] = previous_elements[0]
        differences.extend(page_num_diffs)

        # --- 2) Title extraction & comparison
        draft_title, draft_title_el = self._extract_section_title(draft_elements)
        prev_title, prev_title_el   = self._extract_section_title(previous_elements)

        print("DEBUG: extracted titles →",
              f"draft={repr(draft_title)} (el={getattr(draft_title_el, 'id', None)}) ;",
              f"previous={repr(prev_title)} (el={getattr(prev_title_el, 'id', None)})")

        if draft_title is None and prev_title is None:
            differences.append({
                'type': 'missing_section_title',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': 'No obvious section title found on either draft or previous page.',
                'category': 'content',
                'severity': 'info',
                'draft_element': draft_title_el,
                'previous_element': prev_title_el,
            })
        elif draft_title is None and prev_title is not None:
            differences.append({
                'type': 'missing_section_title',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': f'Missing section title on draft; previous shows "{prev_title}".',
                'category': 'content',
                'severity': 'warning',
                'draft_element': draft_title_el,
                'previous_element': prev_title_el,
            })
        elif draft_title is not None and prev_title is None:
            differences.append({
                'type': 'unexpected_section_title',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': f'Draft has a section title "{draft_title}" but previous did not.',
                'category': 'content',
                'severity': 'info',
                'draft_element': draft_title_el,
                'previous_element': prev_title_el,
            })
        else:
            # Both titles exist — compare normalized forms
            norm_draft = self._normalize(draft_title)
            norm_prev  = self._normalize(prev_title)
            print(f"DEBUG: normalized titles → draft={repr(norm_draft)} ; previous={repr(norm_prev)}")

            if norm_draft != norm_prev:
                sim = SequenceMatcher(None, norm_prev, norm_draft).ratio()
                differences.append({
                    'type': 'section_title_mismatch',
                    'page_type': self.page_type,
                    'draft_pages': draft_pages,
                    'previous_pages': previous_pages,
                    'raw_difference': f'Section title differs: "{prev_title}" → "{draft_title}" (similarity: {sim:.2f})',
                    'category': 'content',
                    'severity': 'warning',
                    'draft_element': draft_title_el,
                    'previous_element': prev_title_el,
                    'similarity': sim
                })

        # ---------- Summary logging ----------
        print(f"Found {len(differences)} section header issues for batch AI analysis")
        for diff in differences:
            desc = diff.get('raw_difference') or diff.get('description') or ''
            print(f"  - {diff.get('type', 'unknown')}: {desc}")
        # ------------------------------------

        return differences

    # ---------- helpers ----------

    def _first_page_no(self, pages) -> Optional[int]:
        """Accept int or list[int] and return the first page number (1-based)."""
        if pages is None:
            return None
        if isinstance(pages, int):
            return pages
        if isinstance(pages, (list, tuple)) and pages:
            return pages[0]
        return None

    def _normalize(self, text: str) -> str:
        """Lowercase, collapse whitespace, drop punctuation for robust comparisons."""
        if not text:
            return ''
        t = ' '.join(text.split()).lower()
        t = re.sub(r'[^\w\s]', '', t)
        return t.strip()

    def _extract_section_title(self, elements) -> Tuple[Optional[str], Optional[Any]]:
        """
        Heuristic: pick the 'best' non-numeric, non-empty text element as the section title.
        Strategy:
          - Ignore elements that are purely numbers (page numbers).
          - Prefer longer strings.
          - If multiple candidates, choose the one with larger bounding box.
        """
        best_el = None
        best_score = -1.0
        best_text = None

        for el in elements or []:
            txt = (getattr(el, 'content', '') or '').strip()
            if not txt:
                continue
            if NUM_ONLY.match(txt):
                # looks like a page number token
                continue

            # score: length + small bump for bigger boxes (if available)
            length_score = len(txt)
            try:
                pos = getattr(el, 'position', None)
                size_score = (pos.height * 0.02 if pos and getattr(pos, 'height', None) else 0.0) \
                           + (pos.width  * 0.01 if pos and getattr(pos, 'width',  None) else 0.0)
            except Exception:
                size_score = 0.0

            score = float(length_score) + float(size_score)
            if score > best_score:
                best_score = score
                best_el = el
                best_text = txt

        return (best_text, best_el)

    # ---- page number parity + sequence wrapper ----

    def _check_page_numbering_parity_and_sequence(
        self,
        draft_elements,
        previous_elements,
        *,
        expected_page_no: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Rule:
          - If previous shows a page number, draft must also show one.
          - If previous shows NO page number, draft must also NOT show one.
          - Only if BOTH pages show a number do we validate the displayed number
            against expected_page_no (sequence check).
        """
        diffs: List[Dict[str, Any]] = []

        draft_num, draft_num_el = self._find_page_number_value_and_element(draft_elements)
        prev_num,  prev_num_el  = self._find_page_number_value_and_element(previous_elements)

        print(f"DEBUG: page-number detection → draft={draft_num}; previous={prev_num}")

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

        # Both either have it or both don't.
        if prev_num is None and draft_num is None:
            print("DEBUG: page-number parity satisfied (neither shows a number); skipping sequence check.")
            return diffs

        # Both have a number → optionally run sequence check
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
        self, elements
    ) -> Tuple[Optional[int], Optional[Any]]:
        """Scan elements for a token that looks like a page number and return (value, element)."""
        for el in elements or []:
            txt = (getattr(el, 'content', '') or '').strip()
            n = _extract_page_number_from_text(txt)
            if n is not None:
                return n, el
        return None, None
