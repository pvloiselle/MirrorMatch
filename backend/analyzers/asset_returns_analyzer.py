# analyzers/asset_returns_analyzer.py
from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple, Set
import re
import os

from .base_analyzer import BasePageAnalyzer
from . import aa_shared, returns_shared, manager_rankings_shared
from utils.name_matcher import _norm, match_names

class AssetReturnsAnalyzer(BasePageAnalyzer):
    """
    Temporary analyzer for pages of type 'asset_returns_page'.
    For now, it simply prints all page elements with their positions.
    """

    def __init__(self) -> None:
        self.page_type = 'asset_returns_page'

    async def analyze(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        draft_pages,
        previous_pages,
        *,
        quarter_info: Optional[Dict[str, Any]] = None,
        all_draft_pages: Optional[List[Any]] = None,
        draft_page_types: Optional[Dict[int, str]] = None,
        all_previous_pages: Optional[List[Any]] = None,
    ) -> List[Dict[str, Any]]:
        DEBUG = bool(os.getenv('ASSET_DEBUG'))
        if DEBUG:
            print("\n=== ASSET RETURNS ANALYSIS ===")
        anchor_page = draft_pages[0] if isinstance(draft_pages, (list, tuple)) and draft_pages else (draft_pages or "?")
        if DEBUG:
            print(f"[ASSET][PAGE] Anchoring logs to page {anchor_page}")
            print(f"[ASSET][COUNT] draft_elements={len(draft_elements or [])} previous_elements={len(previous_elements or [])}")

        # Print all draft page elements and their positions (DISABLED for cleaner logs)
        # printed = 0
        # for el in draft_elements or []:
        #     txt = (getattr(el, 'content', '') or '').strip()
        #     pos = getattr(el, 'position', None)
        #     if not pos:
        #         continue
        #     x = getattr(pos, 'x', None)
        #     y = getattr(pos, 'y', None)
        #     w = getattr(pos, 'width', None)
        #     h = getattr(pos, 'height', None)
        #     page = getattr(el, 'page', anchor_page)
        #     # Keep logs compact but useful
        #     if txt:
        #         # Trim very long strings for console readability
        #         show = txt if len(txt) <= 140 else (txt[:137] + '...')
        #     else:
        #         show = ''
        #     print(f"[ASSET][EL] page={page} pos=(x={x}, y={y}, w={w}, h={h}) text='{show}'")
        #     printed += 1
        # print(f"[ASSET][DONE] Printed {printed} elements for asset returns page {anchor_page}")

        # If we have the whole document and page types, enumerate all asset_returns_page pages (DISABLED for cleaner logs)
        # if all_draft_pages is not None and draft_page_types:
        #     try:
        #         print("[ASSET][SCAN] Enumerating all pages of type 'asset_returns_page'")
        #         # Build a mapping from page number -> elements list
        #         page_map: Dict[int, List[Any]] = {}
        #         # all_draft_pages may be a list of dicts with keys {page_number, elements}
        #         for item in all_draft_pages or []:
        #             if isinstance(item, dict) and 'page_number' in item and 'elements' in item:
        #                 page_map[int(item['page_number'])] = item['elements']
        #             elif isinstance(item, (list, tuple)):
        #                 # Fall back: assume positional list with unknown page numbers
        #                 # Do not index by page; just skip mapping here.
        #                 pass
        #
        #         for pg, ptype in (draft_page_types or {}).items():
        #             if ptype != 'asset_returns_page':
        #                 continue
        #             elems = page_map.get(pg, None)
        #             if elems is None:
        #                 # If not found in map, skip gracefully
        #                 print(f"[ASSET][SCAN] Page {pg} has type 'asset_returns_page' but elements not found in map.")
        #                 continue
        #             print(f"[ASSET][PAGE] ==== Asset Returns Page {pg} ====")
        #             for el in elems or []:
        #                 txt = (getattr(el, 'content', '') or '').strip()
        #                 pos = getattr(el, 'position', None)
        #                 if not pos:
        #                     continue
        #                 x = getattr(pos, 'x', None)
        #                 y = getattr(pos, 'y', None)
        #                 w = getattr(pos, 'width', None)
        #                 h = getattr(pos, 'height', None)
        #                 if txt:
        #                     show = txt if len(txt) <= 140 else (txt[:137] + '...')
        #                 else:
        #                     show = ''
        #                 print(f"[ASSET][EL] page={pg} pos=(x={x}, y={y}, w={w}, h={h}) text='{show}'")
        #     except Exception as e:
        #         print(f"[ASSET][SCAN][ERROR] {e}")

        # ---- Helper accessors ----
        def _pos(el: Any) -> Dict[str, float]:
            raw_pos = getattr(el, 'position', None) if not isinstance(el, dict) else el.get('position')
            out: Dict[str, float] = {}
            if isinstance(raw_pos, dict):
                for k in ('x', 'y', 'width', 'height'):
                    v = raw_pos.get(k)
                    if v is not None:
                        try:
                            out[k] = float(v)
                        except Exception:
                            pass
                return out
            for k in ('x', 'y', 'width', 'height'):
                if hasattr(raw_pos, k):
                    try:
                        out[k] = float(getattr(raw_pos, k))
                    except Exception:
                        pass
            return out

        def _txt(el: Any) -> str:
            if isinstance(el, dict):
                return str(el.get('content') or '')
            return str(getattr(el, 'content', '') or '')

        differences: List[Dict[str, Any]] = []

        # ---- Date validation vs quarter ----
        if quarter_info:
            date_diff = self._validate_quarter_date(draft_elements, quarter_info)
            if date_diff:
                differences.append(date_diff)

        # ---- Extract header: company, plan, date ----
        def _extract_company_plan_date(elements: List[Any]) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[Any], Optional[Any]]:
            cands: List[Tuple[float, str, Any]] = []
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                if x <= 120 and y <= 95:
                    cands.append((y, txt, el))
            cands.sort(key=lambda t: t[0])
            company = None
            company_el = None
            plan = None
            plan_el = None
            date_str = None
            # detect date among candidates
            for _, txt, _ in cands:
                for pat in self._DATE_PATTERNS:
                    m = pat.search(txt)
                    if m:
                        date_str = m.group(0)
                        break
                if date_str:
                    break
            non_date = [(t, el) for (_, t, el) in cands if not any(pat.search(t) for pat in self._DATE_PATTERNS)]
            if non_date:
                company, company_el = non_date[0]
            if len(non_date) >= 2:
                plan, plan_el = non_date[1]
            return company, plan, date_str, company_el, plan_el

        draft_company, draft_plan, _draft_date, draft_company_el, draft_plan_el = _extract_company_plan_date(draft_elements)
        prev_company, prev_plan, _prev_date, prev_company_el, prev_plan_el = _extract_company_plan_date(previous_elements)

        if (draft_company or '') and (prev_company or '') and _norm(draft_company) != _norm(prev_company):
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'content',
                'location': 'header.company',
                'raw_difference': f'Company name changed: previous="{prev_company}" vs draft="{draft_company}"',
                'significance': 'high',
                'draft_element': draft_company_el,
                'previous_element': prev_company_el,
            })
        if (draft_plan or '') and (prev_plan or '') and _norm(draft_plan) != _norm(prev_plan):
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'content',
                'location': 'header.plan',
                'raw_difference': f'Plan name changed: previous="{prev_plan}" vs draft="{draft_plan}"',
                'significance': 'high',
                'draft_element': draft_plan_el,
                'previous_element': prev_plan_el,
            })

        # ---- Column labels ----
        def _extract_columns(elements: List[Any]) -> Tuple[List[str], List[Any]]:
            labels: List[Tuple[float, str, Any]] = []
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                if 280 <= x <= 760 and 75 <= y <= 95:
                    labels.append((x, txt, el))
                    if DEBUG:
                        print(f"[ASSET][COLS] candidate header x={x:.1f} y={y:.1f} text='{txt}'")
            labels.sort(key=lambda t: t[0])
            out = [t[1] for t in labels]
            elements_out = [t[2] for t in labels]
            # normalize common variants to a canonical form
            norm_map = {'ytd': 'CYTD', 'cytd': 'CYTD', 'calendar ytd': 'CYTD'}
            canon = []
            for s in out:
                n = _norm(s)
                canon.append(norm_map.get(n, s))
            return canon, elements_out

        draft_cols, draft_col_els = _extract_columns(draft_elements)
        prev_cols, prev_col_els = _extract_columns(previous_elements)

        if DEBUG:
            print(f"[ASSET][COLS] prev={prev_cols} draft={draft_cols}")

        if len(draft_cols) != len(prev_cols):
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'content',
                'location': 'columns',
                'raw_difference': f'Column count changed: previous={len(prev_cols)} vs draft={len(draft_cols)}',
                'significance': 'high',
                'details': {'previous': prev_cols, 'draft': draft_cols},
                'draft_element': draft_col_els[0] if draft_col_els else None,
                'previous_element': prev_col_els[0] if prev_col_els else None,
            })
        else:
            s_prev = { _norm(s) for s in prev_cols }
            s_draft = { _norm(s) for s in draft_cols }
            if DEBUG:
                print(f"[ASSET][COLS] norm_prev={s_prev} norm_draft={s_draft}")
            if s_prev != s_draft:
                differences.append({
                    'type': 'modified',
                    'page_type': self.page_type,
                    'category': 'content',
                    'location': 'columns',
                    'raw_difference': 'Column labels changed.',
                    'significance': 'high',
                    'details': {'previous': prev_cols, 'draft': draft_cols},
                    'draft_element': draft_col_els[0] if draft_col_els else None,
                    'previous_element': prev_col_els[0] if prev_col_els else None,
                })

        # ---- Section headers (left column) ----
        hdr_fund_pat = re.compile(r'retirement\s+\d{4}\s+(trust|index)', re.IGNORECASE)
        hdr_median_pat = re.compile(r'target\s+date\s+\d{4}\s+median', re.IGNORECASE)
        leading_num_pat = re.compile(r'^\s*\d+[\.\)]?\s+')
        numeric_cell_pat = re.compile(r'^\s*-?\d+(?:\.\d+)?\s*\(\d+\)\s*$')
        hdr_exclude_keywords = (
            'through', 'index', 'bbg barc', 'benchmark returns', 'ftse', 'msci', 'acwi'
        )
        numeric_value_pat = re.compile(r'^\s*-?\d+(?:\.\d+)?\s*(?:\(\d+\))?\s*$')
        footnote_suffix_pat = re.compile(r'\s+\d{1,3}\s*$')
        # Whitelist of allowed section headers (with optional superscript/footnote marker)
        allowed_headers = [
            r'^asset\s+allocation\s+options.{0,3}$',
            r'^core\s+options\s+passive.{0,3}$',
            r'^core\s+options\s+active.{0,3}$',
            r'^non\s*core\s+options.{0,3}$',
            r'^total\s+plan.{0,3}$',
            r'^stock.{0,3}$',
        ]
        allowed_header_pats = [re.compile(pat, re.IGNORECASE) for pat in allowed_headers]

        def _strip_header_footnote(s: str) -> str:
            """Remove trailing footnote numbers while preserving core header text."""
            return footnote_suffix_pat.sub('', s or '').strip()

        def _extract_headers(elements: List[Any]) -> Tuple[List[str], List[Any]]:
            headers: List[Tuple[float, str, Any]] = []
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                if x <= 80 and y >= 95:
                    # Strip leading list numerals like "3 " or "4." from header candidates
                    candidate = leading_num_pat.sub('', txt).strip()
                    candidate = _strip_header_footnote(candidate)
                    tnorm = _norm(candidate)
                    # Exclude known non-header patterns
                    if hdr_fund_pat.search(tnorm) or hdr_median_pat.search(tnorm):
                        continue
                    if numeric_cell_pat.match(candidate):
                        continue
                    if len(candidate) > 60 or len(candidate.split()) > 10:
                        continue
                    if any(k in tnorm for k in hdr_exclude_keywords):
                        continue
                    headers.append((y, candidate, el))
                    if DEBUG:
                        print(f"[ASSET][HDR] candidate x={x:.1f} y={y:.1f} text='{candidate}'")
            headers.sort(key=lambda t: t[0])
            seen: Set[str] = set()
            out: List[str] = []
            elements_out: List[Any] = []
            for _, s, el in headers:
                n = _norm(s)
                # Apply whitelist: only keep headers that match allowed patterns
                if not any(pat.match(n) for pat in allowed_header_pats):
                    if DEBUG:
                        print(f"[ASSET][HDR] reject header='{s}' (not in whitelist)")
                    continue
                if n not in seen:
                    out.append(s)
                    elements_out.append(el)
                    seen.add(n)
            if DEBUG:
                print(f"[ASSET][HDR] identified={out}")
            
            # Filter out fund rows: if a candidate has numeric values to the right in the columns band, it's a fund row, not a header
            def _has_numeric_right_neighbor(hel: Any, tolerance_y: float = 6.0) -> bool:
                """Check if element has numeric values to the right within columns band on same line."""
                hp = _pos(hel)
                hx, hy = hp.get('x'), hp.get('y')
                if hx is None or hy is None:
                    return False
                numeric_count = 0
                for other in elements or []:
                    if other is hel:
                        continue
                    p2 = _pos(other)
                    ox, oy = p2.get('x'), p2.get('y')
                    if ox is None or oy is None:
                        continue
                    # same line within tolerance, and to the right within columns band
                    if abs(float(oy) - float(hy)) <= tolerance_y and 280 <= float(ox) <= 760:
                        t2 = _txt(other).strip()
                        if t2 and numeric_value_pat.match(t2):
                            numeric_count += 1
                            if numeric_count >= 2:  # at least 2 numeric columns → fund row
                                return True
                return False
            
            # Exclude fund rows from headers
            filtered_out: List[str] = []
            filtered_elements_out: List[Any] = []
            for s, hel in zip(out, elements_out):
                if not _has_numeric_right_neighbor(hel):
                    filtered_out.append(s)
                    filtered_elements_out.append(hel)
                    if DEBUG:
                        print(f"[ASSET][HDR] classify header='{s}' is_fund_row=false")
                elif DEBUG:
                    print(f"[ASSET][HDR] classify header='{s}' is_fund_row=true (excluded)")
            
            out = filtered_out
            elements_out = filtered_elements_out
            
            if DEBUG:
                print(f"[ASSET][HDR] after_fund_filter={out}")
            
            # Debug: for each identified header, check if there's any right-side neighbor on the same line
            try:
                for s, hel in zip(out, elements_out):
                    hp = _pos(hel)
                    hx, hy = hp.get('x'), hp.get('y')
                    has_right_neighbor = False
                    if hx is not None and hy is not None:
                        for other in elements or []:
                            if other is hel:
                                continue
                            p2 = _pos(other)
                            ox, oy = p2.get('x'), p2.get('y')
                            if ox is None or oy is None:
                                continue
                            # same line within small tolerance, and to the right
                            if abs(float(oy) - float(hy)) <= 3.0 and float(ox) > float(hx) + 10.0:
                                t2 = _txt(other).strip()
                                if t2:
                                    has_right_neighbor = True
                                    break
                    if DEBUG:
                        print(f"[ASSET][HDR] neighbor header='{s}' y={float(hy) if hy is not None else -1:.1f} has_right_neighbor={has_right_neighbor}")
            except Exception as e:
                if DEBUG:
                    print(f"[ASSET][HDR][WARN] neighbor check failed: {e}")
            return out, elements_out

        draft_hdrs, draft_hdr_els = _extract_headers(draft_elements)
        prev_hdrs, prev_hdr_els = _extract_headers(previous_elements)
        s_prev_hdr = { _norm(s) for s in prev_hdrs }
        s_draft_hdr = { _norm(s) for s in draft_hdrs }
        if s_prev_hdr != s_draft_hdr:
            added = [h for h in draft_hdrs if _norm(h) not in s_prev_hdr]
            removed = [h for h in prev_hdrs if _norm(h) not in s_draft_hdr]
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'section_headers',
                'raw_difference': f'Headers changed: added={added} removed={removed}',
                'significance': 'medium',
                'details': {'previous': prev_hdrs, 'draft': draft_hdrs},
                'draft_element': draft_hdr_els[0] if draft_hdr_els else None,
                'previous_element': prev_hdr_els[0] if prev_hdr_els else None,
            })

        # ---- Fund names (Trust rows) vs AA shared cache ----
        # Use spacing-based detection: fund headers have larger gap above than below
        
        def _extract_trust_funds(elements: List[Any], *, lines: Optional[List[Dict[str, Any]]] = None) -> Tuple[List[str], List[Any]]:
            """
            Extract fund names from left margin by detecting vertical spacing patterns.
            Fund headers have a larger gap above (separating from previous fund) 
            than below (where data rows follow closely).
            """
            # Collect all left-margin candidates
            candidates: List[Tuple[float, str, float, Any]] = []  # (y, txt, x, el)
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                # Collect left-margin items in main content area (below header, above footer)
                # Lower bound at 95 to catch funds near top of page (e.g., 2050 Trust at y=99.4)
                # Upper bound at 550 to exclude footer area but catch all data rows including 2045 Trust
                if x <= 220 and 95 <= y <= 550:
                    candidates.append((y, txt, x, el))
            
            if not candidates:
                return [], []
            
            candidates.sort(key=lambda t: t[0])  # Sort by Y position

            # Collect horizontal lines for segmentation (if provided)
            horiz_lines: List[Dict[str, float]] = []
            for ln in lines or []:
                try:
                    y0 = float(ln.get("y0", ln.get("y", 0.0)))
                    y1 = float(ln.get("y1", ln.get("y", 0.0)))
                    x0 = float(ln.get("x0"))
                    x1 = float(ln.get("x1"))
                except Exception:
                    continue
                # Keep mostly horizontal lines of reasonable width
                if abs(y0 - y1) <= 1.0 and (x1 - x0) >= 100.0:
                    horiz_lines.append({"y": (y0 + y1) / 2.0, "x0": x0, "x1": x1})
            
            # Find minimum X position (leftmost items are fund names, indented items are benchmarks/medians)
            min_x = min(x for _, _, x, _ in candidates) if candidates else 0
            indent_threshold = min_x + 15  # Items indented >15pt from leftmost are benchmarks/medians
            
            if DEBUG:
                print(f"[ASSET][FUND] Min X={min_x:.1f}, indent threshold={indent_threshold:.1f}")
                # Print all candidates to find 2045
                for y, txt, x, el in candidates:
                    if '2045' in txt:
                        print(f"[ASSET][FUND][2045_DEBUG] FOUND 2045 at y={y:.1f} x={x:.1f} text='{txt}'")
            
            # Identify fund headers by spacing pattern
            funds: List[Tuple[float, str, Any]] = []
            for i, (y, txt, x, el) in enumerate(candidates):
                # Skip very long strings (likely footnotes)
                if len(txt) > 100:
                    continue
                # Skip overly verbose rows (likely footnotes/paragraphs)
                if len(txt.split()) > 10:
                    continue
                # Strip leading list numerals like "6 " or "6." from fund candidates
                txt = leading_num_pat.sub('', txt).strip()
                
                # Calculate gaps first (before any filtering)
                gap_above = y - candidates[i-1][0] if i > 0 else float('inf')
                gap_below = candidates[i+1][0] - y if i < len(candidates) - 1 else float('inf')

                reason = None
                # Line-based segmentation: if a horizontal line sits just above the candidate, accept it
                is_fund_by_line = False
                for ln in horiz_lines:
                    dy = y - ln["y"]
                    if 1.0 <= dy <= 15.0:  # tighter band above the candidate
                        # require the line to cover the left margin/table start area
                        if ln["x0"] <= (x + 10.0) and (ln["x1"] - ln["x0"]) >= 150.0:
                            is_fund_by_line = True
                            break

                # Require a horizontal vector line above the candidate to qualify as a fund
                if not is_fund_by_line:
                    continue

                if reason is None:
                    if is_fund_by_line:
                        reason = "line_above"
                    else:
                        reason = "unknown"
                
                # Now apply secondary filters to remove false positives
                
                # Skip indented items (benchmarks/medians under fund names)
                if x > indent_threshold:
                    if DEBUG:
                        print(f"[ASSET][FUND] skipping indented x={x:.1f} text='{txt[:50]}'")
                    continue
                
                # Skip footnote numbers: starts with digit followed by a period
                # Exceptions: allow PVL and money market rows
                if re.match(r'^\\s*\\d+\\.\\s*', txt) and 'pvl' not in txt.lower() and 'money market' not in txt.lower():
                    if DEBUG:
                        print(f"[ASSET][FUND] skipping footnote x={x:.1f} text='{txt[:50]}'")
                    continue
                    # If it's a PVL footnote, strip the leading footnote marker
                    txt = re.sub(r'^\d+[\.\:\u00a0 ]+', '', txt).strip()
                
                # Skip benchmark indices (end with "Index" but have no share class code)
                # Real funds have share class codes in parens: "Fund Name (CODE)"
                # Benchmarks are just: "Index Name" or "Fund Index"
                if txt.lower().endswith('index') and '(' not in txt:
                    if DEBUG:
                        print(f"[ASSET][FUND] skipping benchmark index x={x:.1f} text='{txt[:50]}'")
                    continue
                
                # Skip whitelist headers
                tnorm = _norm(txt)
                if any(pat.match(tnorm) for pat in allowed_header_pats):
                    continue
                
                # Passed all filters - this is a fund
                funds.append((y, txt, el))
                if DEBUG:
                    print(f"[ASSET][FUND] detected y={y:.1f} x={x:.1f} gap_above={gap_above:.1f} gap_below={gap_below:.1f} reason={reason} text='{txt}'")
            
            # Deduplicate by normalized name (but DON'T consolidate TDF yet - that happens at document level)
            # Strip trailing footnote markers (e.g., "PVL Stock 5" -> "PVL Stock") before normalizing
            seen: Set[str] = set()
            out: List[str] = []
            elements_out: List[Any] = []
            
            for _, s, el in funds:
                # Remove trailing footnote numbers: "Fund Name 5" -> "Fund Name"
                cleaned = re.sub(r'\s+\d+\s*$', '', s).strip()
                n = _norm(cleaned)
                if n not in seen:
                    out.append(cleaned)
                    elements_out.append(el)
                    seen.add(n)
            return out, elements_out

        def _extract_benchmarks_universes(
            elements: List[Any],
            *,
            lines: Optional[List[Dict[str, Any]]] = None,
            fund_els: Optional[List[Any]] = None,
        ) -> Tuple[List[str], List[Any], Dict[str, Any], List[str], List[Any], Dict[str, Any]]:
            """
            Extract benchmark and universe names from left margin.
            Rules:
              - Funds already detected by line-above rule take priority and are excluded.
              - Benchmarks often include "Index". Universes include "mutual fund" or "median".
              - A universe must not immediately follow a fund; there is at least one benchmark between.
              - When unsure, classify as benchmark.
            """
            fund_el_ids = {id(el) for el in (fund_els or [])}

            # Collect left-margin candidates
            candidates: List[Tuple[float, str, float, Any]] = []
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                if x <= 220 and 95 <= y <= 550:
                    candidates.append((y, txt, x, el))

            if not candidates:
                return [], [], [], []

            candidates.sort(key=lambda t: t[0])

            benchmark_names: List[str] = []
            benchmark_els: List[Any] = []
            benchmark_el_by_norm: Dict[str, Any] = {}
            universe_names: List[str] = []
            universe_els: List[Any] = []
            universe_el_by_norm: Dict[str, Any] = {}

            last_seen_fund = False
            seen_benchmark_since_fund = False

            for y, raw_txt, x, el in candidates:
                if id(el) in fund_el_ids:
                    last_seen_fund = True
                    seen_benchmark_since_fund = False
                    continue

                # Skip overly long or numeric-only rows
                candidate = leading_num_pat.sub('', raw_txt).strip()
                candidate = _strip_header_footnote(candidate)
                if not candidate:
                    continue
                if len(candidate) > 100 or len(candidate.split()) > 12:
                    continue
                if numeric_value_pat.match(candidate):
                    continue

                tnorm = _norm(candidate)
                is_universe = ("mutual fund" in tnorm) or ("median" in tnorm)
                is_benchmark = ("index" in tnorm)

                # Apply ordering rule: universe cannot directly follow a fund
                if is_universe and last_seen_fund and not seen_benchmark_since_fund:
                    is_universe = False
                    is_benchmark = True

                # Default to benchmark if uncertain
                if not is_universe and not is_benchmark:
                    is_benchmark = True

                if is_universe:
                    universe_names.append(candidate)
                    universe_els.append(el)
                    universe_el_by_norm.setdefault(_norm(candidate), el)
                    last_seen_fund = False
                else:
                    benchmark_names.append(candidate)
                    benchmark_els.append(el)
                    benchmark_el_by_norm.setdefault(_norm(candidate), el)
                    seen_benchmark_since_fund = True
                    last_seen_fund = False

            return (
                benchmark_names,
                benchmark_els,
                benchmark_el_by_norm,
                universe_names,
                universe_els,
                universe_el_by_norm,
            )

        # Grab horizontal lines for this page if available
        anchor_lines = []
        if all_draft_pages and isinstance(all_draft_pages, list):
            for page_data in all_draft_pages:
                if isinstance(page_data, dict) and page_data.get('page_number') == anchor_page:
                    anchor_lines = page_data.get('lines') or []
                    break
        prev_lines = []
        if all_previous_pages and isinstance(all_previous_pages, list):
            for page_data in all_previous_pages:
                if isinstance(page_data, dict) and page_data.get('page_number') in (previous_pages if isinstance(previous_pages, (list, tuple)) else [previous_pages]):
                    prev_lines = page_data.get('lines') or []
                    break

        draft_funds, draft_fund_els = _extract_trust_funds(draft_elements, lines=anchor_lines)
        draft_benchmarks, draft_benchmark_els, draft_benchmark_el_by_norm, draft_universes, draft_universe_els, draft_universe_el_by_norm = _extract_benchmarks_universes(
            draft_elements,
            lines=anchor_lines,
            fund_els=draft_fund_els,
        )
        if DEBUG:
            print(f"[ASSET][AA] Trust funds detected on page {anchor_page}: {len(draft_funds)}")
            print(f"   [ALL TRUST FUNDS] {draft_funds}")
            prev_funds_debug, _ = _extract_trust_funds(previous_elements, lines=prev_lines)
            print(f"[ASSET][AA] Trust funds detected on PREVIOUS (matched) page: {len(prev_funds_debug)}")
            print(f"   [ALL TRUST FUNDS PREV] {prev_funds_debug}")
            # If we have page-level data, log any horizontal lines to help segmentation debugging
            if all_draft_pages and isinstance(all_draft_pages, list):
                for page_data in all_draft_pages:
                    if isinstance(page_data, dict) and page_data.get('page_number') == anchor_page:
                        lines = page_data.get('lines') or []
                        print(f"[ASSET][AA] Page {anchor_page} horizontal lines: {len(lines)}")
                        for ln in lines[:10]:
                            print(f"   line y0={ln.get('y0')} y1={ln.get('y1')} x0={ln.get('x0')} x1={ln.get('x1')}")
                        if len(lines) > 10:
                            print(f"   ... (+{len(lines)-10} more)")

        # ---- Document-level AA comparison (run only once on last asset returns page) ----
        # Determine if this is the last asset returns page
        is_last_asset_returns_page = False
        if all_draft_pages is not None and draft_page_types:
            asset_returns_pages = sorted([p for p, t in draft_page_types.items() if t == 'asset_returns_page'])
            if asset_returns_pages and anchor_page == asset_returns_pages[-1]:
                is_last_asset_returns_page = True
                if DEBUG:
                    print(f"[ASSET][AA] This is the last asset returns page ({anchor_page}); running document-level AA comparison.")

        if is_last_asset_returns_page:
            # ---- Phase 1: Build section boundaries (page + Y coordinates of headers) ----
            section_boundaries: List[Tuple[int, float, str]] = []  # (page, y, header_name)
            returns_headers_norm: Set[str] = set()
            returns_headers_raw: List[str] = []
            returns_header_elements: List[Any] = []
            
            if all_draft_pages is not None and draft_page_types:
                for pg, ptype in draft_page_types.items():
                    if ptype != 'asset_returns_page':
                        continue
                    # Find elements for this page to extract headers
                    page_elements = None
                    for page_data in all_draft_pages:
                        if isinstance(page_data, dict) and page_data.get('page_number') == pg:
                            page_elements = page_data.get('elements', [])
                            break
                    if page_elements:
                        # Extract headers for this page
                        page_hdrs, page_hdr_els = _extract_headers(page_elements)
                        for hdr, hel in zip(page_hdrs, page_hdr_els):
                            returns_headers_norm.add(_norm(_strip_header_footnote(hdr)))
                            returns_headers_raw.append(hdr)
                            returns_header_elements.append(hel)
                            hp = _pos(hel)
                            hy = hp.get('y')
                            if hy is not None:
                                section_boundaries.append((pg, float(hy), hdr))
                                if DEBUG:
                                    print(f"[ASSET][SECT] Header boundary: page {pg} y={float(hy):.1f} header='{hdr}'")
                
                # Sort by page, then by Y coordinate
                section_boundaries.sort(key=lambda t: (t[0], t[1]))
            
            # ---- Phase 2: Accumulate all funds with page + Y position metadata ----
            all_raw_funds: List[Tuple[str, Any, int, float]] = []  # (name, el, page, y)
            
            if all_draft_pages is not None and draft_page_types:
                for pg, ptype in draft_page_types.items():
                    if ptype != 'asset_returns_page':
                        continue
                    # Find elements for this page
                    page_elements = None
                    for page_data in all_draft_pages:
                        if isinstance(page_data, dict) and page_data.get('page_number') == pg:
                            page_elements = page_data.get('elements', [])
                            break
                    if page_elements:
                        page_lines = page_data.get('lines') or []
                        page_funds, page_fund_els = _extract_trust_funds(page_elements, lines=page_lines)
                        if DEBUG:
                            print(f"[ASSET][AA] Page {pg} extracted {len(page_funds)} funds: {page_funds}")
                        
                        # For each fund, also extract its Y position
                        for f, el in zip(page_funds, page_fund_els):
                            fp = _pos(el)
                            fy = fp.get('y')
                            if fy is not None:
                                all_raw_funds.append((f, el, pg, float(fy)))
                                if DEBUG:
                                    print(f"[ASSET][FUND] Tracking: page {pg} y={float(fy):.1f} fund='{f}'")
            
            # ---- Phase 3: Assign each fund to a section ----
            def _find_section_for_fund(fund_page: int, fund_y: float) -> Optional[str]:
                """
                Find which section header a fund belongs to.
                Returns the name of the closest preceding header, or None if no header comes before.
                """
                matching_boundaries = []
                for boundary_page, boundary_y, header_name in section_boundaries:
                    # Fund belongs to header if:
                    # 1. Header is on same page and above fund (boundary_y < fund_y)
                    # 2. Header is on earlier page
                    if boundary_page < fund_page or (boundary_page == fund_page and boundary_y < fund_y):
                        matching_boundaries.append((boundary_page, boundary_y, header_name))
                
                # Return the LAST (closest) matching header
                if matching_boundaries:
                    return matching_boundaries[-1][2]  # header_name
                return None

            def _edit_distance(a: str, b: str, max_dist: int = 2) -> int:
                """Simple bounded Levenshtein for typo tolerance."""
                if a == b:
                    return 0
                if abs(len(a) - len(b)) > max_dist:
                    return max_dist + 1
                la, lb = len(a), len(b)
                prev = list(range(lb + 1))
                for i, ca in enumerate(a, 1):
                    curr = [i] + [0] * lb
                    min_row = curr[0]
                    for j, cb in enumerate(b, 1):
                        cost = 0 if ca == cb else 1
                        curr[j] = min(
                            prev[j] + 1,      # deletion
                            curr[j-1] + 1,    # insertion
                            prev[j-1] + cost  # substitution
                        )
                        min_row = min(min_row, curr[j])
                    if min_row > max_dist:
                        return max_dist + 1
                    prev = curr
                return prev[-1]
            
            # Group funds by section
            funds_by_section: Dict[Optional[str], List[Tuple[str, Any, int, float]]] = {}
            for fund_name, el, pg, fy in all_raw_funds:
                section = _find_section_for_fund(pg, fy)
                if section not in funds_by_section:
                    funds_by_section[section] = []
                funds_by_section[section].append((fund_name, el, pg, fy))
                if DEBUG:
                    print(f"[ASSET][SECT] Fund '{fund_name}' (page {pg}, y={fy:.1f}) assigned to section: {section}")
            
            # ---- Phase 4: Collect funds per-section (no consolidation; keep vintages distinct) ----
            all_returns_funds: Set[str] = set()
            all_returns_fund_els: List[Any] = []
            returns_fund_elements: Dict[str, Any] = {}
            returns_fund_raw_by_norm: Dict[str, str] = {}
            
            for section_name, section_funds in funds_by_section.items():
                if DEBUG:
                    print(f"[ASSET][SECT] Processing section '{section_name}' with {len(section_funds)} funds")
                
                for fund_name, el, pg, fy in section_funds:
                    n = _norm(fund_name)
                    all_returns_funds.add(n)
                    all_returns_fund_els.append(el)
                    if n not in returns_fund_elements:
                        returns_fund_elements[n] = el
                    if n and n not in returns_fund_raw_by_norm:
                        returns_fund_raw_by_norm[n] = fund_name
                    if DEBUG and 'pvl' in n:
                        print(f"[ASSET][SECT] Added PVL Stock from section '{section_name}': '{fund_name}' (page {pg}, y={fy:.1f})")


            if DEBUG:
                print(f"[ASSET][AA] Accumulated funds across all asset returns pages: {len(all_returns_funds)}")
                print(f"[ASSET][AA] Accumulated fund list: {sorted(list(all_returns_funds))}")

            # ---- Phase 4.5: Build returns table (rows=funds, cols=return categories) ----
            def _build_returns_table(page_elements: List[Any], page_lines: List[Any]) -> Optional[Dict[str, Any]]:
                cols, col_els = _extract_columns(page_elements)
                col_positions: List[Tuple[float, str]] = []
                col_years: Dict[str, Optional[int]] = {}
                year_pat = re.compile(r'(\d+)\s*year', re.IGNORECASE)
                for label, el in zip(cols, col_els):
                    if not label:
                        continue
                    p = _pos(el)
                    x = p.get('x')
                    w = p.get('width', 0.0)
                    if x is None:
                        continue
                    col_positions.append((float(x) + float(w or 0.0) / 2.0, label))
                    m = year_pat.search(label)
                    col_years[label] = int(m.group(1)) if m else None
                col_positions.sort(key=lambda t: t[0])
                if not col_positions:
                    return None

                funds, fund_els = _extract_trust_funds(page_elements, lines=page_lines)
                if not funds:
                    return None

                value_pat = re.compile(r'^\s*-?\d+(?:\.\d+)?\s*%?\s*(?:\(\d+\))?\s*$')
                footnote_num_pat = re.compile(r'^\s*(-?\d+(?:\.\d+)?)(?:\s*[%]?)\s*(?:\(\d+\)|\d+)\s*$')
                rank_pat = re.compile(r'\((\d{1,3})\)')
                num_pat = re.compile(r'-?\d+(?:\.\d+)?')
                columns = ["Fund"] + [label for _, label in col_positions]
                rows: List[List[Optional[str]]] = []
                min_col_x = min(x for x, _ in col_positions)
                max_col_x = max(x for x, _ in col_positions)

                for fund_name, fund_el in zip(funds, fund_els):
                    fp = _pos(fund_el)
                    fy = fp.get('y')
                    if fy is None:
                        continue
                    if DEBUG:
                        debug_cols = ", ".join([f"{lbl}@{x:.1f}" for x, lbl in col_positions])
                        print(f"[ASSET][RETURNS][COLS] {fund_name}: {debug_cols}")
                    row_vals: Dict[str, str] = {}
                    for el in page_elements or []:
                        p = _pos(el)
                        x, y = p.get('x'), p.get('y')
                        if x is None or y is None:
                            continue
                        if abs(float(y) - float(fy)) > 6.0:
                            continue
                        txt = _txt(el).strip()
                        if not txt:
                            continue
                        cleaned = txt
                        rank_val = None
                        m_rank = rank_pat.search(txt)
                        if m_rank:
                            try:
                                rank_val = int(m_rank.group(1))
                            except Exception:
                                rank_val = None
                        m = footnote_num_pat.match(txt)
                        if m:
                            cleaned = m.group(1)
                        else:
                            m_num = num_pat.search(txt)
                            if m_num:
                                cleaned = m_num.group(0)
                        if not value_pat.match(cleaned):
                            continue
                        if DEBUG:
                            print(f"[ASSET][RETURNS][VAL] {fund_name}: val='{txt}' cleaned='{cleaned}' x={float(x):.1f} y={float(y):.1f}")
                        # If a cleaned numeric token is far left of the first column (common with footnotes),
                        # snap it to the rightmost column to preserve count alignment.
                        if rank_val is None and cleaned != txt and float(x) < min_col_x - 10.0:
                            row_vals[col_positions[-1][1]] = cleaned
                            continue
                        nearest = min(col_positions, key=lambda c: abs(c[0] - float(x)))
                        row_vals[nearest[1]] = cleaned
                        if rank_val is not None:
                            year_key = col_years.get(nearest[1])
                            if year_key is not None:
                                n = _norm(fund_name)
                                returns_rank_by_year.setdefault(n, {}).setdefault(year_key, set()).add(rank_val)
                                if DEBUG:
                                    print(f"[ASSET][RETURNS][RANK] {fund_name}: year={year_key} rank={rank_val} col='{nearest[1]}'")
                            elif DEBUG:
                                print(f"[ASSET][RETURNS][RANK] {fund_name}: no year for col='{nearest[1]}'")
                    row = [fund_name] + [row_vals.get(label) for _, label in col_positions]
                    rows.append(row)

                return {"columns": columns, "rows": rows}

            returns_tables_by_page: Dict[int, Dict[str, Any]] = {}
            returns_name_by_norm: Dict[str, str] = {}
            returns_rank_by_year: Dict[str, Dict[int, Set[int]]] = {}
            if all_draft_pages is not None and draft_page_types:
                for pg, ptype in draft_page_types.items():
                    if ptype != 'asset_returns_page':
                        continue
                    page_elements = None
                    page_lines = []
                    for page_data in all_draft_pages:
                        if isinstance(page_data, dict) and page_data.get('page_number') == pg:
                            page_elements = page_data.get('elements', [])
                            page_lines = page_data.get('lines') or []
                            break
                    if page_elements:
                        page_funds, _page_fund_els = _extract_trust_funds(page_elements, lines=page_lines)
                        for fund_name in page_funds:
                            n = _norm(fund_name)
                            if n:
                                returns_name_by_norm.setdefault(n, fund_name)
                        table = _build_returns_table(page_elements, page_lines)
                        if table:
                            returns_tables_by_page[int(pg)] = table
            if returns_tables_by_page:
                returns_shared.set_shared(returns_tables_by_page)
                if DEBUG:
                    for pg, table in returns_tables_by_page.items():
                        rows = table.get("rows", [])
                        print(f"[ASSET][RETURNS] Page {pg}: {len(rows)} rows, columns={table.get('columns')}")
                        for row in rows[:3]:
                            print(f"[ASSET][RETURNS] row={row}")

            # ---- Phase 4.6: Compare asset returns ranks vs manager rankings ----
            mgr_shared = manager_rankings_shared.get_shared()
            mgr_funds = mgr_shared.get("funds", {}) if isinstance(mgr_shared, dict) else {}
            if mgr_funds and returns_rank_by_year:
                mgr_name_by_norm: Dict[str, str] = {}
                for canon, payload in mgr_funds.items():
                    raw_names = list(payload.get("raw_names", []))
                    if raw_names:
                        mgr_name_by_norm[canon] = raw_names[0]
                returns_names = [returns_name_by_norm[n] for n in returns_rank_by_year.keys() if n in returns_name_by_norm]
                mgr_names = [mgr_name_by_norm[n] for n in mgr_name_by_norm.keys()]
                matches, returns_unmatched_raw, mgr_unmatched_raw = match_names(returns_names, mgr_names, strict=0.92, soft=0.78)

                for m in matches:
                    ret_name = m.get("page", "")
                    mgr_name = m.get("excel", "")
                    ret_norm = _norm(ret_name)
                    mgr_norm = _norm(mgr_name)
                    ret_ranks_by_year = returns_rank_by_year.get(ret_norm, {})
                    mgr_ranks_by_year = mgr_funds.get(mgr_norm, {}).get("ranks_by_year", {})
                    if DEBUG:
                        ret_years = sorted(list(ret_ranks_by_year.keys()))
                        mgr_years = sorted(list(mgr_ranks_by_year.keys()))
                        print(f"[ASSET][RANKS] Match: returns='{ret_name}' manager='{mgr_name}' score={m.get('score')}")
                        print(f"[ASSET][RANKS] Years: returns={ret_years} manager={mgr_years}")
                    for year_key, ret_ranks in ret_ranks_by_year.items():
                        mgr_ranks = mgr_ranks_by_year.get(year_key, set())
                        if DEBUG:
                            print(f"[ASSET][RANKS] Compare fund='{ret_name}' year={year_key} returns={sorted(list(ret_ranks))} manager={sorted(list(mgr_ranks))}")
                        if ret_ranks and mgr_ranks and ret_ranks.isdisjoint(mgr_ranks):
                            anchor_el = returns_fund_elements.get(ret_norm) if ret_norm else None
                            differences.append({
                                'type': 'modified',
                                'page_type': self.page_type,
                                'category': 'data',
                                'location': 'funds.rank_vs_manager',
                                'raw_difference': (
                                    f'Returns vs Manager rank mismatch. '
                                    f'Fund="{ret_name}" '
                                    f'Year={year_key} '
                                    f'ReturnsRank={sorted(list(ret_ranks))} '
                                    f'ManagerRanks={sorted(list(mgr_ranks))}'
                                ),
                                'comparison_context': 'manager_vs_returns',
                                'significance': 'medium',
                                'draft_element': anchor_el or (all_returns_fund_els[0] if all_returns_fund_els else None),
                                'previous_element': None,
                            })

            # Get AA cache
            aa_all = aa_shared.get_shared(None)
            aa_fund_names: Set[str] = set()
            aa_header_names: Set[str] = set()
            raw_aa_names: List[str] = []
            raw_aa_headers: List[str] = []
            raw_aa_funds: List[str] = []
            aa_fund_raw_by_norm: Dict[str, str] = {}
            if isinstance(aa_all, dict):
                total_rows = 0
                pages = sorted(list(aa_all.keys()))
                for pg_rows in aa_all.values():
                    for row in pg_rows or []:
                        nm_raw = row.get('norm') or row.get('name') or ''
                        nm_str = str(nm_raw).strip()
                        nm_clean = _strip_header_footnote(nm_str)
                        raw_aa_names.append(nm_str)
                        nm = _norm(nm_clean)
                        is_header = bool(row.get('is_header') or str(row.get('row_type', '')).lower() == 'header')
                        if nm:
                            if is_header:
                                aa_header_names.add(nm)
                                raw_aa_headers.append(nm_str)
                            else:
                                aa_fund_names.add(nm)
                                raw_aa_funds.append(nm_str)
                                if nm not in aa_fund_raw_by_norm:
                                    aa_fund_raw_by_norm[nm] = nm_str
                    total_rows += len(pg_rows or [])
                if DEBUG:
                    print(f"[ASSET][AA] Cache pages={pages} total_rows={total_rows} unique_fund_names={len(aa_fund_names)} unique_header_names={len(aa_header_names)}")
                    print(f"[ASSET][AA] Raw cache names (pre-normalization, duplicates possible): {raw_aa_names}")
                    print(f"[ASSET][AA] Raw cache headers: {raw_aa_headers}")
                    print(f"[ASSET][AA] Raw cache funds: {raw_aa_funds}")
                    print(f"[ASSET][AA] Cache header names (normalized, deduped): {sorted(list(aa_header_names))}")
                    print(f"[ASSET][AA] Cache fund names (normalized, deduped): {sorted(list(aa_fund_names))}")
            else:
                if DEBUG:
                    print("[ASSET][AA][WARN] AA cache not available or wrong shape; skipping AA comparison summary.")

            # Compare accumulated returns funds vs AA (exact set match; counts implicit)
            extra = [f for f in all_returns_funds if f not in aa_fund_names]
            missing = [a for a in aa_fund_names if a not in all_returns_funds]

            returns_raw = [returns_fund_raw_by_norm[n] for n in sorted(all_returns_funds) if n in returns_fund_raw_by_norm]
            aa_raw = [aa_fund_raw_by_norm[n] for n in sorted(aa_fund_names) if n in aa_fund_raw_by_norm]

            matches, returns_unmatched_raw, aa_unmatched_raw = match_names(
                returns_raw, aa_raw, strict=0.92, soft=0.78
            )
            fuzzy_pairs_raw = [
                f"{m['page']} ~ {m['excel']} (score={m['score']:.2f})"
                for m in matches
                if _norm(m.get('page', '')) != _norm(m.get('excel', ''))
            ]
            
            if DEBUG:
                print(f"[ASSET][AA] Document-level comparison: returns_only={len(returns_unmatched_raw)} aa_only={len(aa_unmatched_raw)} fuzzy_pairs={len(fuzzy_pairs_raw)}")
                for i, nm in enumerate(returns_unmatched_raw[:5]):
                    print(f"   [+] {_norm(nm)}")
                for i, nm in enumerate(aa_unmatched_raw[:5]):
                    print(f"   [-] {_norm(nm)}")
                for i, pair in enumerate(fuzzy_pairs_raw[:3]):
                    print(f"   [~] {pair}")
            
            if returns_unmatched_raw or aa_unmatched_raw or fuzzy_pairs_raw:
                anchor_name = returns_unmatched_raw[0] if returns_unmatched_raw else None
                if anchor_name is None and fuzzy_pairs_raw:
                    anchor_name = matches[0].get('page')
                anchor_el = returns_fund_elements.get(_norm(anchor_name or "")) if anchor_name else None
                mismatch_types = []
                if returns_unmatched_raw:
                    mismatch_types.append("returns_only")
                if aa_unmatched_raw:
                    mismatch_types.append("aa_only")
                if fuzzy_pairs_raw:
                    mismatch_types.append("fuzzy_pair")
                if returns_unmatched_raw and not aa_unmatched_raw:
                    diff_type = 'added'
                elif aa_unmatched_raw and not returns_unmatched_raw:
                    diff_type = 'removed'
                else:
                    diff_type = 'modified'

                differences.append({
                    'type': diff_type,
                    'page_type': self.page_type,
                    'category': 'data',
                    'location': 'funds.trust_vs_aa',
                    'raw_difference': (
                        f'AA vs Returns mismatch. '
                        f'Returns-only={returns_unmatched_raw[:10]} '
                        f'AA-only={aa_unmatched_raw[:10]} '
                        f'Fuzzy pairs={fuzzy_pairs_raw[:10]}'
                    ),
                    'comparison_context': 'aa_vs_returns',
                    'mismatch_types': mismatch_types,
                    'significance': 'high',
                    'draft_element': anchor_el or (all_returns_fund_els[0] if all_returns_fund_els else None),
                    'previous_element': None,
                })

            # Compare headers between returns pages and AA cache
            extra_headers = [h for h in returns_headers_norm if h not in aa_header_names]
            missing_headers = [h for h in aa_header_names if h not in returns_headers_norm]
            if extra_headers or missing_headers:
                differences.append({
                    'type': 'modified',
                    'page_type': self.page_type,
                    'category': 'content',
                    'location': 'headers.trust_vs_aa',
                    'raw_difference': (
                        f'Headers differ vs AA: '
                        f'extra_in_returns={extra_headers} '
                        f'missing_from_returns={missing_headers}'
                    ),
                    'significance': 'medium',
                    'draft_element': returns_header_elements[0] if returns_header_elements else None,
                    'previous_element': None,
                })
        else:
            if DEBUG:
                print(f"[ASSET][AA] Skipping AA comparison on page {anchor_page} (not the last asset returns page).")

        # ---- Position-based spatial matcher: find objects with no counterpart ----
        def _match_by_position(draft_objs: List[Any], prev_objs: List[Any], tolerance: float = 10.0) -> Tuple[List[Any], List[Any]]:
            """
            Match draft objects to previous objects by position (x, y).
            Returns (unmatched_draft, unmatched_previous) lists.
            """
            def get_pos(el: Any) -> Optional[Tuple[float, float]]:
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                return (float(x), float(y)) if (x is not None and y is not None) else None

            draft_matched = set()
            prev_matched = set()

            for di, draft_obj in enumerate(draft_objs or []):
                draft_xy = get_pos(draft_obj)
                if draft_xy is None:
                    continue
                dx, dy = draft_xy

                # Find closest previous object within tolerance
                best_match = None
                best_dist = tolerance

                for pi, prev_obj in enumerate(prev_objs or []):
                    prev_xy = get_pos(prev_obj)
                    if prev_xy is None:
                        continue
                    px, py = prev_xy

                    # Euclidean distance
                    dist = ((dx - px) ** 2 + (dy - py) ** 2) ** 0.5
                    if dist < best_dist:
                        best_dist = dist
                        best_match = pi

                if best_match is not None:
                    draft_matched.add(di)
                    prev_matched.add(best_match)

            unmatched_draft = [draft_objs[i] for i in range(len(draft_objs or [])) if i not in draft_matched]
            unmatched_prev = [prev_objs[i] for i in range(len(prev_objs or [])) if i not in prev_matched]

            return unmatched_draft, unmatched_prev

        # ---- Check columns for new/missing positions ----
        new_cols, missing_cols = _match_by_position(draft_col_els, prev_col_els, tolerance=10.0)
        if new_cols:
            new_col_texts = [_txt(el).strip() for el in new_cols]
            differences.append({
                'type': 'added',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'columns.new_positions',
                'raw_difference': f'New column(s) found at positions with no prior match: {new_col_texts}',
                'significance': 'high',
                'draft_element': new_cols[0] if new_cols else None,
                'previous_element': None,
            })
        if missing_cols:
            missing_col_texts = [_txt(el).strip() for el in missing_cols]
            differences.append({
                'type': 'removed',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'columns.missing_positions',
                'raw_difference': f'Column(s) missing from draft at prior positions: {missing_col_texts}',
                'significance': 'high',
                'draft_element': None,
                'previous_element': missing_cols[0] if missing_cols else None,
            })

        # ---- Check section headers for new/missing positions ----
        new_hdrs, missing_hdrs = _match_by_position(draft_hdr_els, prev_hdr_els, tolerance=10.0)
        if new_hdrs:
            new_hdr_texts = [_txt(el).strip() for el in new_hdrs]
            differences.append({
                'type': 'added',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'headers.new_positions',
                'raw_difference': f'New section header(s) at positions with no prior match: {new_hdr_texts}',
                'significance': 'medium',
                'draft_element': new_hdrs[0] if new_hdrs else None,
                'previous_element': None,
            })
        if missing_hdrs:
            missing_hdr_texts = [_txt(el).strip() for el in missing_hdrs]
            differences.append({
                'type': 'removed',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'headers.missing_positions',
                'raw_difference': f'Section header(s) missing from draft at prior positions: {missing_hdr_texts}',
                'significance': 'medium',
                'draft_element': None,
                'previous_element': missing_hdrs[0] if missing_hdrs else None,
            })

        # ---- Check funds for new/missing positions ----
        new_funds, missing_funds = _match_by_position(draft_fund_els, draft_fund_els, tolerance=10.0)
        prev_funds, _ = _extract_trust_funds(previous_elements, lines=prev_lines if 'prev_lines' in locals() else None)
        _, prev_fund_els = _extract_trust_funds(previous_elements, lines=prev_lines if 'prev_lines' in locals() else None)
        prev_benchmarks, prev_benchmark_els, prev_benchmark_el_by_norm, prev_universes, prev_universe_els, prev_universe_el_by_norm = _extract_benchmarks_universes(
            previous_elements,
            lines=prev_lines if 'prev_lines' in locals() else None,
            fund_els=prev_fund_els,
        )
        if DEBUG:
            print(f"[ASSET][FUND][DRAFT] count={len(draft_funds)} names={draft_funds}")
            print(f"[ASSET][FUND][PREV ] count={len(prev_funds)} names={prev_funds}")
            print(f"[ASSET][FUND][PREV DUMP] elements={len(previous_elements or [])}")
            for el in previous_elements or []:
                t = _txt(el).strip()
                p = _pos(el)
                print(f"   prev_el text='{t}' x={p.get('x')} y={p.get('y')} w={p.get('width')} h={p.get('height')}")
        new_funds_actual, missing_funds_actual = _match_by_position(draft_fund_els, prev_fund_els, tolerance=10.0)
        if new_funds_actual:
            new_fund_texts = [_txt(el).strip() for el in new_funds_actual]
            differences.append({
                'type': 'added',
                'page_type': self.page_type,
                'category': 'data',
                'location': 'funds.new_positions',
                'raw_difference': f'New fund(s) at positions with no prior match: {new_fund_texts}',
                'significance': 'high',
                'draft_element': new_funds_actual[0] if new_funds_actual else None,
                'previous_element': None,
            })
        if missing_funds_actual:
            missing_fund_texts = [_txt(el).strip() for el in missing_funds_actual]
            differences.append({
                'type': 'removed',
                'page_type': self.page_type,
                'category': 'data',
                'location': 'funds.missing_positions',
                'raw_difference': f'Fund(s) missing from draft at prior positions: {missing_fund_texts}',
                'significance': 'high',
                'draft_element': None,
                'previous_element': missing_funds_actual[0] if missing_funds_actual else None,
            })

        # ---- Check benchmarks for name + position parity ----
        def _dedupe_diffs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            def _page_from_diff(diff: Dict[str, Any]) -> Optional[int]:
                d_el = diff.get('draft_element')
                p_el = diff.get('previous_element')
                page = getattr(d_el, 'page', None) if d_el is not None else None
                if page is None and p_el is not None:
                    page = getattr(p_el, 'page', None)
                return int(page) if page is not None else None

            seen: Set[Tuple[Any, ...]] = set()
            out: List[Dict[str, Any]] = []
            for d in items:
                loc = d.get('location')
                dtype = d.get('type')
                page_key = d.get('page') or _page_from_diff(d) or anchor_page
                key_text = d.get('raw_difference') or ''
                key = (page_key, loc, dtype, key_text)
                if key in seen:
                    continue
                seen.add(key)
                out.append(d)
            return out

        s_prev_bm = { _norm(s) for s in prev_benchmarks }
        s_draft_bm = { _norm(s) for s in draft_benchmarks }
        if s_prev_bm != s_draft_bm:
            added = [h for h in draft_benchmarks if _norm(h) not in s_prev_bm]
            removed = [h for h in prev_benchmarks if _norm(h) not in s_draft_bm]
            added_el = draft_benchmark_el_by_norm.get(_norm(added[0])) if added else None
            removed_el = prev_benchmark_el_by_norm.get(_norm(removed[0])) if removed else None
            def _refine_left_anchor(elements: List[Any], name: str, el: Any) -> Any:
                if el is None or not name:
                    return el
                pos = _pos(el)
                y0 = pos.get("y")
                if y0 is None:
                    return el
                name_norm = _norm(name)
                best = el
                for cand in elements or []:
                    p = _pos(cand)
                    x, y, w = p.get("x"), p.get("y"), p.get("width")
                    if x is None or y is None or w is None:
                        continue
                    if x > 220:
                        continue
                    if abs(float(y) - float(y0)) > 4.0:
                        continue
                    t = _txt(cand).strip()
                    if not t:
                        continue
                    if name_norm in _norm(t) and float(w) < float(_pos(best).get("width", w)):
                        best = cand
                return best
            def _clip_anchor(el: Any, max_width: float = 240.0) -> Any:
                if el is None:
                    return el
                p = _pos(el)
                w = p.get("width")
                if w is None or float(w) <= max_width:
                    return el
                try:
                    # Create a shallow clone with clipped width for highlighting
                    clone = dict(el) if isinstance(el, dict) else el
                    pos = dict(p)
                    pos["width"] = max_width
                    if isinstance(clone, dict):
                        clone["position"] = pos
                    else:
                        # Fallback: attach a simple position object
                        class _Pos:
                            def __init__(self, d):
                                self.x = d.get("x")
                                self.y = d.get("y")
                                self.width = d.get("width")
                                self.height = d.get("height")
                        clone.position = _Pos(pos)
                    return clone
                except Exception:
                    return el
            added_el = _refine_left_anchor(draft_elements, added[0] if added else "", added_el)
            removed_el = _refine_left_anchor(previous_elements, removed[0] if removed else "", removed_el)
            added_el = _clip_anchor(added_el)
            removed_el = _clip_anchor(removed_el)
            if DEBUG:
                bp = _pos(added_el) if added_el is not None else {}
                rp = _pos(removed_el) if removed_el is not None else {}
                print(f"[ASSET][BM][ANCHOR] added='{added[0] if added else None}' page={getattr(added_el, 'page', None)} pos={bp}")
                print(f"[ASSET][BM][ANCHOR] removed='{removed[0] if removed else None}' page={getattr(removed_el, 'page', None)} pos={rp}")
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'content',
                'location': 'benchmarks.names',
                'raw_difference': f'Benchmark names changed: added={added} removed={removed}',
                'significance': 'medium',
                'draft_element': added_el or (draft_benchmark_els[0] if draft_benchmark_els else None),
                'previous_element': removed_el or (prev_benchmark_els[0] if prev_benchmark_els else None),
            })
        new_bm, missing_bm = _match_by_position(draft_benchmark_els, prev_benchmark_els, tolerance=10.0)
        if new_bm:
            new_bm_texts = [_txt(el).strip() for el in new_bm]
            differences.append({
                'type': 'added',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'benchmarks.new_positions',
                'raw_difference': f'Benchmark(s) at new positions: {new_bm_texts}',
                'significance': 'medium',
                'draft_element': new_bm[0],
                'previous_element': None,
            })
        if missing_bm:
            missing_bm_texts = [_txt(el).strip() for el in missing_bm]
            differences.append({
                'type': 'removed',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'benchmarks.missing_positions',
                'raw_difference': f'Benchmark(s) missing at prior positions: {missing_bm_texts}',
                'significance': 'medium',
                'draft_element': None,
                'previous_element': missing_bm[0],
            })

        # ---- Check universes for name + position parity ----
        s_prev_univ = { _norm(s) for s in prev_universes }
        s_draft_univ = { _norm(s) for s in draft_universes }
        if s_prev_univ != s_draft_univ:
            added = [h for h in draft_universes if _norm(h) not in s_prev_univ]
            removed = [h for h in prev_universes if _norm(h) not in s_draft_univ]
            added_el = draft_universe_el_by_norm.get(_norm(added[0])) if added else None
            removed_el = prev_universe_el_by_norm.get(_norm(removed[0])) if removed else None
            if DEBUG:
                up = _pos(added_el) if added_el is not None else {}
                rp = _pos(removed_el) if removed_el is not None else {}
                print(f"[ASSET][UNIV][ANCHOR] added='{added[0] if added else None}' page={getattr(added_el, 'page', None)} pos={up}")
                print(f"[ASSET][UNIV][ANCHOR] removed='{removed[0] if removed else None}' page={getattr(removed_el, 'page', None)} pos={rp}")
            differences.append({
                'type': 'modified',
                'page_type': self.page_type,
                'category': 'content',
                'location': 'universes.names',
                'raw_difference': f'Universe names changed: added={added} removed={removed}',
                'significance': 'medium',
                'draft_element': added_el or (draft_universe_els[0] if draft_universe_els else None),
                'previous_element': removed_el or (prev_universe_els[0] if prev_universe_els else None),
            })
        new_univ, missing_univ = _match_by_position(draft_universe_els, prev_universe_els, tolerance=10.0)
        if new_univ:
            new_univ_texts = [_txt(el).strip() for el in new_univ]
            differences.append({
                'type': 'added',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'universes.new_positions',
                'raw_difference': f'Universe(s) at new positions: {new_univ_texts}',
                'significance': 'medium',
                'draft_element': new_univ[0],
                'previous_element': None,
            })
        if missing_univ:
            missing_univ_texts = [_txt(el).strip() for el in missing_univ]
            differences.append({
                'type': 'removed',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'universes.missing_positions',
                'raw_difference': f'Universe(s) missing at prior positions: {missing_univ_texts}',
                'significance': 'medium',
                'draft_element': None,
                'previous_element': missing_univ[0],
            })

        # Deduplicate benchmark/universe diffs per page/location/type/text
        benchmark_universe_locations = {
            'benchmarks.names',
            'benchmarks.new_positions',
            'benchmarks.missing_positions',
            'universes.names',
            'universes.new_positions',
            'universes.missing_positions',
        }
        benchmark_universe_diffs = [d for d in differences if d.get('location') in benchmark_universe_locations]
        if benchmark_universe_diffs:
            differences = [d for d in differences if d.get('location') not in benchmark_universe_locations]
            differences.extend(_dedupe_diffs(benchmark_universe_diffs))

        # Attach page context so differences map to the correct page for highlighting
        for d in differences:
            if 'draft_pages' not in d:
                d['draft_pages'] = draft_pages
            if 'previous_pages' not in d:
                d['previous_pages'] = previous_pages

            # Ensure we always have an anchor element
            draft_el = d.get('draft_element')
            prev_el = d.get('previous_element')
            if draft_el is None and draft_elements:
                if str(d.get('type')) != 'removed':
                    draft_el = draft_elements[0]
                    d['draft_element'] = draft_el
            if prev_el is None and previous_elements:
                prev_el = previous_elements[0]
                d['previous_element'] = prev_el

            # Prefer page number from anchored elements when available
            page_from_el = getattr(draft_el, 'page', None) if draft_el is not None else None
            if page_from_el is None and prev_el is not None:
                page_from_el = getattr(prev_el, 'page', None)
            if 'page' not in d:
                if page_from_el is not None:
                    d['page'] = page_from_el
                elif anchor_page not in (None, "?"):
                    d['page'] = anchor_page

            # Normalize to expected keys for highlighting
            if draft_el is not None and 'newElement' not in d:
                d['newElement'] = draft_el
            if prev_el is not None and 'originalElement' not in d:
                d['originalElement'] = prev_el

        return differences
