import re
from datetime import datetime
from difflib import SequenceMatcher
from typing import Optional, Tuple
from .base_analyzer import BasePageAnalyzer

class TableOfContentsAnalyzer(BasePageAnalyzer):
    def __init__(self):
        self.page_type = 'table_of_contents'

    async def analyze(
        self,
        draft_elements,
        previous_elements,
        draft_pages,
        previous_pages,
        title_page_quarter_info=None,
        all_document_pages=None,
        page_classifications=None
    ):
        """
        Analyze table of contents page

        Args:
            title_page_quarter_info: Dict with 'quarter' and 'year' from title page analysis
            all_document_pages: List[List[DocumentElement]] for cross-referencing section headers
            page_classifications: Dict[int, str] mapping page numbers -> classified type
        """
        differences = []

        print(f"\n=== TABLE OF CONTENTS ANALYSIS ===")
        print(f"Draft elements: {len(draft_elements)}, Previous elements: {len(previous_elements)}")
        print(f"DEBUG: all_document_pages provided: {all_document_pages is not None}")
        print(f"DEBUG: page_classifications provided: {page_classifications is not None}")
        if all_document_pages:
            print(f"DEBUG: Total document pages for validation: {len(all_document_pages)}")
        if page_classifications:
            section_header_pages = [p for p, t in page_classifications.items() if t == 'section_header']
            print(f"DEBUG: Pages classified as section_header: {section_header_pages}")

        # Page numbering consistency (convert list -> int for expected args)
        differences.extend(self._check_page_numbering_consistency(
            draft_elements,
            previous_elements,
            draft_pages[0] if isinstance(draft_pages, (list, tuple)) and draft_pages else draft_pages or 1,
            previous_pages[0] if isinstance(previous_pages, (list, tuple)) and previous_pages else previous_pages or 1,
            expected_page_no=2  # TOC is typically page 2
        ))

        # 1) Validate TOC date against quarter info
        if title_page_quarter_info:
            date_issue = self._validate_quarter_date(draft_elements, title_page_quarter_info)
            if date_issue:
                differences.append(date_issue)
        else:
            differences.append({
                'type': 'missing_quarter_info',
                'page_type': self.page_type,
                'raw_difference': 'Cannot validate TOC date without quarter information from title page',
                'category': 'data',
                'draft_element': draft_elements[0] if draft_elements else None,  # anchor to TOC page
            })

        # 2) Parse TOC entries
        draft_toc_entries = self._parse_toc_entries(draft_elements)
        previous_toc_entries = self._parse_toc_entries(previous_elements)

        print(f"DEBUG: Found {len(draft_toc_entries)} TOC entries")
        for entry in draft_toc_entries:
            print(f"  - '{entry['section']}' -> page {entry['page']} (TOC line page={entry['element'].page})")

        # 3) Validate referenced pages vs actual section headers
        if all_document_pages and page_classifications:
            page_ref_issues = self._validate_page_references(
                draft_toc_entries, all_document_pages, page_classifications
            )
            differences.extend(page_ref_issues)

        # 4) Structure deltas between draft & previous
        structure_issues = self._compare_toc_structure(
            draft_toc_entries, previous_toc_entries, draft_pages, previous_pages
        )
        differences.extend(structure_issues)

        # 5) NEW: Positioning deltas between draft & previous (anchors to TOC page)
        pos_issues = self._compare_toc_positioning(draft_toc_entries, previous_toc_entries)
        differences.extend(pos_issues)

        print(f"Found {len(differences)} table of contents issues")
        for diff in differences:
            desc = diff.get('raw_difference') or diff.get('description') or ''
            de = diff.get('draft_element')
            de_page = getattr(de, 'page', None) if de is not None else None
            print(f"  - {diff.get('type', 'unknown')}: {desc} [anchored TOC page={de_page}]")

        return differences

    # -------- Date validation --------

    def _validate_toc_date(self, draft_elements, quarter_info):
        """Validate that TOC date matches expected quarter end date (±5 days tolerance)."""
        differences = []

        # Extract date from TOC elements and find the actual date element
        toc_date, date_element = self._extract_toc_date_with_element(draft_elements)
        if not toc_date:
            differences.append({
                'type': 'missing_toc_date',
                'page_type': self.page_type,
                'raw_difference': 'Could not find date on table of contents page',
                'category': 'structure',
                'draft_element': draft_elements[0] if draft_elements else None,
            })
            return differences

        # Parse the extracted date
        parsed_date = self._parse_date(toc_date)
        if not parsed_date:
            differences.append({
                'type': 'invalid_toc_date_format',
                'page_type': self.page_type,
                'raw_difference': f'Could not parse TOC date: "{toc_date}"',
                'category': 'data',
                'draft_element': date_element or (draft_elements[0] if draft_elements else None),
            })
            return differences

        quarter_num = quarter_info.get('quarter')
        year = quarter_info.get('year')
        if not quarter_num or not year:
            differences.append({
                'type': 'missing_quarter_info',
                'page_type': self.page_type,
                'raw_difference': 'Cannot validate TOC date without quarter information from title page',
                'category': 'data',
                'draft_element': date_element or (draft_elements[0] if draft_elements else None),
            })
            return differences

        expected_month, expected_day = self.quarter_end_dates[quarter_num]
        expected_date = datetime(year, expected_month, expected_day)

        # Allow tolerance ±5 days (business day adjustments, etc.)
        tolerance_days = 5
        date_diff = abs((parsed_date - expected_date).days)

        if date_diff > tolerance_days:
            differences.append({
                'type': 'incorrect_toc_date',
                'page_type': self.page_type,
                'raw_difference': (
                    f'TOC date "{toc_date}" does not match expected Q{quarter_num} {year} end date. '
                    f'Expected around {expected_date.strftime("%B %d, %Y")}, found {parsed_date.strftime("%B %d, %Y")} '
                    f'(difference: {date_diff} days)'
                ),
                'category': 'data',
                'date_details': {
                    'found_date': toc_date,
                    'parsed_date': parsed_date.isoformat(),
                    'expected_date': expected_date.isoformat(),
                    'quarter': quarter_num,
                    'year': year,
                    'days_difference': date_diff
                },
                'draft_element': date_element,
            })

        return differences

    def _extract_toc_date_with_element(self, elements):
        """Extract date-like string from TOC elements and return (date_string, element)."""
        date_patterns = [
            r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}',
            r'\d{1,2}/\d{1,2}/\d{4}',
            r'\d{4}-\d{2}-\d{2}'
        ]
        for element in elements:
            content = element.content.strip()
            for pattern in date_patterns:
                match = re.search(pattern, content, re.IGNORECASE)
                if match:
                    return match.group(0), element
        return None, None

    def _parse_date(self, date_str):
        """Parse date string into datetime object."""
        date_formats = [
            '%B %d, %Y',    # June 30, 2023
            '%b %d, %Y',    # Jun 30, 2023
            '%m/%d/%Y',     # 6/30/2023
            '%Y-%m-%d'      # 2023-06-30
        ]
        for fmt in date_formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return None

    # -------- TOC parsing --------

    def _parse_toc_entries(self, elements):
        """Parse table of contents entries (section name and page number)."""
        entries = []
        toc_pattern = r'^(.+?)\s*\.{2,}\s*(\d+)\s*$'  # "Name .... 12"

        for element in elements:
            content = element.content.strip()
            match = re.match(toc_pattern, content)
            if match:
                section_name = match.group(1).strip()
                page_number = int(match.group(2))
                entries.append({
                    'section': section_name,
                    'page': page_number,
                    'element': element,        # TOC line element (has .page of TOC page)
                    'raw_content': content
                })

        return entries

    # -------- Cross-reference & structure --------

    def _validate_page_references(self, toc_entries, all_document_pages, page_classifications):
        """Validate that TOC page references match actual section headers in document."""
        differences = []

        for entry in toc_entries:
            section_name = entry['section']
            claimed_page = entry['page']
            toc_line_el = entry['element']  # DocumentElement with .page (TOC page)

            # Check if claimed page exists
            if claimed_page > len(all_document_pages):
                differences.append({
                    'type': 'invalid_page_reference',
                    'page_type': self.page_type,
                    'toc_entry': entry,
                    'raw_difference': (
                        f'TOC references page {claimed_page} for "{section_name}", '
                        f'but document only has {len(all_document_pages)} pages'
                    ),
                    'category': 'data',
                    'draft_element': toc_line_el,   # anchor to TOC page
                    'page_details': {
                        'section': section_name,
                        'toc_page_claimed': claimed_page,
                        'actual_page_found': None
                    }
                })
                continue

            # Find actual page where header appears
            actual_page, header_element = self._find_section_page(
                section_name, all_document_pages, page_classifications
            )

            if actual_page is None:
                differences.append({
                    'type': 'missing_section_header',
                    'page_type': self.page_type,
                    'toc_entry': entry,
                    'raw_difference': f'TOC lists "{section_name}" but section header not found in document',
                    'category': 'content',
                    'draft_element': toc_line_el,
                    'page_details': {
                        'section': section_name,
                        'toc_page_claimed': claimed_page,
                        'actual_page_found': None
                    },
                    'matched_header_element': header_element  # optional metadata
                })
            elif actual_page != claimed_page:
                differences.append({
                    'type': 'incorrect_page_reference',
                    'page_type': self.page_type,
                    'toc_entry': entry,
                    'raw_difference': (
                        f'TOC claims "{section_name}" is on page {claimed_page}, '
                        f'but section header found on page {actual_page}'
                    ),
                    'category': 'data',
                    'page_details': {
                        'section': section_name,
                        'toc_page_claimed': claimed_page,
                        'actual_page_found': actual_page
                    },
                    'draft_element': toc_line_el,
                    'matched_header_element': header_element  # optional metadata
                })

        return differences

    def _find_section_page(self, section_name, all_pages, page_classifications) -> Tuple[Optional[int], Optional[object]]:
        """Find page containing given section header; only search pages classified as 'section_header'.
        Returns (page_num, matched_element) or (None, None)."""
        normalized_target = self._normalize_text(section_name)

        for page_num, page_elements in enumerate(all_pages, 1):
            if page_classifications.get(page_num) != 'section_header':
                continue

            for element in page_elements:
                normalized_content = self._normalize_text(element.content)

                if normalized_target == normalized_content:
                    return page_num, element

                similarity = SequenceMatcher(None, normalized_target, normalized_content).ratio()
                if similarity > 0.9 and len(normalized_content) > 10:
                    return page_num, element

        return None, None

    def _normalize_text(self, text):
        """Normalize text for comparison (remove extra whitespace, punctuation)."""
        if not text:
            return ""
        normalized = ' '.join(text.split()).lower()
        normalized = re.sub(r'[^\w\s]', '', normalized)
        return normalized.strip()

    def _compare_toc_structure(self, draft_entries, previous_entries, draft_pages, previous_pages):
        """Compare TOC structure between draft and previous versions."""
        differences = []

        # Section count difference
        if len(draft_entries) != len(previous_entries):
            differences.append({
                'type': 'toc_section_count_mismatch',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': (
                    f'TOC section count differs: Draft has {len(draft_entries)} sections, '
                    f'Previous has {len(previous_entries)} sections'
                ),
                'category': 'structure',
                'draft_element': draft_entries[0]['element'] if draft_entries else None,  # anchor to TOC page
            })

        # Section name changes (pairwise by order)
        draft_sections = [e['section'] for e in draft_entries]
        previous_sections = [e['section'] for e in previous_entries]

        for i, (draft_section, previous_section) in enumerate(zip(draft_sections, previous_sections)):
            if draft_section != previous_section:
                differences.append({
                    'type': 'toc_section_name_change',
                    'page_type': self.page_type,
                    'draft_pages': draft_pages,
                    'previous_pages': previous_pages,
                    'section_index': i,
                    'raw_difference': f'TOC section {i+1} name changed: "{previous_section}" → "{draft_section}"',
                    'category': 'content',
                    'draft_element': draft_entries[i]['element'] if i < len(draft_entries) else (draft_entries[0]['element'] if draft_entries else None),
                })

        return differences

    # -------- NEW: Positioning checks --------

    def _compare_toc_positioning(self, draft_entries, previous_entries):
        """
        Compare TOC line positions between draft and previous versions.
        Pairs entries by normalized section name; flags significant x/y shifts.
        Also adds optional intra-page consistency checks on the draft TOC.
        """
        differences = []

        # thresholds in PDF points (tune if needed)
        X_THRESH = 6.0
        Y_THRESH = 6.0

        def norm(s: str) -> str:
            s = (s or "").strip().lower()
            s = re.sub(r'\s+', ' ', s)
            s = re.sub(r'[^\w\s]', '', s)
            return s

        # Map previous by normalized section
        prev_by_key = {norm(e['section']): e for e in previous_entries}

        # Pair & compare absolute position
        for d_ent in draft_entries:
            key = norm(d_ent['section'])
            p_ent = prev_by_key.get(key)
            if not p_ent:
                continue  # structure/name deltas handled elsewhere

            d_el = d_ent.get('element')
            p_el = p_ent.get('element')
            if not d_el or not p_el or not getattr(d_el, 'position', None) or not getattr(p_el, 'position', None):
                continue

            dx = abs(d_el.position.x - p_el.position.x)
            dy = abs(d_el.position.y - p_el.position.y)

            if dx > X_THRESH or dy > Y_THRESH:
                differences.append({
                    'type': 'toc_line_position_shift',
                    'page_type': self.page_type,
                    'category': 'layout',
                    'section': d_ent['section'],
                    'draft_element': d_el,       # anchor highlight to TOC page (draft)
                    'previous_element': p_el,
                    'position_delta': {'dx': dx, 'dy': dy},
                    'raw_difference': (
                        f'TOC line "{d_ent["section"]}" moved: '
                        f'Δx={dx:.1f}pt, Δy={dy:.1f}pt '
                        f'(Draft: x={d_el.position.x:.1f}, y={d_el.position.y:.1f}; '
                        f'Prev: x={p_el.position.x:.1f}, y={p_el.position.y:.1f})'
                    )
                })

        # --- Optional: intra-page consistency on the draft TOC ---

        # A) Vertical order should be monotonic top→bottom (increasing y)
        if len(draft_entries) >= 2:
            prev_y = None
            out_of_order = []
            for ent in draft_entries:
                el = ent.get('element')
                if not el or not getattr(el, 'position', None):
                    continue
                y = el.position.y
                if prev_y is not None and y < prev_y - 2.0:  # small tolerance
                    out_of_order.append(ent['section'])
                prev_y = y
            if out_of_order:
                differences.append({
                    'type': 'toc_vertical_order_inconsistency',
                    'page_type': self.page_type,
                    'category': 'layout',
                    'raw_difference': (
                        'Some TOC lines are not in strictly descending top→bottom order '
                        f'(by y). Examples: {", ".join(out_of_order[:3])}{"..." if len(out_of_order) > 3 else ""}'
                    ),
                    'draft_element': draft_entries[0].get('element') if draft_entries else None
                })

        # B) Rough right-edge alignment across TOC entries (proxy for dotted leaders + page numbers)
        if len(draft_entries) >= 3:
            rights = []
            anchors = []
            for ent in draft_entries:
                el = ent.get('element')
                if not el or not getattr(el, 'position', None):
                    continue
                right = el.position.x + el.position.width
                rights.append(right)
                anchors.append(el)
            if len(rights) >= 3:
                mean_right = sum(rights) / len(rights)
                max_dev = max(abs(r - mean_right) for r in rights)
                if max_dev > 12.0:  # tune this; >12pt is a visible rag
                    differences.append({
                        'type': 'toc_right_edge_misalignment',
                        'page_type': self.page_type,
                        'category': 'layout',
                        'raw_difference': (
                            'TOC lines show notable variance in right edge positions '
                            f'(max deviation ≈ {max_dev:.1f}pt). Page numbers/dotted leaders may be misaligned.'
                        ),
                        'draft_element': anchors[0] if anchors else (draft_entries[0].get('element') if draft_entries else None)
                    })

        return differences
