# analyzers/yearly_returns_analyzer.py
from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple, Set
import re
import os

from .base_analyzer import BasePageAnalyzer
from . import aa_shared
from utils.name_matcher import _norm, match_names


class YearlyReturnsAnalyzer(BasePageAnalyzer):
    """
    Analyzer for pages of type 'yearly_asset_returns'.
    Focus: yearly return values should match across versions by year label (not position).
    """

    def __init__(self) -> None:
        self.page_type = 'yearly_asset_returns'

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
        DEBUG = bool(os.getenv('YEARLY_DEBUG'))
        anchor_page = draft_pages[0] if isinstance(draft_pages, (list, tuple)) and draft_pages else (draft_pages or "?")
        if DEBUG:
            print("\n=== YEARLY RETURNS ANALYSIS ===")
            print(f"[YEARLY][PAGE] Anchoring logs to page {anchor_page}")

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

        # ---- Column labels (years) ----
        def _extract_columns(elements: List[Any]) -> Tuple[List[str], List[Any]]:
            labels: List[Tuple[float, str, Any]] = []
            year_pat = re.compile(r'^(19|20)\d{2}$')
            for el in elements or []:
                txt = _txt(el).strip()
                if not txt:
                    continue
                if not year_pat.match(txt):
                    continue
                p = _pos(el)
                x, y = p.get('x'), p.get('y')
                if x is None or y is None:
                    continue
                if 240 <= x <= 820 and 70 <= y <= 120:
                    labels.append((x, txt, el))
                    if DEBUG:
                        print(f"[YEARLY][COLS] candidate x={x:.1f} y={y:.1f} text='{txt}'")
            labels.sort(key=lambda t: t[0])
            out = [t[1] for t in labels]
            elements_out = [t[2] for t in labels]
            return out, elements_out

        draft_cols, draft_col_els = _extract_columns(draft_elements)
        prev_cols, prev_col_els = _extract_columns(previous_elements)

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
                    candidate = leading_num_pat.sub('', txt).strip()
                    candidate = _strip_header_footnote(candidate)
                    tnorm = _norm(candidate)
                    if hdr_fund_pat.search(tnorm) or hdr_median_pat.search(tnorm):
                        continue
                    if numeric_cell_pat.match(candidate):
                        continue
                    if len(candidate) > 60 or len(candidate.split()) > 10:
                        continue
                    if any(k in tnorm for k in hdr_exclude_keywords):
                        continue
                    headers.append((y, candidate, el))
            headers.sort(key=lambda t: t[0])
            seen: Set[str] = set()
            out: List[str] = []
            elements_out: List[Any] = []
            for _, s, el in headers:
                n = _norm(s)
                if not any(pat.match(n) for pat in allowed_header_pats):
                    continue
                if n not in seen:
                    out.append(s)
                    elements_out.append(el)
                    seen.add(n)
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

        # ---- Fund names (line above rule) ----
        def _extract_trust_funds(elements: List[Any], *, lines: Optional[List[Dict[str, Any]]] = None) -> Tuple[List[str], List[Any]]:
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
                return [], []

            candidates.sort(key=lambda t: t[0])

            horiz_lines: List[Dict[str, float]] = []
            for ln in lines or []:
                try:
                    y0 = float(ln.get("y0", ln.get("y", 0.0)))
                    y1 = float(ln.get("y1", ln.get("y", 0.0)))
                    x0 = float(ln.get("x0"))
                    x1 = float(ln.get("x1"))
                except Exception:
                    continue
                if abs(y0 - y1) <= 1.0 and (x1 - x0) >= 100.0:
                    horiz_lines.append({"y": (y0 + y1) / 2.0, "x0": x0, "x1": x1})

            min_x = min(x for _, _, x, _ in candidates) if candidates else 0
            indent_threshold = min_x + 15

            funds: List[Tuple[float, str, Any]] = []
            for i, (y, txt, x, el) in enumerate(candidates):
                if len(txt) > 100 or len(txt.split()) > 10:
                    continue
                txt = leading_num_pat.sub('', txt).strip()
                is_fund_by_line = False
                for ln in horiz_lines:
                    dy = y - ln["y"]
                    if 1.0 <= dy <= 15.0:
                        if ln["x0"] <= (x + 10.0) and (ln["x1"] - ln["x0"]) >= 150.0:
                            is_fund_by_line = True
                            break
                if not is_fund_by_line:
                    continue
                if x > indent_threshold:
                    continue
                if re.match(r'^\s*\d+\.\s*', txt):
                    continue
                if txt.lower().endswith('index') and '(' not in txt:
                    continue
                tnorm = _norm(txt)
                if any(pat.match(tnorm) for pat in allowed_header_pats):
                    continue
                funds.append((y, txt, el))

            seen: Set[str] = set()
            out: List[str] = []
            elements_out: List[Any] = []
            for _, s, el in funds:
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
            fund_el_ids = {id(el) for el in (fund_els or [])}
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
                return [], [], {}, [], [], {}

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

                if is_universe and last_seen_fund and not seen_benchmark_since_fund:
                    is_universe = False
                    is_benchmark = True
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

        # ---- Document-level AA comparison (run only once on last yearly returns page) ----
        is_last_yearly_page = False
        if all_draft_pages is not None and draft_page_types:
            yearly_pages = sorted([p for p, t in draft_page_types.items() if t == 'yearly_asset_returns'])
            if yearly_pages and anchor_page == yearly_pages[-1]:
                is_last_yearly_page = True

        if is_last_yearly_page:
            all_yearly_funds: Set[str] = set()
            all_yearly_fund_els: List[Any] = []
            yearly_fund_raw_by_norm: Dict[str, str] = {}
            if all_draft_pages is not None and draft_page_types:
                for pg, ptype in draft_page_types.items():
                    if ptype != 'yearly_asset_returns':
                        continue
                    page_elements = None
                    page_lines = []
                    for page_data in all_draft_pages:
                        if isinstance(page_data, dict) and page_data.get('page_number') == pg:
                            page_elements = page_data.get('elements', [])
                            page_lines = page_data.get('lines') or []
                            break
                    if page_elements:
                        page_funds, page_fund_els = _extract_trust_funds(page_elements, lines=page_lines)
                        for f, el in zip(page_funds, page_fund_els):
                            n = _norm(f)
                            all_yearly_funds.add(n)
                            all_yearly_fund_els.append(el)
                            yearly_fund_raw_by_norm.setdefault(n, f)

            aa_all = aa_shared.get_shared(None)
            aa_fund_names: Set[str] = set()
            aa_fund_raw_by_norm: Dict[str, str] = {}
            if isinstance(aa_all, dict):
                for pg_rows in aa_all.values():
                    for row in pg_rows or []:
                        nm_raw = row.get('norm') or row.get('name') or ''
                        nm_str = str(nm_raw).strip()
                        nm_clean = _strip_header_footnote(nm_str)
                        nm = _norm(nm_clean)
                        if nm:
                            if not (row.get('is_header') or str(row.get('row_type', '')).lower() == 'header'):
                                aa_fund_names.add(nm)
                                aa_fund_raw_by_norm.setdefault(nm, nm_str)

            returns_raw = [yearly_fund_raw_by_norm[n] for n in sorted(all_yearly_funds) if n in yearly_fund_raw_by_norm]
            aa_raw = [aa_fund_raw_by_norm[n] for n in sorted(aa_fund_names) if n in aa_fund_raw_by_norm]
            matches, returns_unmatched_raw, aa_unmatched_raw = match_names(
                returns_raw, aa_raw, strict=0.92, soft=0.78
            )
            fuzzy_pairs_raw = [
                f"{m['page']} ~ {m['excel']} (score={m['score']:.2f})"
                for m in matches
                if _norm(m.get('page', '')) != _norm(m.get('excel', ''))
            ]
            if returns_unmatched_raw or aa_unmatched_raw or fuzzy_pairs_raw:
                anchor_name = returns_unmatched_raw[0] if returns_unmatched_raw else None
                anchor_el = None
                if anchor_name:
                    anchor_el = next((el for n, el in zip(all_yearly_funds, all_yearly_fund_els) if _norm(yearly_fund_raw_by_norm.get(n, '')) == _norm(anchor_name)), None)
                differences.append({
                    'type': 'modified',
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
                    'mismatch_types': [],
                    'significance': 'high',
                    'draft_element': anchor_el or (all_yearly_fund_els[0] if all_yearly_fund_els else None),
                    'previous_element': None,
                })

        # ---- Draft vs Previous: position-based comparisons ----
        def _match_by_position(draft_objs: List[Any], prev_objs: List[Any], tolerance: float = 10.0) -> Tuple[List[Any], List[Any]]:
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

                best_match = None
                best_dist = tolerance
                for pi, prev_obj in enumerate(prev_objs or []):
                    prev_xy = get_pos(prev_obj)
                    if prev_xy is None:
                        continue
                    px, py = prev_xy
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

        prev_funds, _ = _extract_trust_funds(previous_elements, lines=prev_lines if 'prev_lines' in locals() else None)
        _, prev_fund_els = _extract_trust_funds(previous_elements, lines=prev_lines if 'prev_lines' in locals() else None)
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

        prev_benchmarks, prev_benchmark_els, prev_benchmark_el_by_norm, prev_universes, prev_universe_els, prev_universe_el_by_norm = _extract_benchmarks_universes(
            previous_elements,
            lines=prev_lines if 'prev_lines' in locals() else None,
            fund_els=prev_fund_els,
        )

        # Benchmark name + position parity
        s_prev_bm = { _norm(s) for s in prev_benchmarks }
        s_draft_bm = { _norm(s) for s in draft_benchmarks }
        if s_prev_bm != s_draft_bm:
            added = [h for h in draft_benchmarks if _norm(h) not in s_prev_bm]
            removed = [h for h in prev_benchmarks if _norm(h) not in s_draft_bm]
            added_el = draft_benchmark_el_by_norm.get(_norm(added[0])) if added else None
            removed_el = prev_benchmark_el_by_norm.get(_norm(removed[0])) if removed else None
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

        # Universe name + position parity
        s_prev_univ = { _norm(s) for s in prev_universes }
        s_draft_univ = { _norm(s) for s in draft_universes }
        if s_prev_univ != s_draft_univ:
            added = [h for h in draft_universes if _norm(h) not in s_prev_univ]
            removed = [h for h in prev_universes if _norm(h) not in s_draft_univ]
            added_el = draft_universe_el_by_norm.get(_norm(added[0])) if added else None
            removed_el = prev_universe_el_by_norm.get(_norm(removed[0])) if removed else None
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

        # ---- Yearly return values comparison (label-based) ----
        def _extract_yearly_values(
            elements: List[Any],
            lines: Optional[List[Dict[str, Any]]],
        ) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Any]]:
            cols, col_els = _extract_columns(elements)
            col_positions: List[Tuple[float, str]] = []
            for label, el in zip(cols, col_els):
                p = _pos(el)
                x = p.get('x')
                w = p.get('width', 0.0)
                if x is None:
                    continue
                col_positions.append((float(x) + float(w or 0.0) / 2.0, label))
            col_positions.sort(key=lambda t: t[0])

            funds, fund_els = _extract_trust_funds(elements, lines=lines)
            fund_el_by_norm: Dict[str, Any] = {}
            for f, el in zip(funds, fund_els):
                fund_el_by_norm.setdefault(_norm(f), el)

            value_pat = re.compile(r'-?\d+(?:\.\d+)?')
            values_by_fund: Dict[str, Dict[str, str]] = {}

            for fund_name, fund_el in zip(funds, fund_els):
                fp = _pos(fund_el)
                fy = fp.get('y')
                if fy is None:
                    continue
                row_vals: Dict[str, str] = {}
                for el in elements or []:
                    p = _pos(el)
                    x, y = p.get('x'), p.get('y')
                    if x is None or y is None:
                        continue
                    if abs(float(y) - float(fy)) > 6.0:
                        continue
                    txt = _txt(el).strip()
                    if not txt:
                        continue
                    m = value_pat.search(txt)
                    if not m:
                        continue
                    val = m.group(0)
                    nearest = min(col_positions, key=lambda c: abs(c[0] - float(x))) if col_positions else None
                    if nearest is None:
                        continue
                    row_vals[nearest[1]] = val
                if row_vals:
                    values_by_fund[_norm(fund_name)] = row_vals
            return values_by_fund, fund_el_by_norm

        draft_vals, draft_fund_el_by_norm = _extract_yearly_values(draft_elements, anchor_lines)
        prev_vals, prev_fund_el_by_norm = _extract_yearly_values(previous_elements, prev_lines)

        for fund_norm, year_map in draft_vals.items():
            if fund_norm not in prev_vals:
                continue
            prev_year_map = prev_vals.get(fund_norm, {})
            for year_label, val in year_map.items():
                if year_label not in prev_year_map:
                    continue
                prev_val = prev_year_map.get(year_label)
                if prev_val is None:
                    continue
                if str(prev_val) != str(val):
                    anchor_el = draft_fund_el_by_norm.get(fund_norm)
                    differences.append({
                        'type': 'modified',
                        'page_type': self.page_type,
                        'category': 'data',
                        'location': 'yearly_returns.value_mismatch',
                        'raw_difference': (
                            f'Yearly return mismatch. '
                            f'Fund="{fund_norm}" Year="{year_label}" '
                            f'Draft={val} Previous={prev_val}'
                        ),
                        'significance': 'high',
                        'draft_element': anchor_el or (draft_fund_els[0] if draft_fund_els else None),
                        'previous_element': prev_fund_el_by_norm.get(fund_norm),
                    })

        # ---- Attach page context for highlighting ----
        for d in differences:
            if 'draft_pages' not in d:
                d['draft_pages'] = draft_pages
            if 'previous_pages' not in d:
                d['previous_pages'] = previous_pages

            draft_el = d.get('draft_element')
            prev_el = d.get('previous_element')
            if draft_el is None and draft_elements:
                if str(d.get('type')) != 'removed':
                    draft_el = draft_elements[0]
                    d['draft_element'] = draft_el
            if prev_el is None and previous_elements:
                prev_el = previous_elements[0]
                d['previous_element'] = prev_el

            page_from_el = getattr(draft_el, 'page', None) if draft_el is not None else None
            if page_from_el is None and prev_el is not None:
                page_from_el = getattr(prev_el, 'page', None)
            if 'page' not in d:
                if page_from_el is not None:
                    d['page'] = page_from_el
                elif anchor_page not in (None, "?"):
                    d['page'] = anchor_page

            if draft_el is not None and 'newElement' not in d:
                d['newElement'] = draft_el
            if prev_el is not None and 'originalElement' not in d:
                d['originalElement'] = prev_el

        return differences
