# analyzers/returns_shared.py

from typing import Dict, Any, Optional

# Internal store: page_num -> {"columns": [...], "rows": [[...], ...]}
_RETURNS_BY_PAGE: Dict[int, Dict[str, Any]] = {}


def clear_shared() -> None:
    """Clear the in-memory returns cache."""
    _RETURNS_BY_PAGE.clear()


def set_shared(by_page: Dict[int, Dict[str, Any]]) -> None:
    """
    Replace the entire returns cache with a new mapping of page_num -> table.
    Each table is {"columns": [...], "rows": [[...], ...]}.
    """
    _RETURNS_BY_PAGE.clear()
    _RETURNS_BY_PAGE.update(by_page or {})
    print(f"[RETURNS_SHARED] Cache set with {len(_RETURNS_BY_PAGE)} pages")
    for page, table in _RETURNS_BY_PAGE.items():
        rows = table.get("rows", []) if isinstance(table, dict) else []
        print(f"[RETURNS_SHARED] Page {page}: {len(rows)} rows")


def get_shared(page: Optional[int] = None) -> Dict[int, Dict[str, Any]] | Dict[str, Any]:
    """
    If page is None, return the whole map {page: table}.
    If page is given, return the table for that page (or empty dict).
    """
    if page is None:
        print(f"[RETURNS_SHARED] get_shared called: returning {len(_RETURNS_BY_PAGE)} pages")
        for page_num, table in _RETURNS_BY_PAGE.items():
            rows = table.get("rows", []) if isinstance(table, dict) else []
            print(f"   Page {page_num}: {len(rows)} rows")
        return dict(_RETURNS_BY_PAGE)
    print(f"[RETURNS_SHARED] get_shared called for page {page}: {len(_RETURNS_BY_PAGE.get(page, {}).get('rows', []))} rows")
    return dict(_RETURNS_BY_PAGE.get(page, {}))
