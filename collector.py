"""Comprehensive data collector & KPI calculator for Telegram Ads API."""

from __future__ import annotations

import asyncio
import html
import logging
import time
from datetime import datetime, timezone
from typing import Any

from ads_client import TelegramAdsAPIError, TelegramAdsClient
from config import TZ

logger = logging.getLogger(__name__)

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def unix_to_iso(ts: int | float | None) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(TZ).isoformat()


def unix_to_date(ts: int | float | None) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d")


def unix_to_local_dt(ts: int | float | None) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(TZ).strftime("%Y-%m-%d %H:%M")


def clean_ad_text(text: str | None) -> str:
    if not text:
        return ""
    return html.unescape(text).replace("\xa0", " ").strip()


def decode_schedule(schedule: dict[str, Any] | None) -> str:
    """Decode Telegram Ads week_hours_mask (7 ints of 24 bits) into readable hours."""
    if not schedule or not isinstance(schedule, dict):
        return ""
    masks = schedule.get("week_hours_mask")
    if not isinstance(masks, list) or len(masks) != 7:
        return ""

    tz_offset = schedule.get("timezone")
    tz_str = ""
    if isinstance(tz_offset, (int, float)):
        sign = "+" if tz_offset >= 0 else "-"
        abs_min = abs(int(tz_offset)) // 60
        tz_str = f" (UTC{sign}{abs_min // 60:02d}:{abs_min % 60:02d})"
    elif schedule.get("use_viewer_timezone"):
        tz_str = " (viewer TZ)"

    parts: list[str] = []
    for day_idx, mask in enumerate(masks):
        if not isinstance(mask, int) or mask == 0:
            continue
        hours = [h for h in range(24) if (mask >> h) & 1]
        if not hours:
            continue
        # Compress consecutive hours into ranges
        ranges: list[str] = []
        start = prev = hours[0]
        for h in hours[1:]:
            if h == prev + 1:
                prev = h
            else:
                ranges.append(f"{start:02d}-{prev + 1:02d}")
                start = prev = h
        ranges.append(f"{start:02d}-{prev + 1:02d}")
        parts.append(f"{WEEKDAYS[day_idx]}: {','.join(ranges)}")

    return ("; ".join(parts) + tz_str) if parts else f"None{tz_str}"


def summarize_target(target: dict[str, Any] | None) -> dict[str, str]:
    """Flatten targeting dict into human-readable strings for CSV & display."""
    if not target or not isinstance(target, dict):
        return {
            "target_type": "",
            "target_languages": "",
            "target_topics": "",
            "target_exclude_topics": "",
            "target_channels": "",
            "target_exclude_channels": "",
            "target_bots": "",
            "target_exclude_bots": "",
            "target_countries": "",
            "target_locations": "",
            "target_audiences": "",
            "target_search_queries": "",
        }

    def fmt_list(items: Any, name_keys: tuple[str, ...]) -> str:
        if not isinstance(items, list):
            return ""
        out: list[str] = []
        for item in items:
            if isinstance(item, dict):
                val = None
                for k in name_keys:
                    if item.get(k):
                        val = str(item[k])
                        break
                if val is None:
                    val = str(item)
                out.append(val)
            else:
                out.append(str(item))
        return ", ".join(out)

    return {
        "target_type": str(target.get("type") or ""),
        "target_languages": fmt_list(target.get("languages"), ("name", "language_code")),
        "target_topics": fmt_list(target.get("topics"), ("name", "topic_id")),
        "target_exclude_topics": fmt_list(target.get("exclude_topics"), ("name", "topic_id")),
        "target_channels": fmt_list(target.get("channels"), ("username", "title", "channel_id")),
        "target_exclude_channels": fmt_list(target.get("exclude_channels"), ("username", "title", "channel_id")),
        "target_bots": fmt_list(target.get("bots"), ("username", "title", "bot_id")),
        "target_exclude_bots": fmt_list(target.get("exclude_bots"), ("username", "title", "bot_id")),
        "target_countries": fmt_list(target.get("countries"), ("name", "country_code")),
        "target_locations": fmt_list(target.get("locations"), ("name", "location_id")),
        "target_audiences": fmt_list(target.get("audiences"), ("title", "audience_id")),
        "target_search_queries": fmt_list(target.get("queries") or target.get("search_queries"), ("query",)),
    }


