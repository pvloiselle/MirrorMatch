# analyzers/manager_rankings_shared.py

from typing import Dict, Any, Optional

# Internal store: {"funds": {canon_name: {"ranks_by_year": {year: set[int]}, "raw_names": set[str]}}}
_MANAGER_RANKINGS: Dict[str, Any] = {}


def clear_shared() -> None:
    """Clear the in-memory manager rankings cache."""
    _MANAGER_RANKINGS.clear()


def set_shared(funds_map: Dict[str, Dict[str, Any]]) -> None:
    """
    Replace the entire manager rankings cache with a new mapping.
    funds_map: {canon_name: {"ranks_by_year": {year: set[int]}, "raw_names": set[str]}}
    """
    _MANAGER_RANKINGS.clear()
    _MANAGER_RANKINGS["funds"] = funds_map or {}
    print(f"[MANAGER_RANKINGS_SHARED] Cache set with {len(_MANAGER_RANKINGS.get('funds', {}))} funds")


def get_shared() -> Dict[str, Any]:
    """
    Return the current manager rankings cache.
    """
    if "funds" not in _MANAGER_RANKINGS:
        _MANAGER_RANKINGS["funds"] = {}
    print(f"[MANAGER_RANKINGS_SHARED] get_shared called: {len(_MANAGER_RANKINGS.get('funds', {}))} funds")
    return dict(_MANAGER_RANKINGS)
