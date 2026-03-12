# analyzers/aa_shared.py

from typing import Dict, List, Any, Optional

# Internal store: page_num -> list of AA rows (each row dict has name/norm/current_value/current_pct/prior_value/prior_pct)
_AA_BY_PAGE: Dict[int, List[Dict[str, Any]]] = {}

def clear_shared() -> None:
    """Clear the in-memory AA cache."""
    _AA_BY_PAGE.clear()

def set_shared(by_page: Dict[int, List[Dict[str, Any]]]) -> None:
    """
    Replace the entire AA cache with a new mapping of page_num -> rows.
    """
    _AA_BY_PAGE.clear()
    _AA_BY_PAGE.update(by_page or {})
    print(f"[AA_SHARED] Cache set with {len(_AA_BY_PAGE)} pages, total rows={sum(len(v) for v in _AA_BY_PAGE.values())}")
    # Debug: print cache contents
    for page, rows in _AA_BY_PAGE.items():
        print(f"[AA_SHARED] Page {page}: {len(rows)} rows")
        for i, row in enumerate(rows[:5]):
            print(f"   [{i}] {row}")
        if len(rows) > 5:
            print(f"   ... ({len(rows)-5} more rows)")


def get_shared(page: Optional[int] = None) -> Dict[int, List[Dict[str, Any]]] | List[Dict[str, Any]]:
    """
    If page is None, return the whole map {page: rows}.
    If page is given, return rows for that page (or empty list).
    """
    if page is None:
        print(f"[AA_SHARED] get_shared called: returning {len(_AA_BY_PAGE)} pages")
        for page_num, rows in _AA_BY_PAGE.items():
            print(f"   Page {page_num}: {len(rows)} rows")
        return dict(_AA_BY_PAGE)
    print(f"[AA_SHARED] get_shared called for page {page}: {len(_AA_BY_PAGE.get(page, []))} rows")
    return list(_AA_BY_PAGE.get(page, []))