def compute_kpis(
    views: int | float = 0,
    opens: int | float = 0,
    clicks: int | float = 0,
    joins: int | float = 0,
    actions: int | float = 0,
    spent: float = 0.0,
) -> dict[str, float | None]:
    views = float(views or 0)
    opens = float(opens or 0)
    clicks = float(clicks or 0)
    joins = float(joins or 0)
    actions = float(actions or 0)
    spent = float(spent or 0.0)

    return {
        "ctr_pct": round((clicks / views) * 100.0, 4) if views > 0 else None,
        "open_rate_pct": round((opens / views) * 100.0, 4) if views > 0 else None,
        "cvr_click_to_action_pct": round((actions / clicks) * 100.0, 4) if clicks > 0 else None,
        "cvr_click_to_join_pct": round((joins / clicks) * 100.0, 4) if clicks > 0 else None,
        "action_rate_pct": round((actions / views) * 100.0, 4) if views > 0 else None,
        "effective_cpm": round((spent / views) * 1000.0, 6) if views > 0 else None,
        "cpc": round(spent / clicks, 6) if clicks > 0 else None,
        "cpa": round(spent / actions, 6) if actions > 0 else None,
        "cpj": round(spent / joins, 6) if joins > 0 else None,
    }


def enrich_ad(ad: dict[str, Any]) -> dict[str, Any]:
    """Return an enriched ad record with clean text, decoded schedule/targeting, and KPIs."""
    spent = float(ad.get("spent_budget") or 0.0)
    remaining = float(ad.get("remaining_budget") or 0.0)
    total_allocated = spent + remaining
    views = int(ad.get("views") or 0)
    opens = int(ad.get("opens") or 0)
    clicks = int(ad.get("clicks") or 0)
    joins = int(ad.get("joins") or 0)
    actions = int(ad.get("actions") or 0)

    kpis = compute_kpis(views=views, opens=opens, clicks=clicks, joins=joins, actions=actions, spent=spent)
    target_flat = summarize_target(ad.get("target"))
    decline_reason = ad.get("decline_reason")
    decline_text = ""
    if isinstance(decline_reason, dict):
        decline_text = str(decline_reason.get("text") or decline_reason.get("description_html") or "")

    return {
        **ad,
        "text_clean": clean_ad_text(ad.get("text")),
        "created_date_iso": unix_to_iso(ad.get("created_date")),
        "activate_date_iso": unix_to_iso(ad.get("activate_date")),
        "deactivate_date_iso": unix_to_iso(ad.get("deactivate_date")),
        "schedule_readable": decode_schedule(ad.get("schedule")),
        "decline_reason_text": decline_text,
        "total_allocated_budget": round(total_allocated, 6),
        "budget_utilization_pct": round((spent / total_allocated) * 100.0, 2) if total_allocated > 0 else None,
        "kpis": kpis,
        "target_summary": target_flat,
    }


