# analyzers/investment_options_analyzer.py
from __future__ import annotations
import re
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple, Set
from analyzers.aa_shared import get_shared as aa_get_shared
# Dev-only diagnostics toggle
DEBUG_IOS_AA = True

from .base_analyzer import BasePageAnalyzer

# ---------- Tunables ----------
LEFT_RAIL_MAX_X = 120.0          # anything left of this is not a fund (titles/left-rail/categories)
HEADER_MIN_WIDTH = 80.0          # wide labels tend to be headers
FOOTER_Y_MIN = 520.0             # portrait; matches base_analyzer
FOOTER_Y_MAX = 612.0

# AA page-type allow-list (make liberal; you can trim once you see your actual labels)
AA_TYPES: Set[str] = {
    "asset_allocation_options",
    "asset_allocation_page",
    "asset_allocation_table",
    "asset_returns_page",
    "yearly_asset_returns",
    "aa_page",
}

HEADER_TOKENS = {
    "objective", "investment options", "asset allocation options", "professionally managed",
    "core options", "capital preservation", "income focused", "inflation sensitive",
    "growth", "growth (equity focused)", "– us large cap", "– us small and mid cap", "– world ex-us",
    "legend", "accumulation focused", "retirement income focused", "non-core options",
    "passive", "active"
}

DATE_PAT = re.compile(
    r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b',
    re.IGNORECASE
)

def _norm(s: str) -> str:
    s = " ".join((s or "").split()).lower()
    s = re.sub(r"[^\w\s\-\(\)–/]", "", s)
    return s.strip()

def _is_footer_number(el: Any) -> bool:
    txt = (getattr(el, "content", "") or "").strip()
    if not txt.isdigit():
        return False
    pos = getattr(el, "position", None)
    if not pos:
        return False
    return FOOTER_Y_MIN <= float(pos.y) <= float(FOOTER_Y_MAX)

def _is_header_or_category(el: Any) -> bool:
    txt = _norm(getattr(el, "content", "") or "")
    pos = getattr(el, "position", None)
    if not txt or not pos:
        return False
    if float(pos.x) <= LEFT_RAIL_MAX_X:
        return True
    if txt in HEADER_TOKENS:
        return True
    if float(pos.width or 0.0) >= HEADER_MIN_WIDTH and any(t in txt for t in ("option", "managed")):
        # Be conservative: only treat as header if it is a known token.
        return txt in HEADER_TOKENS
    return False

def _is_date_text(el: Any) -> bool:
    return bool(DATE_PAT.search(getattr(el, "content", "") or ""))

def _near_same_spot(a: Any, b: Any, dx_thresh: float = 8.0, dy_thresh: float = 8.0) -> bool:
    pa = getattr(a, "position", None)
    pb = getattr(b, "position", None)
    if not pa or not pb:
        return False
    dx = abs(float(pa.x) - float(pb.x))
    dy = abs(float(pa.y) - float(pb.y))
    return dx <= dx_thresh and dy <= dy_thresh


