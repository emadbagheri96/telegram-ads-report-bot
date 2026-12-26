"""Export Telegram Ads snapshots to analysis-ready ZIP (CSVs + JSON + Markdown)."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime
from typing import Any

from config import TZ
from i18n import (
    fmt_int as i18n_fmt_int,
    fmt_num as i18n_fmt_num,
    normalize_lang,
    t,
    translate_api_error,
    translate_status,
)


CORE_CSV_COLUMNS = {
    "ad_id",
    "title",
    "ad_title",
    "status",
    "ad_status",
    "date_utc",
    "date_iso",
    "month",
    "currency",
    "views",
    "clicks",
    "joins",
    "actions",
    "spent_budget",
    "remaining_budget",
    "cpm",
    "amount",
    "peer_type",
}


def _is_effectively_empty(val: Any) -> bool:
    if val is None or val == "" or val == [] or val == {}:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)) and val == 0:
        return True
    return False


def _write_csv_bytes(
    rows: list[dict[str, Any]],
    fieldnames: list[str],
    drop_empty_cols: bool = False,
) -> bytes:
    """Encode rows as UTF-8 with BOM so Persian/Unicode opens cleanly in Excel."""
    active_fields = list(fieldnames)
    if drop_empty_cols and rows:
        active_fields = [
            f
            for f in fieldnames
            if f in CORE_CSV_COLUMNS or any(not _is_effectively_empty(r.get(f)) for r in rows)
        ]

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=active_fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        cleaned = {}
        for f in active_fields:
            val = row.get(f, "")
            if val is None:
                val = ""
            elif isinstance(val, (dict, list)):
                val = json.dumps(val, ensure_ascii=False)
            cleaned[f] = val
        writer.writerow(cleaned)
    return buf.getvalue().encode("utf-8-sig")


def _fmt(val: Any, decimals: int = 2, suffix: str = "", lang: str = "en") -> str:
    if val is None or val == "":
        return "—"
    return i18n_fmt_num(val, decimals=decimals, suffix=suffix, lang=lang)


def build_ads_csv_rows(ads: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    fields = [
        "ad_id",
        "title",
        "status",
        "is_paused",
        "placement",
        "currency",
        "cpm",
        "effective_cpm",
        "spent_budget",
        "remaining_budget",
        "total_allocated_budget",
        "budget_utilization_pct",
        "daily_spent_budget",
        "daily_budget_limit",
        "views",
        "opens",
        "clicks",
        "joins",
        "actions",
        "action_type",
        "ctr_pct",
        "open_rate_pct",
        "cvr_click_to_action_pct",
        "cvr_click_to_join_pct",
        "action_rate_pct",
        "cpc",
        "cpa",
        "cpj",
        "impression_frequency",
        "impression_frequency_period",
        "promote_url",
        "text_clean",
        "button",
        "website_name",
        "created_date_iso",
        "activate_date_iso",
        "deactivate_date_iso",
        "schedule_readable",
        "target_type",
        "target_languages",
        "target_topics",
        "target_exclude_topics",
        "target_channels",
        "target_exclude_channels",
        "target_bots",
        "target_exclude_bots",
        "target_countries",
        "target_locations",
        "target_audiences",
        "target_search_queries",
        "decline_reason_text",
        "photo_url",
        "video_url",
    ]
    rows: list[dict[str, Any]] = []
    for a in ads:
        kpis = a.get("kpis") or {}
        ts = a.get("target_summary") or {}
        photo = a.get("photo") or {}
        video = a.get("video") or {}
        rows.append(
            {
                **a,
                **kpis,
                **ts,
                "photo_url": photo.get("photo_url", "") if isinstance(photo, dict) else "",
                "video_url": video.get("video_url", "") if isinstance(video, dict) else "",
            }
        )
    return fields, rows


def build_markdown_summary(snapshot: dict[str, Any], lang: str = "en") -> str:
    lg = normalize_lang(lang)
    meta = snapshot.get("meta") or {}
    acct = snapshot.get("account") or {}
    info = snapshot.get("account_info") or {}
    summary = snapshot.get("summary") or {}
    cur = summary.get("currency") or acct.get("currency") or ""
    ads = snapshot.get("ads") or []
    monthly = snapshot.get("monthly_reports") or []

    acct_title = acct.get("title") or info.get("title") or t(lg, "summary.account_fallback")
    bool_yes = "بله" if lg == "fa" else "Yes"
    bool_no = "خیر" if lg == "fa" else "No"
    status_counts = summary.get("ad_status_counts") or {}
    statuses_str = ", ".join(
        f"{translate_status(k, lg)}: {i18n_fmt_int(v, lg)}" for k, v in sorted(status_counts.items())
    ) or "—"

    lines: list[str] = []
    if lg == "fa":
        lines.extend(['<div dir="rtl">', ""])

    lines.extend([
        t(lg, "markdown.title", title=acct_title),
        "",
        t(lg, "markdown.generated", dt=meta.get("generated_at_local", ""), tz=meta.get("timezone", "UTC")),
        t(lg, "markdown.account_id", val=acct.get("account_id", "")),
        t(lg, "markdown.currency", val=cur),
        t(
            lg,
            "markdown.window",
            days=i18n_fmt_int(meta.get("stats_days", 0), lg),
            has_5m=bool_yes if meta.get("include_5min") else bool_no,
            clean=bool_yes if meta.get("remove_zeros") else bool_no,
        ),
    ])
    removed_total = (meta.get("removed_zero_rows") or {}).get("total_removed", 0)
    if meta.get("remove_zeros"):
        lines.append(t(lg, "markdown.removed_note", count=i18n_fmt_int(removed_total, lg)))

    lines.extend([
        "",
        t(lg, "markdown.sec1"),
        t(lg, "markdown.spent", val=_fmt(summary.get("account_spent_budget"), 4, lang=lg), cur=cur),
        t(lg, "markdown.remaining", val=_fmt(summary.get("account_remaining_budget"), 4, lang=lg), cur=cur),
        t(lg, "markdown.allocated", val=_fmt(summary.get("account_ads_budget"), 4, lang=lg), cur=cur),
        t(lg, "markdown.total_ads", count=i18n_fmt_int(summary.get("total_ads", 0), lg), statuses=statuses_str),
        "",
        t(lg, "markdown.sec2"),
        t(lg, "markdown.sec2_header"),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])

    for label, key in [
        (t(lg, "markdown.w_7d"), "last_7d"),
        (t(lg, "markdown.w_30d"), "last_30d"),
        (t(lg, "markdown.w_period", days=i18n_fmt_int(meta.get("stats_days", 90), lg)), "period_total"),
        (t(lg, "markdown.w_life"), "current_ads_lifetime"),
    ]:
        s = summary.get(key) or {}
        lines.append(
            f"| {label} | {i18n_fmt_int(s.get('views') or 0, lg)} | {i18n_fmt_int(s.get('clicks') or 0, lg)} "
            f"| {_fmt(s.get('ctr_pct'), 2, '%', lang=lg)} | {i18n_fmt_int(s.get('joins') or 0, lg)} "
            f"| {i18n_fmt_int(s.get('actions') or 0, lg)} | {_fmt(s.get('cvr_click_to_action_pct'), 2, '%', lang=lg)} "
            f"| {_fmt(s.get('spent_budget'), 4, lang=lg)} {cur} | {_fmt(s.get('effective_cpm'), 4, lang=lg)} "
            f"| {_fmt(s.get('cpc'), 5, lang=lg)} | {_fmt(s.get('cpa'), 4, lang=lg)} |"
        )

    lines.extend([
        "",
        t(lg, "markdown.sec3"),
        t(lg, "markdown.sec3_header"),
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for a in ads:
        k = a.get("kpis") or {}
        title = str(a.get("title") or "").replace("|", "\\|")
        lines.append(
            f"| {a.get('ad_id')} | {title} | {translate_status(a.get('status'), lg)} | {_fmt(a.get('cpm'), 3, lang=lg)} "
            f"| {_fmt(a.get('spent_budget'), 4, lang=lg)} | {_fmt(a.get('remaining_budget'), 4, lang=lg)} "
            f"| {i18n_fmt_int(a.get('views') or 0, lg)} | {i18n_fmt_int(a.get('clicks') or 0, lg)} "
            f"| {_fmt(k.get('ctr_pct'), 2, '%', lang=lg)} | {i18n_fmt_int(a.get('actions') or 0, lg)} "
            f"| {_fmt(k.get('cpa'), 4, lang=lg)} | {_fmt(k.get('effective_cpm'), 4, lang=lg)} |"
        )

    if monthly:
        by_month: dict[str, dict[str, float]] = {}
        for r in monthly:
            m = str(r.get("month") or "")
            agg = by_month.setdefault(m, {"views": 0, "clicks": 0, "joins": 0, "actions": 0, "spent": 0.0, "ads": 0})
            agg["views"] += int(r.get("views") or 0)
            agg["clicks"] += int(r.get("clicks") or 0)
            agg["joins"] += int(r.get("joins") or 0)
            agg["actions"] += int(r.get("actions") or 0)
            agg["spent"] += float(r.get("spent_budget") or 0.0)
            agg["ads"] += 1

        lines.extend([
            "",
            t(lg, "markdown.sec4"),
            t(lg, "markdown.sec4_header"),
            "|---|---:|---:|---:|---:|---:|---:|",
        ])
        for m in sorted(by_month.keys(), reverse=True):
            agg = by_month[m]
            ctr = (agg["clicks"] / agg["views"] * 100.0) if agg["views"] > 0 else None
            lines.append(
                f"| {m} | {i18n_fmt_int(agg['ads'], lg)} | {i18n_fmt_int(agg['views'], lg)} | {i18n_fmt_int(agg['clicks'], lg)} "
                f"| {_fmt(ctr, 2, '%', lang=lg)} | {i18n_fmt_int(agg['actions'], lg)} | {_fmt(agg['spent'], 4, lang=lg)} {cur} |"
            )

    lines.extend(["", t(lg, "markdown.sec5")])
    for ep, info_ep in (meta.get("api_coverage") or {}).items():
        if info_ep.get("ok"):
            lines.append(t(lg, "markdown.ep_ok", ep=ep, info=info_ep))
        else:
            err_text = translate_api_error(info_ep.get("error"), lg)
            lines.append(t(lg, "markdown.ep_err", ep=ep, err=err_text))

    if lg == "fa":
        lines.extend(["", "</div>"])

    return "\n".join(lines) + "\n"


def build_export_zip(snapshot: dict[str, Any], lang: str = "en") -> tuple[str, bytes]:
    """Package the complete snapshot into a ZIP archive containing JSON, CSVs, and Markdown."""
    meta = snapshot.get("meta") or {}
    clean_mode = bool(meta.get("remove_zeros", False))
    tag = "clean" if clean_mode else "raw"
    ts_str = datetime.now(TZ).strftime("%Y%m%d_%H%M%S")
    filename = f"telegram_ads_{tag}_{ts_str}.zip"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. Complete JSON
        zf.writestr(
            "full_report.json",
            json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8"),
        )

        # 2. Markdown executive summary (localized in user's active language)
        zf.writestr("summary.md", build_markdown_summary(snapshot, lang=lang).encode("utf-8"))

        # 3. Ads overview CSV
        ad_fields, ad_rows = build_ads_csv_rows(snapshot.get("ads") or [])
        zf.writestr("ads_overview.csv", _write_csv_bytes(ad_rows, ad_fields, drop_empty_cols=clean_mode))

        # 4. Account daily stats CSV
        stat_fields = [
            "date_utc",
            "from_time",
            "to_time",
            "from_time_iso",
            "to_time_iso",
            "currency",
            "views",
            "opens",
            "clicks",
            "joins",
            "actions",
            "spent_budget",
            "ctr_pct",
            "open_rate_pct",
            "cvr_click_to_action_pct",
            "cvr_click_to_join_pct",
            "action_rate_pct",
            "effective_cpm",
            "cpc",
            "cpa",
            "cpj",
        ]
        zf.writestr(
            "account_daily_stats.csv",
            _write_csv_bytes(snapshot.get("account_daily_stats") or [], stat_fields, drop_empty_cols=clean_mode),
        )

        # 5. Per-ad daily stats CSV
        ad_stat_fields = ["ad_id", "ad_title", "ad_status"] + stat_fields
        zf.writestr(
            "ad_daily_stats.csv",
            _write_csv_bytes(snapshot.get("ad_daily_stats") or [], ad_stat_fields, drop_empty_cols=clean_mode),
        )

        # 6. Optional 5-min stats CSVs
        if snapshot.get("account_5min_stats"):
            zf.writestr(
                "account_5min_stats.csv",
                _write_csv_bytes(snapshot["account_5min_stats"], stat_fields, drop_empty_cols=clean_mode),
            )
        if snapshot.get("ad_5min_stats"):
            zf.writestr(
                "ad_5min_stats.csv",
                _write_csv_bytes(snapshot["ad_5min_stats"], ad_stat_fields, drop_empty_cols=clean_mode),
            )

        # 7. Monthly reports CSV (includes deleted ads)
        monthly_fields = [
            "month",
            "ad_id",
            "ad_title",
            "ad_is_deleted",
            "currency",
            "views",
            "opens",
            "clicks",
            "joins",
            "actions",
            "spent_budget",
            "ctr_pct",
            "cvr_click_to_action_pct",
            "action_rate_pct",
            "effective_cpm",
            "cpc",
            "cpa",
            "cpj",
        ]
        zf.writestr(
            "monthly_reports.csv",
            _write_csv_bytes(snapshot.get("monthly_reports") or [], monthly_fields, drop_empty_cols=clean_mode),
        )

        # 8. Account transactions CSV
        acct_tx_fields = [
            "date",
            "date_iso",
            "currency",
            "amount",
            "peer_type",
            "peer_ad_id",
            "peer_ad_title",
            "peer_account_id",
            "peer",
        ]
        zf.writestr(
            "account_transactions.csv",
            _write_csv_bytes(snapshot.get("account_transactions") or [], acct_tx_fields, drop_empty_cols=clean_mode),
        )

        # 9. Per-ad transactions CSV
        ad_tx_fields = [
            "ad_id",
            "ad_title",
            "date",
            "date_iso",
            "currency",
            "amount",
            "peer_type",
            "peer_views",
            "peer",
        ]
        zf.writestr(
            "ad_transactions.csv",
            _write_csv_bytes(snapshot.get("ad_transactions") or [], ad_tx_fields, drop_empty_cols=clean_mode),
        )

        # 10. Optional audiences, pixel events, related accounts
        if snapshot.get("audiences"):
            zf.writestr(
                "audiences.csv",
                _write_csv_bytes(
                    snapshot["audiences"],
                    ["audience_id", "title", "size", "ads_count", "created_date", "updated_date"],
                    drop_empty_cols=clean_mode,
                ),
            )
        if snapshot.get("pixel_events"):
            zf.writestr(
                "pixel_events.csv",
                _write_csv_bytes(
                    snapshot["pixel_events"],
                    [
                        "event_id",
                        "title",
                        "type",
                        "status",
                        "ads_count",
                        "created_date",
                        "last_triggered_date",
                        "auto_created",
                    ],
                    drop_empty_cols=clean_mode,
                ),
            )
        if snapshot.get("related_accounts"):
            zf.writestr(
                "related_accounts.csv",
                _write_csv_bytes(
                    snapshot["related_accounts"],
                    ["account_id", "title", "currency", "spent_budget", "remaining_budget", "ads_budget"],
                    drop_empty_cols=clean_mode,
                ),
            )

    return filename, buf.getvalue()


def build_json_export(snapshot: dict[str, Any]) -> tuple[str, bytes]:
    clean_mode = bool((snapshot.get("meta") or {}).get("remove_zeros", False))
    tag = "clean" if clean_mode else "raw"
    ts_str = datetime.now(TZ).strftime("%Y%m%d_%H%M%S")
    filename = f"telegram_ads_{tag}_{ts_str}.json"
    return filename, json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")


def build_ads_csv_export(snapshot: dict[str, Any], clean_mode: bool = True) -> tuple[str, bytes]:
    ts_str = datetime.now(TZ).strftime("%Y%m%d_%H%M%S")
    filename = f"telegram_ads_overview_{ts_str}.csv"
    fields, rows = build_ads_csv_rows(snapshot.get("ads") or [])
    return filename, _write_csv_bytes(rows, fields, drop_empty_cols=clean_mode)