def enrich_stat_row(row: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    views = int(row.get("views") or 0)
    opens = int(row.get("opens") or 0)
    clicks = int(row.get("clicks") or 0)
    joins = int(row.get("joins") or 0)
    actions = int(row.get("actions") or 0)
    spent = float(row.get("spent_budget") or 0.0)
    kpis = compute_kpis(views=views, opens=opens, clicks=clicks, joins=joins, actions=actions, spent=spent)
    out = {
        **(extra or {}),
        **row,
        "date_utc": unix_to_date(row.get("from_time")),
        "from_time_iso": unix_to_iso(row.get("from_time")),
        "to_time_iso": unix_to_iso(row.get("to_time")),
        **kpis,
    }
    return out


def _month_range_from_timestamps(timestamps: list[int], now_dt: datetime) -> list[tuple[int, int]]:
    """Generate all (year, month) pairs from earliest timestamp up to current month (capped at 24 months)."""
    if timestamps:
        earliest_ts = min(t for t in timestamps if t and t > 0)
        start_dt = datetime.fromtimestamp(earliest_ts, tz=timezone.utc)
    else:
        start_dt = now_dt

    y, m = start_dt.year, start_dt.month
    end_y, end_m = now_dt.year, now_dt.month
    months: list[tuple[int, int]] = []
    while (y, m) <= (end_y, end_m):
        months.append((y, m))
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1

    # Cap to most recent 24 months to avoid excessive API calls on very old accounts
    return months[-24:]


async def _safe_call(coro: Any, coverage: dict[str, Any], name: str, default: Any = None) -> Any:
    try:
        res = await coro
        count = len(res) if isinstance(res, list) else (1 if res is not None else 0)
        coverage[name] = {"ok": True, "count": count}
        return res
    except TelegramAdsAPIError as exc:
        coverage[name] = {"ok": False, "error": exc.code, "description": exc.description}
        logger.info("Optional endpoint %s unavailable: %s", name, exc)
        return default
    except Exception as exc:
        coverage[name] = {"ok": False, "error": type(exc).__name__, "description": str(exc)}
        logger.warning("Endpoint %s error: %s", name, exc)
        return default


def is_zero_stat_row(row: dict[str, Any]) -> bool:
    """Return True when a time-series stat row has zero activity and zero spend."""
    return (
        int(row.get("views") or 0) == 0
        and int(row.get("opens") or 0) == 0
        and int(row.get("clicks") or 0) == 0
        and int(row.get("joins") or 0) == 0
        and int(row.get("actions") or 0) == 0
        and float(row.get("spent_budget") or 0.0) == 0.0
    )


def _filter_stat_rows(rows: list[dict[str, Any]], remove_zeros: bool) -> tuple[list[dict[str, Any]], int]:
    if not remove_zeros:
        return rows, 0
    filtered = [r for r in rows if not is_zero_stat_row(r)]
    return filtered, len(rows) - len(filtered)


async def collect_full_snapshot(
    client: TelegramAdsClient,
    days: int = 90,
    include_5min: bool = False,
    include_reference_lists: bool = True,
    remove_zeros: bool = True,
    account_id: str | None = None,
) -> dict[str, Any]:
    """Pull every available data point from the Telegram Ads API for analysis."""
    started = time.time()
    now_ts = int(started)
    now_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
    days = max(1, min(days, 990))
    from_daily = now_ts - days * 86400
    from_5min = now_ts - 3 * 86400  # ~864 intervals (< 1000 limit)

    coverage: dict[str, Any] = {}

    # 1. Core account metadata, ads, transactions, optional resources in parallel
    (
        account,
        account_info,
        related_accounts_raw,
        account_transactions,
        ads_raw,
        account_daily_raw,
        audiences_raw,
        pixel_raw,
        pixel_events_raw,
    ) = await asyncio.gather(
        _safe_call(
            client.get_accounts_by_id([account_id]) if account_id else client.get_current_account(),
            coverage,
            "getCurrentAccount",
            default={},
        ),
        _safe_call(client.get_account_info(account_id), coverage, "getAccountInfo", default={}),
        _safe_call(client.get_related_accounts_list(), coverage, "getRelatedAccountsList", default=None),
        _safe_call(client.get_all_account_transactions(account_id), coverage, "getAccountTransactionsList", default=[]),
        _safe_call(client.get_all_ads(account_id, return_target=True, enrich_by_id=True), coverage, "getAdsList+getAdsById", default=[]),
        _safe_call(
            client.get_account_stats(from_daily, now_ts, interval=86400, account_id=account_id),
            coverage,
            "getAccountStats(daily)",
            default=[],
        ),
        _safe_call(client.get_audiences_list(account_id), coverage, "getAudiencesList", default=None),
        _safe_call(client.get_pixel(account_id), coverage, "getPixel", default=None),
        _safe_call(client.get_pixel_events_list(account_id), coverage, "getPixelEventsList", default=None),
    )

    if isinstance(account, list):
        account = account[0] if account else {}

    ads = [enrich_ad(a) for a in (ads_raw or [])]
    ads.sort(key=lambda a: (float(a.get("spent_budget") or 0.0), int(a.get("ad_id") or 0)), reverse=True)

    # 2. Optional 5-min account stats + per-ad daily stats + per-ad transactions + monthly reports
    account_5min_raw: list[dict[str, Any]] = []
    if include_5min:
        account_5min_raw = await _safe_call(
            client.get_account_stats(from_5min, now_ts, interval=300, account_id=account_id),
            coverage,
            "getAccountStats(5min)",
            default=[],
        ) or []

    # Determine active months from transactions and ad creation dates
    ts_pool: list[int] = []
    for tx in account_transactions or []:
        if tx.get("date"):
            ts_pool.append(int(tx["date"]))
    for ad in ads:
        if ad.get("created_date"):
            ts_pool.append(int(ad["created_date"]))
    months = _month_range_from_timestamps(ts_pool, now_dt)

    async def _fetch_month(y: int, m: int) -> tuple[str, list[dict[str, Any]]]:
        label = f"{y:04d}-{m:02d}"
        try:
            rows = await client.get_account_report(y, m, account_id=account_id)
            return label, rows if isinstance(rows, list) else []
        except TelegramAdsAPIError as exc:
            logger.info("getAccountReport(%s) failed: %s", label, exc)
            return label, []

    async def _fetch_ad_bundle(ad: dict[str, Any]) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        ad_id = int(ad["ad_id"])
        ad_title = str(ad.get("title") or "")
        ad_status = str(ad.get("status") or "")
        daily = await client.get_ad_stats(ad_id, from_daily, now_ts, interval=86400, account_id=account_id)
        txs = await client.get_all_ad_transactions(ad_id, account_id=account_id)
        stats_5m: list[dict[str, Any]] = []
        if include_5min:
            stats_5m = await client.get_ad_stats(ad_id, from_5min, now_ts, interval=300, account_id=account_id)

        daily_enriched = [
            enrich_stat_row(r, {"ad_id": ad_id, "ad_title": ad_title, "ad_status": ad_status})
            for r in (daily or [])
        ]
        stats_5m_enriched = [
            enrich_stat_row(r, {"ad_id": ad_id, "ad_title": ad_title, "ad_status": ad_status})
            for r in (stats_5m or [])
        ]
        txs_enriched = [
            {
                "ad_id": ad_id,
                "ad_title": ad_title,
                **t,
                "date_iso": unix_to_iso(t.get("date")),
                "peer_type": (t.get("peer") or {}).get("type", ""),
                "peer_views": (t.get("peer") or {}).get("views", ""),
            }
            for t in (txs or [])
        ]
        return ad_id, daily_enriched, txs_enriched, stats_5m_enriched

    month_tasks = [_fetch_month(y, m) for y, m in months]
    ad_tasks = [_fetch_ad_bundle(ad) for ad in ads]

    month_results, ad_results = await asyncio.gather(
        asyncio.gather(*month_tasks),
        asyncio.gather(*ad_tasks, return_exceptions=True),
    )

    monthly_reports: list[dict[str, Any]] = []
    for ym, rows in month_results:
        for r in rows:
            kpis = compute_kpis(
                views=r.get("views", 0),
                opens=r.get("opens", 0),
                clicks=r.get("clicks", 0),
                joins=r.get("joins", 0),
                actions=r.get("actions", 0),
                spent=r.get("spent_budget", 0.0),
            )
            monthly_reports.append({"month": ym, **r, **kpis})
    coverage["getAccountReport"] = {
        "ok": True,
        "months_queried": len(months),
        "rows": len(monthly_reports),
    }

    ad_daily_stats: list[dict[str, Any]] = []
    ad_5min_stats: list[dict[str, Any]] = []
    ad_transactions: list[dict[str, Any]] = []
    ad_ok = 0
    for res in ad_results:
        if isinstance(res, Exception):
            logger.warning("Ad bundle fetch error: %s", res)
            continue
        ad_ok += 1
        _, d_rows, t_rows, m5_rows = res
        ad_daily_stats.extend(d_rows)
        ad_transactions.extend(t_rows)
        ad_5min_stats.extend(m5_rows)

    coverage["getAdStats(daily)"] = {"ok": True, "ads_fetched": ad_ok, "rows": len(ad_daily_stats)}
    coverage["getAdTransactionsList"] = {"ok": True, "ads_fetched": ad_ok, "rows": len(ad_transactions)}
    if include_5min:
        coverage["getAdStats(5min)"] = {"ok": True, "ads_fetched": ad_ok, "rows": len(ad_5min_stats)}

    # 3. Reference targeting lists (optional)
    reference_lists: dict[str, Any] = {}
    if include_reference_lists:
        langs, topics, countries = await asyncio.gather(
            _safe_call(client.get_target_languages_list(), coverage, "getTargetLanguagesList", default=[]),
            _safe_call(client.get_target_topics_list(), coverage, "getTargetTopicsList", default=[]),
            _safe_call(client.get_target_countries_list(), coverage, "getTargetCountriesList", default=[]),
        )
        reference_lists = {
            "languages": langs or [],
            "topics": topics or [],
            "countries": countries or [],
        }

    # 4. Enrich account daily stats, 5-min stats, and account transactions
    account_daily_stats = [enrich_stat_row(r) for r in (account_daily_raw or [])]
    account_5min_stats = [enrich_stat_row(r) for r in (account_5min_raw or [])]

    enriched_account_txs: list[dict[str, Any]] = []
    for tx in account_transactions or []:
        peer = tx.get("peer") or {}
        enriched_account_txs.append(
            {
                **tx,
                "date_iso": unix_to_iso(tx.get("date")),
                "peer_type": peer.get("type", ""),
                "peer_ad_id": peer.get("ad_id", ""),
                "peer_ad_title": peer.get("ad_title", ""),
                "peer_account_id": peer.get("account_id", ""),
            }
        )

    # 5. Aggregate summary metrics BEFORE filtering zero rows (keeps exact 7d/30d calendar windows)
    period_totals = _aggregate_stats(account_daily_stats)
    last_7d_totals = _aggregate_stats(account_daily_stats[-7:])
    last_30d_totals = _aggregate_stats(account_daily_stats[-30:])

    # 6. Optionally strip all-zero time-series rows to remove inactive/pre-creation noise
    account_daily_stats, removed_acct_daily = _filter_stat_rows(account_daily_stats, remove_zeros)
    ad_daily_stats, removed_ad_daily = _filter_stat_rows(ad_daily_stats, remove_zeros)
    account_5min_stats, removed_acct_5m = _filter_stat_rows(account_5min_stats, remove_zeros)
    ad_5min_stats, removed_ad_5m = _filter_stat_rows(ad_5min_stats, remove_zeros)

    removed_zero_rows = {
        "account_daily_stats": removed_acct_daily,
        "ad_daily_stats": removed_ad_daily,
        "account_5min_stats": removed_acct_5m,
        "ad_5min_stats": removed_ad_5m,
        "total_removed": removed_acct_daily + removed_ad_daily + removed_acct_5m + removed_ad_5m,
    }

    all_ads_views = sum(int(a.get("views") or 0) for a in ads)
    all_ads_opens = sum(int(a.get("opens") or 0) for a in ads)
    all_ads_clicks = sum(int(a.get("clicks") or 0) for a in ads)
    all_ads_joins = sum(int(a.get("joins") or 0) for a in ads)
    all_ads_actions = sum(int(a.get("actions") or 0) for a in ads)
    all_ads_spent = sum(float(a.get("spent_budget") or 0.0) for a in ads)

    status_counts: dict[str, int] = {}
    for a in ads:
        st = str(a.get("status") or "unknown")
        status_counts[st] = status_counts.get(st, 0) + 1

    tx_inflows = sum(float(t.get("amount") or 0.0) for t in enriched_account_txs if float(t.get("amount") or 0.0) > 0)
    tx_outflows = sum(float(t.get("amount") or 0.0) for t in enriched_account_txs if float(t.get("amount") or 0.0) < 0)

    elapsed = round(time.time() - started, 2)

    return {
        "meta": {
            "generated_at_utc": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
            "generated_at_local": unix_to_iso(now_ts),
            "timezone": str(TZ),
            "stats_days": days,
            "include_5min": include_5min,
            "remove_zeros": remove_zeros,
            "removed_zero_rows": removed_zero_rows,
            "fetch_duration_sec": elapsed,
            "api_coverage": coverage,
        },
        "account": account or {},
        "account_info": account_info or {},
        "related_accounts": (related_accounts_raw or {}).get("accounts", []) if isinstance(related_accounts_raw, dict) else [],
        "summary": {
            "currency": (account or {}).get("currency", ""),
            "account_spent_budget": float((account or {}).get("spent_budget") or 0.0),
            "account_remaining_budget": float((account or {}).get("remaining_budget") or 0.0),
            "account_ads_budget": float((account or {}).get("ads_budget") or 0.0),
            "total_ads": len(ads),
            "ad_status_counts": status_counts,
            "current_ads_lifetime": {
                "views": all_ads_views,
                "opens": all_ads_opens,
                "clicks": all_ads_clicks,
                "joins": all_ads_joins,
                "actions": all_ads_actions,
                "spent_budget": round(all_ads_spent, 6),
                **compute_kpis(
                    views=all_ads_views,
                    opens=all_ads_opens,
                    clicks=all_ads_clicks,
                    joins=all_ads_joins,
                    actions=all_ads_actions,
                    spent=all_ads_spent,
                ),
            },
            "last_7d": last_7d_totals,
            "last_30d": last_30d_totals,
            "period_total": period_totals,
            "transactions_summary": {
                "total_count": len(enriched_account_txs),
                "total_inflows": round(tx_inflows, 6),
                "total_outflows": round(tx_outflows, 6),
                "net": round(tx_inflows + tx_outflows, 6),
            },
        },
        "ads": ads,
        "account_daily_stats": account_daily_stats,
        "ad_daily_stats": ad_daily_stats,
        "account_5min_stats": account_5min_stats,
        "ad_5min_stats": ad_5min_stats,
        "monthly_reports": monthly_reports,
        "account_transactions": enriched_account_txs,
        "ad_transactions": ad_transactions,
        "audiences": (audiences_raw or {}).get("audiences", []) if isinstance(audiences_raw, dict) else [],
        "pixel": pixel_raw if isinstance(pixel_raw, dict) else None,
        "pixel_events": (pixel_events_raw or {}).get("events", []) if isinstance(pixel_events_raw, dict) else [],
        "reference_lists": reference_lists,
    }


def _aggregate_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    views = sum(int(r.get("views") or 0) for r in rows)
    opens = sum(int(r.get("opens") or 0) for r in rows)
    clicks = sum(int(r.get("clicks") or 0) for r in rows)
    joins = sum(int(r.get("joins") or 0) for r in rows)
    actions = sum(int(r.get("actions") or 0) for r in rows)
    spent = sum(float(r.get("spent_budget") or 0.0) for r in rows)
    return {
        "days": len(rows),
        "views": views,
        "opens": opens,
        "clicks": clicks,
        "joins": joins,
        "actions": actions,
        "spent_budget": round(spent, 6),
        **compute_kpis(views=views, opens=opens, clicks=clicks, joins=joins, actions=actions, spent=spent),
    }