class InvestmentOptionsAnalyzer(BasePageAnalyzer):
    """
    IOS page analyzer:
      - Page-number presence/sequence via BasePageAnalyzer
      - Date alignment to selected quarter (no prev-text compare)
      - Role gating: exclude title/date/left-rail/headers/footer numerics from fund list
      - Build AA universe from all AA pages (liberal type allowlist)
      - Check IOS funds against AA; anchor to exact fund element
      - Flag extraneous footer numerics (non-page-number)
      - Collapse add/remove at same spot into a single 'text_changed'
    """
    def __init__(self):
        self.page_type = "investment_options_summary"

    async def analyze(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        draft_pages,
        previous_pages,
        *,
        canonical_funds: Optional[List[Dict[str, Any]]] = None,
        all_draft_pages: Optional[List[List[Any]]] = None,
        draft_page_types: Optional[Dict[int, str]] = None,
        quarter_info: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        differences: List[Dict[str, Any]] = []

        # ---- Logging header
        print("\n=== INVESTMENT OPTIONS ANALYSIS ===")
        anchor_page = draft_pages[0] if isinstance(draft_pages, (list, tuple)) and draft_pages else (draft_pages or "?")
        print(f"[IOS] Anchor page: {anchor_page}")
        print(f"[IOS] Anchoring diffs to page {anchor_page}")
        self._debug_snapshot(draft_elements, anchor_page)

        # ---- Page-number presence / sequence (expected = this page index)
        pn_issues = self._check_page_numbering_consistency(
            draft_elements, previous_elements, draft_pages, previous_pages,
            expected_page_no=draft_pages if isinstance(draft_pages, int) else (draft_pages[0] if draft_pages else None)
        )
        if pn_issues:
            print(f"[IOS][PAGE] Page numbering issues: {len(pn_issues)}")
            differences.extend(pn_issues)
        else:
            print("[IOS][PAGE] ✅ Page numbering parity/sequence OK")

        # ---- Date alignment to selected quarter (only alignment; no prev compare)
        if quarter_info:
            d_issue = self._validate_quarter_date(draft_elements, quarter_info)
            if d_issue:
                differences.append(d_issue)
                print(f"[IOS][DATE] ❌ {d_issue.get('raw_difference')}")
            else:
                q = quarter_info.get("quarter")
                y = quarter_info.get("year")
                print(f"[IOS][DATE] ✅ Date aligns with Q{q} {y} (±5d tolerance).")

        # ---- Extraneous footer numbers (e.g., stray '1' above true page number)
        extras = self._extra_footer_numbers(draft_elements)
        for el in extras:
            differences.append({
                'type': 'extraneous_footer_number',
                'page_type': self.page_type,
                'category': 'structure',
                'raw_difference': 'Unexpected extra number in footer; not the page number.',
                'draft_element': el,
            })

        # ---- Build AA universe for presence checks
        aa_universe = self._build_aa_universe(all_draft_pages, draft_page_types)
        # Build AA index with tokens + metadata for semantic matching
        aa_index = self._build_aa_index(all_draft_pages, draft_page_types)

        # ---- Parse IOS funds (exclude titles, left-rail, headers, dates, footers)
        ios_funds: List[Tuple[str, Any]] = []
        for el in draft_elements or []:
            txt = (getattr(el, "content", "") or "").strip()
            if not txt:
                continue
            if _is_header_or_category(el):
                continue
            if _is_footer_number(el):
                continue
            if _is_date_text(el):
                continue
            # also exclude obvious left titles by tight x
            pos = getattr(el, "position", None)
            if pos and float(pos.x) <= LEFT_RAIL_MAX_X:
                continue

            # Remaining entries are potential funds
            ios_funds.append((txt, el))

        print(f"[IOS][FUNDS] Parsed {len(ios_funds)} IOS fund-like entries")
        # DEBUG: show a sample of IOS funds and their normalized tokens
        try:
            sample_ios = ios_funds[:20]
            print(f"[IOS][FUNDS][SAMPLE] Showing up to {len(sample_ios)} entries:")
            for txt, el in sample_ios:
                print(f"   IOS: raw='{txt}' norm='{self._norm_text_local(txt)}' pos=(x={getattr(getattr(el,'position',None),'x',None)}, y={getattr(getattr(el,'position',None),'y',None)})")
        except Exception as e:
            print(f"[IOS][FUNDS][DEBUG] Failed to print IOS funds sample: {e}")

        # ---- IOS → AA presence checks (prefer semantic matching via aa_index)
        if aa_index:
            # DEBUG: show AA universe sample and size
            try:
                print(f"[IOS][AA][INDEX] entries={len(aa_index)}; showing first 5")
                for i, row in enumerate(aa_index[:5]):
                    print(f"   [AA][{i}] canon='{row['canon']}' tokens={row['tokens']} meta={{asset_class={row.get('asset_class')}, er_bps={row.get('expense_ratio_bps')}, benchmark={row.get('benchmark')}}}")
            except Exception:
                pass

            # Optional: full lists and near-match suggestions
            if DEBUG_IOS_AA:
                try:
                    ios_norms = [self._norm_text_local(txt) for txt, _ in ios_funds]
                    print(f"[IOS][FUNDS][ALL] count={len(ios_norms)} -> {ios_norms}")
                    # Print full AA universe
                    aa_universe_list = sorted([row['canon'] for row in aa_index])
                    print(f"[IOS][AA][UNIVERSE][ALL] count={len(aa_universe_list)} -> {aa_universe_list}")
                except Exception as e:
                    print(f"[IOS][DEBUG] Failed to print full lists: {e}")

            # Build rare token filter (distinctive tokens appearing in <3 AA entries)
            token_freq: Dict[str, int] = {}
            for row in aa_index:
                for t in row['tokens']:
                    token_freq[t] = token_freq.get(t, 0) + 1
            rare_tokens = {t for t, cnt in token_freq.items() if cnt < 3}
            print(f"[IOS][AA][RARE] Rare tokens (<3 occurrences): {sorted(rare_tokens)[:20]}")

            missing = 0
            for fund_text, fund_el in ios_funds:
                ios_norm = _norm(fund_text)
                ios_canon = self._canonicalize(ios_norm)
                ios_tokens = self._tokenize(ios_canon)

                # Heuristic: treat obvious plural group labels as satisfied
                # Examples: "retirement trusts", "index funds", "stable value funds"
                is_plural_group = bool(re.search(r"\b(trusts|funds)\b", ios_norm))
                if is_plural_group:
                    core = self._canonical_core(ios_norm)
                    aa_cores = [self._canonical_core(row['canon']) for row in aa_index]
                    matches = [row['canon'] for row in aa_index if self._canonical_core(row['canon']).startswith(core)]
                    print(f"[IOS][GROUP][DEBUG] IOS plural core: '{core}' from '{ios_norm}'")
                    print(f"[IOS][GROUP][DEBUG] AA cores: {aa_cores}")
                    print(f"[IOS][GROUP][DEBUG] AA prefix matches for core '{core}': {matches}")
                    if matches:
                        print(f"[IOS][GROUP][DEBUG] Plural group '{ios_norm}' satisfied by AA prefix matches: {matches}")
                        continue

                # Semantic matching against AA index
                best = self._best_match(ios_tokens, ios_canon, aa_index, rare_tokens=rare_tokens)
                # Accept if final_score ≥ 0.60 AND weighted_token_score ≥ 0.50 (typo guard)
                if best and best['final_score'] >= 0.60 and best['weighted_token_score'] >= 0.50:
                    emoji = "✅" if best['final_score'] >= 0.75 else "⚠️"
                    print(f"[IOS][MATCH] {emoji} '{fund_text}' -> '{best['aa_row'].get('canon')}' score={best['final_score']:.2f} overlap={best['token_score']:.2f} weighted={best['weighted_token_score']:.2f}")
                    continue
                else:
                    print(f"[IOS][MATCH] ❌ No confident match for '{fund_text}' (best={best['aa_row'].get('canon') if best else None}, score={best['final_score'] if best else None}, weighted={best['weighted_token_score'] if best else None})")

                differences.append({
                    'type': 'ios_fund_missing_on_aa',
                    'page_type': self.page_type,
                    'category': 'content',
                    'raw_difference': f"IOS fund not on AA pages: '{fund_text}'",
                    'draft_element': fund_el,
                })
                missing += 1
                if DEBUG_IOS_AA and aa_index:
                    try:
                        # Print top-3 suggestions by token score
                        suggestions = self._top_suggestions(ios_tokens, aa_index, k=3, rare_tokens=rare_tokens)
                        print(f"[IOS][MISS] ios='{fund_text}' canon='{ios_canon}' tokens={ios_tokens} -> suggestions={[(s['aa_row']['canon'], s['final_score']) for s in suggestions]}")
                    except Exception as e:
                        print(f"[IOS][MISS][DEBUG] Failed to compute suggestions: {e}")
            print(f"[IOS][IOS→AA] IOS-only funds flagged: {missing}")
            # Build set of IOS-only fund element IDs to exclude from prev-vs-draft comparison
            # Use id() since DocumentElement is not hashable
            ios_only_element_ids = {id(fund_el) for fund_text, fund_el in ios_funds 
                                    if any(d.get('draft_element') == fund_el and d.get('type') == 'ios_fund_missing_on_aa' 
                                           for d in differences)}
        else:
            print("[IOS][IOS→AA] AA cache unavailable or empty; skipping IOS→AA presence checks")
            ios_only_element_ids = set()

        # ---- Previous vs Draft: collapse add/remove at same spot → text_changed
        # Pair elements by spatial proximity; only for non-left-rail, non-date, non-footer items.
        prev_payload: List[Tuple[str, Any]] = []
        for el in previous_elements or []:
            t = (getattr(el, "content", "") or "").strip()
            if not t: 
                continue
            if _is_header_or_category(el) or _is_footer_number(el) or _is_date_text(el):
                continue
            pos = getattr(el, "position", None)
            if pos and float(pos.x) <= LEFT_RAIL_MAX_X:
                continue
            prev_payload.append((t, el))

        used_prev: Set[int] = set()
        for new_text, new_el in ios_funds:
            # Skip funds already flagged as IOS-only (missing from AA)
            if id(new_el) in ios_only_element_ids:
                continue
            # find near prev
            match_idx = -1
            for idx, (pt, pel) in enumerate(prev_payload):
                if idx in used_prev:
                    continue
                if _near_same_spot(new_el, pel):
                    match_idx = idx
                    break
            if match_idx >= 0:
                pt, pel = prev_payload[match_idx]
                used_prev.add(match_idx)
                if _norm(pt) != _norm(new_text):
                    differences.append({
                        'type': 'text_changed',
                        'page_type': self.page_type,
                        'category': 'content',
                        'raw_difference': f"Text changed: '{pt}' → '{new_text}'",
                        'previous_element': pel,
                        'draft_element': new_el,
                    })
            else:
                # true added (no close predecessor) — only emit if it's not already flagged as IOS-only vs AA
                # (We can let IOS→AA handle the “missing on AA” significance.)
                pass

        # Any prev elements not paired → removed (optional; skip to avoid duplication)
        # If you want “removed” diffs, uncomment below (but you asked to avoid dupes):
        # for idx, (pt, pel) in enumerate(prev_payload):
        #     if idx not in used_prev:
        #         differences.append({
        #             'type': 'text_removed',
        #             'page_type': self.page_type,
        #             'category': 'content',
        #             'raw_difference': f"Removed from IOS: '{pt}'",
        #             'previous_element': pel,
        #         })

        print(f"[IOS] ✅ Completed analysis, found {len(differences)} total differences.")
        return differences

    # ---------- Helpers ----------

    def _norm_text_local(self, s: str) -> str:
        # use your project’s canonical normalizer if available; this is a safe fallback
        s = " ".join((s or "").split()).lower()
        import re as _re
        s = _re.sub(r"[^\w\s\-']", "", s)
        s = _re.sub(r"\s+", " ", s).strip()
        return s

    def _canonical_core(self, s: str) -> str:
        """Normalize a name to its core fund phrase.
        - Lowercase, collapse whitespace
        - Unify hyphens to spaces
        - Strip benign suffixes: 'fund', 'common trust', 'institutional', 'inst'
        - Remove trailing share-class like tokens (alpha codes 3-6 letters)
        """
        s = (s or "").lower()
        s = re.sub(r"[\u2013\u2014]", "-", s)  # en/em dash to hyphen
        s = re.sub(r"-", " ", s)
        s = re.sub(r"\s+", " ", s).strip()

        # strip common suffixes
        suffixes = [
            " common trust",
            " fund",
            " institutional",
            " inst",
        ]
        for suf in suffixes:
            if s.endswith(suf):
                s = s[: -len(suf)].rstrip()

        # strip trailing share-class like tokens
        s = re.sub(r"\b[a-z]{3,6}$", "", s).strip()
        return s

    # Canonicalization per user's pipeline (broader than _canonical_core)
    def _canonicalize(self, s: str) -> str:
        """
        Produce a stable canonical fund name:
        - lowercase, remove punctuation
        - normalize hyphens to spaces
        - remove wrappers/suffixes: fund, trust, common trust, commingled, collective, inst, institutional
        - remove series codes and trailing alpha codes (3-6 letters)
        - remove lifecycle target-date numbers (e.g., 2030, 2050)
        - collapse spaces
        """
        s = (s or "").lower()
        s = re.sub(r"[\u2013\u2014]", "-", s)
        s = re.sub(r"[^\w\s-]", " ", s)
        s = re.sub(r"-", " ", s)
        s = re.sub(r"\b(series\w*)\b", " ", s)
        # remove wrappers/suffixes
        wrappers = [
            " fund", " trust", " common trust", " commingled", " collective",
            " institutional", " inst"
        ]
        for w in wrappers:
            s = re.sub(rf"{re.escape(w)}\b", " ", s)
        # remove target-date numbers (e.g., 2030) anywhere
        s = re.sub(r"\b\d{4}\b", " ", s)
        # collapse spaces before token-level cleanup
        s = re.sub(r"\s+", " ", s).strip()

        # Token-level cleanup: preserve first token (fund family);
        # only drop trailing share-class codes (alpha 3–6) at the end.
        tokens = s.split()
        if not tokens:
            return s
        # Drop trailing alpha code if present and not a meaningful token
        meaningful = set([
            "index", "value", "growth", "equity", "bond", "international", "total",
            "us", "global", "emerging", "developed", "strategic", "blue", "chip",
            "small", "mid", "large", "cap", "market", "stock",
            "income", "asset", "real", "extended", "diversified", "plus", "core", "stable"
        ])
        if len(tokens) >= 2:
            last = tokens[-1]
            if re.fullmatch(r"[a-z]{3,6}", last) and last not in meaningful:
                tokens = tokens[:-1]
        s = " ".join(tokens)
        return s

    def _tokenize(self, canon: str) -> List[str]:
        if not canon:
            return []
        return canon.split()

    def _token_weights(self) -> Dict[str, int]:
        # Base weights for strategy and modifiers; first token boost handled in scorer
        return {
            # strategy words (high importance)
            "stable": 4, "value": 4, "growth": 4, "core": 4, "equity": 4, "bond": 4, "index": 4,
            "international": 4, "total": 4, "income": 4, "plus": 4,
            # asset modifiers
            "us": 3, "global": 3, "emerging": 3, "developed": 3, "strategic": 3,
            "blue": 3, "chip": 3, "small": 3, "mid": 3, "large": 3, "cap": 3,
            "asset": 3, "real": 3, "extended": 3, "diversified": 3,
            # weak words (including "company" which is often redundant with "stock")
            "market": 1, "stock": 1, "company": 0, "fund": 0, "trust": 0, "common": 0, "inst": 0, "institutional": 0, "series": 0,
        }

    def _token_set_score(self, ios_tokens: List[str], aa_tokens: List[str], rare_tokens: Optional[Set[str]] = None) -> float:
        if not ios_tokens or not aa_tokens:
            return 0.0
        # Filter rare tokens from both sides unless they match
        if rare_tokens:
            ios_filtered = [t for t in ios_tokens if t not in rare_tokens or t in aa_tokens]
            aa_filtered = [t for t in aa_tokens if t not in rare_tokens or t in ios_tokens]
        else:
            ios_filtered = ios_tokens
            aa_filtered = aa_tokens
        inter = set(ios_filtered).intersection(aa_filtered)
        denom = max(len(ios_filtered), len(aa_filtered)) if ios_filtered or aa_filtered else 1
        return len(inter) / float(denom)

    def _weighted_token_score(self, ios_tokens: List[str], aa_tokens: List[str]) -> float:
        weights = self._token_weights()
        # Boost first token (fund family) to weight 10 if present in both
        ios_first = ios_tokens[0] if ios_tokens else None
        aa_first = aa_tokens[0] if aa_tokens else None
        def w(t: str) -> int:
            base = weights.get(t, 1)
            return base
        u = set(ios_tokens).union(aa_tokens)
        i = set(ios_tokens).intersection(aa_tokens)
        num = sum(w(t) for t in i)
        den = sum(w(t) for t in u)
        # Apply first-token boost when families align
        if ios_first and aa_first and ios_first == aa_first:
            num += 10
            den += 10
        if den == 0:
            return 0.0
        return num / float(den)

    def _context_score(self, ios_meta: Dict[str, Any], aa_meta: Dict[str, Any]) -> Tuple[float, float]:
        """
        Returns (asset_class_match, benchmark_match) in [0,1].
        - asset_class: 1 if tokens overlap significantly, else 0; soft 0.5 for partial
        - benchmark: 1 for exact norm match, 0 otherwise
        """
        ac_ios = self._norm_text_local(ios_meta.get("asset_class", "")) if ios_meta else ""
        ac_aa = self._norm_text_local(aa_meta.get("asset_class", "")) if aa_meta else ""
        bc_ios = self._norm_text_local(ios_meta.get("benchmark", "")) if ios_meta else ""
        bc_aa = self._norm_text_local(aa_meta.get("benchmark", "")) if aa_meta else ""

        ac_score = 0.0
        if ac_ios and ac_aa:
            t_ios = set(ac_ios.split())
            t_aa = set(ac_aa.split())
            inter = len(t_ios & t_aa)
            if inter >= 2:
                ac_score = 1.0
            elif inter == 1:
                ac_score = 0.5
        bm_score = 1.0 if bc_ios and bc_ios == bc_aa else 0.0
        return ac_score, bm_score

    def _final_score(self, token_score: float, weighted_token_score: float, ac_score: float, bm_score: float) -> float:
        return 0.6 * token_score + 0.2 * weighted_token_score + 0.1 * ac_score + 0.1 * bm_score

    def _best_match(self, ios_tokens: List[str], ios_canon: str, aa_index: List[Dict[str, Any]], ios_meta: Optional[Dict[str, Any]] = None, rare_tokens: Optional[Set[str]] = None) -> Optional[Dict[str, Any]]:
        best = None
        for row in aa_index:
            token_score = self._token_set_score(ios_tokens, row['tokens'], rare_tokens=rare_tokens)
            weighted_score = self._weighted_token_score(ios_tokens, row['tokens'])
            ac_score, bm_score = self._context_score(ios_meta or {}, row)
            final = self._final_score(token_score, weighted_score, ac_score, bm_score)
            cand = {
                'aa_row': row,
                'token_score': token_score,
                'weighted_token_score': weighted_score,
                'asset_class_score': ac_score,
                'benchmark_score': bm_score,
                'final_score': final,
            }
            if not best or cand['final_score'] > best['final_score']:
                best = cand
        return best

    def _top_suggestions(self, ios_tokens: List[str], aa_index: List[Dict[str, Any]], k: int = 3, rare_tokens: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        scores = []
        for row in aa_index:
            token_score = self._token_set_score(ios_tokens, row['tokens'], rare_tokens=rare_tokens)
            weighted_score = self._weighted_token_score(ios_tokens, row['tokens'])
            ac_score, bm_score = self._context_score({}, row)
            final = self._final_score(token_score, weighted_score, ac_score, bm_score)
            scores.append({
                'aa_row': row,
                'token_score': token_score,
                'weighted_token_score': weighted_score,
                'asset_class_score': ac_score,
                'benchmark_score': bm_score,
                'final_score': final,
            })
        scores.sort(key=lambda x: x['final_score'], reverse=True)
        return scores[:k]

    def _build_aa_index(self, all_draft_pages: Optional[List[List[Any]]], draft_page_types: Optional[Dict[int, str]]) -> List[Dict[str, Any]]:
        """
        Build a list of AA rows with canonical name, tokens, and optional metadata.
        Prefers shared AA cache if present, falling back to heuristic scan.
        Expected AA row fields (optional): name, norm, asset_class, expense_ratio_bps, benchmark.
        """
        rows: List[Dict[str, Any]] = []
        try:
            aa_cache = aa_get_shared()
            if isinstance(aa_cache, dict) and aa_cache:
                for page_num, page_rows in aa_cache.items():
                    for r in page_rows or []:
                        name = r.get('norm') or self._norm_text_local(r.get('name', '') or '')
                        canon = self._canonicalize(name)
                        tokens = self._tokenize(canon)
                        rows.append({
                            'canon': canon,
                            'tokens': tokens,
                            'asset_class': r.get('asset_class'),
                            'expense_ratio_bps': r.get('expense_ratio_bps'),
                            'benchmark': r.get('benchmark'),
                        })
                return rows
        except Exception:
            pass

        # Fallback: build from heuristic universe (names only)
        uni = self._build_aa_universe(all_draft_pages, draft_page_types)
        for name in uni:
            canon = self._canonicalize(name)
            tokens = self._tokenize(canon)
            rows.append({'canon': canon, 'tokens': tokens})
        return rows

    def _levenshtein(self, a: str, b: str) -> int:
        """Compute Levenshtein edit distance between two short strings."""
        la, lb = len(a), len(b)
        if la == 0:
            return lb
        if lb == 0:
            return la
        # DP table
        dp = [[0] * (lb + 1) for _ in range(la + 1)]
        for i in range(la + 1):
            dp[i][0] = i
        for j in range(lb + 1):
            dp[0][j] = j
        for i in range(1, la + 1):
            for j in range(1, lb + 1):
                cost = 0 if a[i - 1] == b[j - 1] else 1
                dp[i][j] = min(
                    dp[i - 1][j] + 1,      # deletion
                    dp[i][j - 1] + 1,      # insertion
                    dp[i - 1][j - 1] + cost  # substitution
                )
        return dp[la][lb]

    def _closest_matches(self, ios_norm: str, aa_universe: Set[str], k: int = 3) -> List[Tuple[str, int]]:
        """Return top-k closest AA names to ios_norm by edit distance."""
        scores: List[Tuple[str, int]] = []
        for name in aa_universe:
            scores.append((name, self._levenshtein(ios_norm, name)))
        scores.sort(key=lambda t: t[1])
        return scores[:k]

    def _build_aa_universe(
            self,
            all_draft_pages: Optional[List[List[Any]]],
            draft_page_types: Optional[Dict[int, str]],
        ) -> Set[str]:
        """
        Build the AA universe (normalized fund names) for IOS presence checks.

        1) Primary: use aa_shared cache (populated by AA extractor analyzers).
        2) Fallback: heuristic scan over AA page types to collect likely fund names.
        """
        # -------- PRIMARY: shared extractor cache --------
        try:
            aa_cache = aa_get_shared()  # Dict[int, List[Dict[str, Any]]]
            if isinstance(aa_cache, dict) and aa_cache:
                total_rows = sum(len(rows) for rows in aa_cache.values())
                print(f"[IOS][AA] Using shared AA cache: {len(aa_cache)} page(s), {total_rows} row(s)")
                names: Set[str] = set()
                for page_num, rows in aa_cache.items():
                    for row in rows or []:
                        nm = (row.get("norm") or self._norm_text_local(row.get("name", ""))).strip()
                        if nm:
                            names.add(nm)
                print(f"[IOS][AA] Universe from cache -> size={len(names)}")
                return names
            else:
                print("[IOS][AA] Shared cache empty; falling back to heuristic scan")
        except Exception as e:
            print(f"[IOS][AA] WARN: unable to read shared cache ({e}); falling back to heuristic scan")

        # -------- FALLBACK: heuristic scan of raw pages --------
        if not all_draft_pages or not draft_page_types:
            print("[IOS][AA] Missing all_draft_pages or draft_page_types (fallback path)")
            return set()

        labels_seen: Set[str] = set()
        aa_names: Set[str] = set()

        for page_num, page_elems in enumerate(all_draft_pages, start=1):
            ptype = draft_page_types.get(page_num)
            if ptype:
                labels_seen.add(ptype)
            if not ptype or ptype not in AA_TYPES:
                continue

            for el in page_elems or []:
                t = (getattr(el, "content", "") or "").strip()
                if not t:
                    continue
                nt = self._norm_text_local(t)
                if not nt:
                    continue

                # Skip obvious non-row tokens if your file defines these:
                # - HEADER_TOKENS: set of headings like "Objective", "Legend", etc.
                # - _is_footer_number(el): recognizes footer page numbers
                # - DATE_PAT: regex for dates
                try:
                    if 'HEADER_TOKENS' in globals() and nt in HEADER_TOKENS:
                        continue
                except Exception:
                    pass
                try:
                    if '_is_footer_number' in globals() and callable(_is_footer_number):
                        if _is_footer_number(el):
                            continue
                except Exception:
                    pass
                try:
                    if 'DATE_PAT' in globals() and DATE_PAT.search(t):
                        continue
                except Exception:
                    pass

                # Skip lone digits (row labels aren't just numbers)
                if nt.isdigit():
                    continue

                aa_names.add(nt)

        print(f"[IOS][AA] Built AA universe size={len(aa_names)} from types={sorted(labels_seen)} (fallback path)")
        return aa_names

    def _debug_snapshot(self, elements: List[Any], anchor_page: Any, max_lines: int = 60) -> None:
        print(f"[IOS][DBG] ===== Page snapshot (IOS) page={anchor_page} (showing up to {max_lines}) =====")
        count = 0
        for el in elements or []:
            if count >= max_lines:
                break
            t = (getattr(el, "content", "") or "").strip()
            pos = getattr(el, "position", None)
            if not t or not pos:
                continue
            print(f"[IOS][DBG] text='{t}' | page={getattr(el,'page',anchor_page)} | pos=(x={pos.x}, y={pos.y}, w={getattr(pos,'width',0)}, h={getattr(pos,'height',0)})")
            count += 1
        print(f"[IOS][DBG] ===== End snapshot ({count} lines printed) =====")
