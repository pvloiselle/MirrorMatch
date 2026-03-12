# analyzers/base_analyzer.py
import re
from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple

PAGE_NUM_PATTERNS = [
    re.compile(r"^\s*(?:page|pg|p\.?)\s*(\d{1,4})\s*$", re.IGNORECASE),   # "Page 7", "p 7"
    re.compile(r"^\s*(\d{1,4})\s*(?:/|of)\s*\d{1,4}\s*$", re.IGNORECASE), # "7/12", "7 of 12"
    re.compile(r"^\s*(\d{1,4})\s*$"),                                     # bare "7"
]

def _extract_page_number_from_text(txt: str) -> Optional[int]:
    t = (txt or "").strip()
    if not t:
        return None
    for pat in PAGE_NUM_PATTERNS:
        m = pat.match(t)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                return None
    return None


class BasePageAnalyzer:
    """
    Shared helpers. Public behavior preserved.
    Adds robust footer page-number detection used across all analyzers.
    Includes standardized quarter date validation.
    """
    page_type: str = "generic"

    # ---- Footer page-number helpers (portrait, 612pt tall) ----
    # If your pipeline rotates to portrait, these bands are correct.
    _FOOTER_Y_MIN = 520.0
    _FOOTER_Y_MAX = 612.0
    
    # ---- Quarter end dates for date validation ----
    _QUARTER_END_DATES = {
        1: (3, 31),   # Q1 ends March 31
        2: (6, 30),   # Q2 ends June 30
        3: (9, 30),   # Q3 ends September 30
        4: (12, 31),  # Q4 ends December 31
    }
    
    # ---- Date patterns for extraction ----
    _DATE_PATTERNS = [
        re.compile(r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}', re.IGNORECASE),
        re.compile(r'\d{1,2}/\d{1,2}/\d{4}'),
        re.compile(r'\d{4}-\d{2}-\d{2}'),
    ]

    def _footer_numbers(self, elements: List[Any]) -> List[Tuple[Any, int, float, float]]:
        """
        Return list of (element, value, x, y) for numeric-looking elements inside footer band.
        """
        out: List[Tuple[Any, int, float, float]] = []
        for el in elements or []:
            txt = (getattr(el, "content", "") or "").strip()
            if not txt.isdigit():
                continue
            pos = getattr(el, "position", None)
            if not pos:
                continue
            y = getattr(pos, "y", None)
            x = getattr(pos, "x", None)
            if y is None or x is None:
                continue
            if self._FOOTER_Y_MIN <= y <= self._FOOTER_Y_MAX:
                try:
                    out.append((el, int(txt), float(x), float(y)))
                except Exception:
                    continue
        return out

    def _choose_footer_page_number(self, elements: List[Any]) -> Optional[int]:
        """
        Choose a single page number using the "bottom-left" policy:
        - consider only numeric elements within footer band
        - pick the element with largest y (closest to bottom), ties broken by smallest x (leftmost)
        Returns the integer page number or None if not found.
        """
        cands = self._footer_numbers(elements)
        if not cands:
            return None
        cands.sort(key=lambda it: (-it[3], it[2]))  # (-y, x)
        return cands[0][1]

    def _extra_footer_numbers(self, elements: List[Any]) -> List[Any]:
        """
        Return any additional numeric elements in the footer band that are NOT the chosen page number.
        """
        cands = self._footer_numbers(elements)
        if len(cands) <= 1:
            return []
        cands.sort(key=lambda it: (-it[3], it[2]))
        winner_el = cands[0][0]
        return [el for (el, _, _, _) in cands[1:] if el is not winner_el]

    # ---- Legacy helpers (preserve signatures) ----

    def _check_page_numbering_consistency(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        draft_pages,      # kept for signature compatibility; not used here
        previous_pages,   # kept for signature compatibility; not used here
        *,
        expected_page_no: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Policy:
        - Presence mirror (previous is source of truth)
        - Optional sequence check vs expected_page_no when both display a number
        Uses robust footer detection for extracting page numbers.
        """
        differences: List[Dict[str, Any]] = []

        draft_num = self._extract_page_number(draft_elements)
        prev_num  = self._extract_page_number(previous_elements)

        draft_has = draft_num is not None
        prev_has  = prev_num  is not None

        # Presence mirror
        if prev_has and not draft_has:
            differences.append({
                'type': 'missing_page_number',
                'severity': 'warning',
                'description': 'Draft is missing a page number (previous version had one).',
                'page_type': self.page_type,
                'recommendation': 'Add a page number to mirror the previous version.'
            })
        elif not prev_has and draft_has:
            differences.append({
                'type': 'unexpected_page_number',
                'severity': 'info',
                'description': 'Draft shows a page number, but previous version did not.',
                'page_type': self.page_type,
                'recommendation': 'Remove the page number (or confirm this change is intentional).'
            })

        # Sequence check (only if both show numbers and caller supplies expectation)
        if draft_has and prev_has and expected_page_no is not None:
            if draft_num != expected_page_no:
                differences.append({
                    'type': 'page_number_sequence_error',
                    'severity': 'warning',
                    'description': f'Draft page shows number {draft_num}, but expected {expected_page_no} based on document sequence.',
                    'page_type': self.page_type,
                    'recommendation': f'Update the displayed page number to {expected_page_no}.'
                })

        return differences

    def _extract_page_number(self, elements: List[Any]) -> Optional[int]:
        """
        Overridden to use footer policy globally.
        If no footer-number candidate, fall back to textual patterns anywhere.
        """
        n = self._choose_footer_page_number(elements)
        if n is not None:
            return n

        # Fallback: scan any element (legacy behavior)
        for elem in elements or []:
            content = getattr(elem, 'content', '') or ''
            v = _extract_page_number_from_text(str(content))
            if v is not None:
                return v
        return None

    def _has_page_number(self, elements: List[Any]) -> bool:
        """True if any element looks like a page number."""
        return self._extract_page_number(elements) is not None

    # ---- Date validation helpers ----

    def _extract_date(self, elements: List[Any]) -> Tuple[Optional[str], Optional[Any]]:
        """
        Extract first date-like string from elements.
        Returns (date_string, element) tuple.
        """
        for el in elements or []:
            txt = str(getattr(el, 'content', '') or '')
            for pattern in self._DATE_PATTERNS:
                match = pattern.search(txt)
                if match:
                    return match.group(0), el
        return None, None

    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Parse date string into datetime object."""
        if not date_str:
            return None
        date_formats = [
            '%B %d, %Y',    # June 30, 2023
            '%b %d, %Y',    # Jun 30, 2023
            '%m/%d/%Y',     # 6/30/2023
            '%Y-%m-%d',     # 2023-06-30
        ]
        for fmt in date_formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except (ValueError, AttributeError):
                continue
        return None

    def _validate_quarter_date(
        self,
        elements: List[Any],
        quarter_info: Dict[str, Any],
        *,
        tolerance_days: int = 5,
    ) -> Optional[Dict[str, Any]]:
        """
        Validate that a date on the page aligns with expected quarter (±tolerance days).
        
        Args:
            elements: Page elements to search for date
            quarter_info: Dict with 'quarter' (1-4) and 'year' keys
            tolerance_days: Allowed deviation from quarter end date (default 5)
        
        Returns:
            None if date validates successfully, or a difference dict if validation fails.
        """
        # Extract date from page
        date_str, date_el = self._extract_date(elements)
        if not date_str:
            return {
                'type': 'date_missing',
                'page_type': self.page_type,
                'category': 'data',
                'raw_difference': f'Could not find a date on the {self.page_type} page to validate against selected quarter.',
                'draft_element': elements[0] if elements else None,
                'significance': 'high',
            }

        # Parse the date
        parsed_date = self._parse_date(date_str)
        if not parsed_date:
            return {
                'type': 'date_parse_error',
                'page_type': self.page_type,
                'category': 'data',
                'raw_difference': f'Could not parse date "{date_str}" on {self.page_type} page.',
                'draft_element': date_el,
                'significance': 'high',
            }

        # Validate quarter_info
        q = int(quarter_info.get('quarter', 0) or 0)
        y = int(quarter_info.get('year', 0) or 0)
        if q not in (1, 2, 3, 4) or y <= 0:
            return None  # Invalid quarter_info; skip validation

        # Calculate expected quarter end date
        q_month, q_day = self._QUARTER_END_DATES[q]
        expected_date = datetime(y, q_month, q_day)
        delta_days = abs((parsed_date - expected_date).days)

        # Check if within tolerance
        if delta_days <= tolerance_days:
            return None  # Date validates successfully

        # Date is outside tolerance
        return {
            'type': 'date_misalignment',
            'page_type': self.page_type,
            'category': 'data',
            'raw_difference': (
                f'Date "{date_str}" on {self.page_type} page does not align with Q{q} {y} '
                f'(expected ~{expected_date.strftime("%B %d, %Y")}, Δ={delta_days}d).'
            ),
            'draft_element': date_el,
            'significance': 'high',
            'date_details': {
                'found_date': date_str,
                'parsed_date': parsed_date.isoformat(),
                'expected_date': expected_date.isoformat(),
                'quarter': q,
                'year': y,
                'days_difference': delta_days,
            },
        }
