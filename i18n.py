"""Bilingual (EN / FA) localization helpers and persisted user language preferences."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from config import BASE_DIR, DEFAULT_LANG, PREFS_PATH

logger = logging.getLogger(__name__)

SUPPORTED_LANGS = ("en", "fa")
LOCALES_DIR = BASE_DIR / "locales"
FA_DIGITS_MAP = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_CATALOGS: dict[str, dict[str, Any]] = {}
_PREFS_CACHE: dict[str, str] | None = None


def _load_catalogs() -> dict[str, dict[str, Any]]:
    if _CATALOGS:
        return _CATALOGS
    for code in SUPPORTED_LANGS:
        path = LOCALES_DIR / f"{code}.json"
        if path.exists():
            _CATALOGS[code] = json.loads(path.read_text(encoding="utf-8"))
        else:
            logger.warning("Missing locale file: %s", path)
            _CATALOGS[code] = {}
    return _CATALOGS


def normalize_lang(lang: str | None) -> str:
    if lang and lang.lower() in SUPPORTED_LANGS:
        return lang.lower()
    return DEFAULT_LANG


def _load_prefs() -> dict[str, str]:
    global _PREFS_CACHE
    if _PREFS_CACHE is not None:
        return _PREFS_CACHE
    path = Path(PREFS_PATH)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _PREFS_CACHE = {
                    str(k): str(v) for k, v in raw.items() if str(v) in SUPPORTED_LANGS
                }
                return _PREFS_CACHE
        except Exception as exc:
            logger.warning("Could not read user prefs from %s: %s", path, exc)
    _PREFS_CACHE = {}
    return _PREFS_CACHE


def _save_prefs(prefs: dict[str, str]) -> None:
    path = Path(PREFS_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".prefs_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(prefs, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def get_user_lang(user_id: int | None) -> str:
    if user_id is None:
        return DEFAULT_LANG
    prefs = _load_prefs()
    return normalize_lang(prefs.get(str(user_id)))


def set_user_lang(user_id: int, lang: str) -> str:
    target = normalize_lang(lang)
    prefs = _load_prefs()
    prefs[str(user_id)] = target
    _save_prefs(prefs)
    return target


def reset_prefs_cache() -> None:
    """Clear the in-memory preference cache (useful in tests)."""
    global _PREFS_CACHE
    _PREFS_CACHE = None


def _lookup(catalog: dict[str, Any], key: str) -> Any:
    node: Any = catalog
    for part in key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def t(lang: str, key: str, **kwargs: Any) -> str:
    """Look up a localized string by dot-path key with English fallback."""
    catalogs = _load_catalogs()
    norm = normalize_lang(lang)
    val = _lookup(catalogs.get(norm, {}), key)
    if val is None and norm != "en":
        val = _lookup(catalogs.get("en", {}), key)
    if val is None:
        return key
    text = str(val)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            return text
    return text


def to_fa_digits(value: Any) -> str:
    return str(value).translate(FA_DIGITS_MAP)


def localize_digits(value: Any, lang: str = "en") -> str:
    s = str(value)
    return to_fa_digits(s) if normalize_lang(lang) == "fa" else s


def fmt_num(val: Any, decimals: int = 2, suffix: str = "", lang: str = "en") -> str:
    if val is None or val == "":
        return "—"
    try:
        formatted = f"{float(val):,.{decimals}f}"
    except (TypeError, ValueError):
        return str(val)
    if normalize_lang(lang) == "fa":
        fa_suffix = "٪" if suffix == "%" else suffix
        return to_fa_digits(formatted) + fa_suffix
    return formatted + suffix


def fmt_signed_num(val: Any, decimals: int = 4, lang: str = "en") -> str:
    try:
        num = float(val or 0.0)
    except (TypeError, ValueError):
        return "0"
    sign = "+" if num >= 0 else "−"
    formatted = f"{abs(num):,.{decimals}f}"
    if normalize_lang(lang) == "fa":
        return f"{sign}{to_fa_digits(formatted)}"
    return f"{sign}{formatted}"


def fmt_int(val: Any, lang: str = "en") -> str:
    try:
        formatted = f"{int(val or 0):,}"
    except (TypeError, ValueError):
        formatted = "0"
    return to_fa_digits(formatted) if normalize_lang(lang) == "fa" else formatted


def translate_status(status: str | None, lang: str = "en") -> str:
    key = str(status or "unknown")
    catalogs = _load_catalogs()
    val = _lookup(catalogs.get(normalize_lang(lang), {}), f"status.{key}")
    if val is not None:
        return str(val)
    return key


def translate_placement(placement: str | None, lang: str = "en") -> str:
    key = str(placement or "")
    if not key:
        return "—"
    catalogs = _load_catalogs()
    val = _lookup(catalogs.get(normalize_lang(lang), {}), f"placements.{key}")
    return str(val) if val is not None else key


def translate_action_type(action_type: str | None, lang: str = "en") -> str:
    key = str(action_type or "")
    if not key:
        return "—"
    catalogs = _load_catalogs()
    val = _lookup(catalogs.get(normalize_lang(lang), {}), f"action_types.{key}")
    return str(val) if val is not None else key


def translate_peer_type(peer_type: str | None, lang: str = "en") -> str:
    key = str(peer_type or "other")
    catalogs = _load_catalogs()
    val = _lookup(catalogs.get(normalize_lang(lang), {}), f"peer_types.{key}")
    return str(val) if val is not None else key


def translate_api_error(code: str | None, lang: str = "en") -> str:
    key = str(code or "")
    if not key:
        return ""
    catalogs = _load_catalogs()
    val = _lookup(catalogs.get(normalize_lang(lang), {}), f"api_errors.{key}")
    return str(val) if val is not None else key


def translate_schedule(schedule_str: str, lang: str = "en") -> str:
    if normalize_lang(lang) != "fa" or not schedule_str:
        return schedule_str
    out = schedule_str
    for eng in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
        out = out.replace(f"{eng}:", f"{t('fa', f'weekdays.{eng}')}:")
    out = out.replace("(viewer TZ)", f"({t('fa', 'weekdays.viewer_tz')})")
    if out.startswith("None"):
        out = t("fa", "weekdays.none") + out[4:]
    return out
