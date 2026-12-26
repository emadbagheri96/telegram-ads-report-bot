"""Localized Telegram HTML message formatters for Telegram Ads reports."""

from __future__ import annotations

import html
from typing import Any

from collector import unix_to_local_dt
from i18n import (
    fmt_int as i18n_fmt_int,
    fmt_num as i18n_fmt_num,
    fmt_signed_num,
    localize_digits,
    normalize_lang,
    t,
    translate_action_type,
    translate_api_error,
    translate_peer_type,
    translate_placement,
    translate_schedule,
    translate_status,
)

STATUS_EMOJI = {
    "active": "🟢",
    "stopped": "⏸️",
    "on_hold": "🟡",
    "on_review": "🔍",
    "ready_for_review": "📝",
    "declined": "🔴",
}


def esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def fmt_num(val: Any, decimals: int = 2, suffix: str = "", lang: str = "en") -> str:
    if val is None or val == "":
        return "—"
    res = i18n_fmt_num(val, decimals=decimals, suffix=suffix, lang=lang)
    return esc(res)


def fmt_int(val: Any, lang: str = "en") -> str:
    return esc(i18n_fmt_int(val, lang=lang))


def chunk_html(text: str, limit: int = 3900) -> list[str]:
    """Split long HTML text safely on line boundaries."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    cur_len = 0
    for line in text.splitlines(keepends=True):
        if cur_len + len(line) > limit and current:
            chunks.append("".join(current).rstrip())
            current = [line]
            cur_len = len(line)
        else:
            current.append(line)
            cur_len += len(line)
    if current:
        chunks.append("".join(current).rstrip())
    return chunks


def format_welcome(lang: str = "en") -> str:
    lg = normalize_lang(lang)
    return "\n\n".join(
        [
            t(lg, "menu.title"),
            t(lg, "menu.body"),
            f"{t(lg, 'menu.clean_note')}\n{t(lg, 'menu.raw_note')}",
        ]
    )


def format_help(lang: str = "en") -> str:
    lg = normalize_lang(lang)
    lines = [
        t(lg, "help.title"),
        "",
        t(lg, "help.section_clean"),
        t(lg, "help.clean_report"),
        t(lg, "help.clean_export"),
        t(lg, "help.clean_export5m"),
        t(lg, "help.clean_json"),
        t(lg, "help.clean_stats"),
        "",
        t(lg, "help.section_raw"),
        t(lg, "help.raw_report"),
        t(lg, "help.raw_export"),
        t(lg, "help.raw_export5m"),
        t(lg, "help.raw_json"),
        t(lg, "help.raw_stats"),
        "",
        t(lg, "help.section_other"),
        t(lg, "help.csv"),
        t(lg, "help.account"),
        t(lg, "help.ads"),
        t(lg, "help.ad"),
        t(lg, "help.monthly"),
        t(lg, "help.transactions"),
        t(lg, "help.guide"),
        t(lg, "help.lang"),
    ]
    return "\n".join(lines)


def format_guide(lang: str = "en") -> str:
    lg = normalize_lang(lang)
    lines = [
        t(lg, "guide.title"),
        "",
        t(lg, "guide.why_title"),
        t(lg, "guide.why_body"),
        t(lg, "guide.why_1"),
        t(lg, "guide.why_2"),
        t(lg, "guide.why_3"),
        t(lg, "guide.why_4"),
        t(lg, "guide.why_5"),
        "",
        t(lg, "guide.clean_title"),
        t(lg, "guide.clean_body"),
        "",
        t(lg, "guide.zip_title"),
        t(lg, "guide.zip_body"),
        "",
        t(lg, "guide.kpi_title"),
        t(lg, "guide.kpi_body"),
        "",
        t(lg, "guide.tip"),
    ]
    return "\n".join(lines)


def format_executive_summary(snapshot: dict[str, Any], lang: str = "en") -> str:
    lg = normalize_lang(lang)
    meta = snapshot.get("meta") or {}
    acct = snapshot.get("account") or {}
    summary = snapshot.get("summary") or {}
    cur = esc(summary.get("currency") or acct.get("currency") or "")

    s7 = summary.get("last_7d") or {}
    s30 = summary.get("last_30d") or {}
    s_life = summary.get("current_ads_lifetime") or {}
    tx_sum = summary.get("transactions_summary") or {}
    status_counts = summary.get("ad_status_counts") or {}

    status_parts = [
        f"{STATUS_EMOJI.get(k, '•')} {esc(translate_status(k, lg))}: <b>{fmt_int(v, lg)}</b>"
        for k, v in sorted(status_counts.items())
    ]
    status_line = " | ".join(status_parts) if status_parts else t(lg, "summary.no_ads")

    lines = [
        t(lg, "summary.title"),
        f"👤 <b>{esc(acct.get('title') or t(lg, 'summary.account_fallback'))}</b>  •  <code>{cur}</code>",
        "",
        t(lg, "summary.balances"),
        t(lg, "summary.total_spent", val=fmt_num(summary.get("account_spent_budget"), 4, lang=lg), cur=cur),
        t(lg, "summary.available_balance", val=fmt_num(summary.get("account_remaining_budget"), 4, lang=lg), cur=cur),
        t(lg, "summary.allocated_in_ads", val=fmt_num(summary.get("account_ads_budget"), 4, lang=lg), cur=cur),
        "",
        t(lg, "summary.ads_header", count=fmt_int(summary.get("total_ads", 0), lg)),
        status_line,
        "",
        t(lg, "summary.last_7d"),
        t(lg, "summary.window_line1", spend=fmt_num(s7.get("spent_budget"), 4, lang=lg), cur=cur, views=fmt_int(s7.get("views"), lg)),
        t(
            lg,
            "summary.window_line2",
            clicks=fmt_int(s7.get("clicks"), lg),
            ctr=fmt_num(s7.get("ctr_pct"), 2, "%", lang=lg),
            actions=fmt_int(s7.get("actions"), lg),
            cvr=fmt_num(s7.get("cvr_click_to_action_pct"), 2, "%", lang=lg),
        ),
        t(
            lg,
            "summary.window_line3",
            ecpm=fmt_num(s7.get("effective_cpm"), 4, lang=lg),
            cpc=fmt_num(s7.get("cpc"), 5, lang=lg),
            cpa=fmt_num(s7.get("cpa"), 4, lang=lg),
        ),
        "",
        t(lg, "summary.last_30d"),
        t(lg, "summary.window_line1", spend=fmt_num(s30.get("spent_budget"), 4, lang=lg), cur=cur, views=fmt_int(s30.get("views"), lg)),
        t(
            lg,
            "summary.window_line2",
            clicks=fmt_int(s30.get("clicks"), lg),
            ctr=fmt_num(s30.get("ctr_pct"), 2, "%", lang=lg),
            actions=fmt_int(s30.get("actions"), lg),
            cvr=fmt_num(s30.get("cvr_click_to_action_pct"), 2, "%", lang=lg),
        ),
        t(
            lg,
            "summary.window_line3",
            ecpm=fmt_num(s30.get("effective_cpm"), 4, lang=lg),
            cpc=fmt_num(s30.get("cpc"), 5, lang=lg),
            cpa=fmt_num(s30.get("cpa"), 4, lang=lg),
        ),
        "",
        t(lg, "summary.lifetime"),
        t(
            lg,
            "summary.lifetime_line1",
            spend=fmt_num(s_life.get("spent_budget"), 4, lang=lg),
            cur=cur,
            views=fmt_int(s_life.get("views"), lg),
            clicks=fmt_int(s_life.get("clicks"), lg),
            actions=fmt_int(s_life.get("actions"), lg),
        ),
        t(
            lg,
            "summary.lifetime_line2",
            ctr=fmt_num(s_life.get("ctr_pct"), 2, "%", lang=lg),
            cvr=fmt_num(s_life.get("cvr_click_to_action_pct"), 2, "%", lang=lg),
            cpa=fmt_num(s_life.get("cpa"), 4, lang=lg),
            cur=cur,
        ),
        "",
        t(
            lg,
            "summary.ledger_line",
            acct_txs=fmt_int(tx_sum.get("total_count", 0), lg),
            ad_txs=fmt_int(len(snapshot.get("ad_transactions") or []), lg),
            monthly_rows=fmt_int(len(snapshot.get("monthly_reports") or []), lg),
        ),
        t(
            lg,
            "summary.footer",
            sec=fmt_num(meta.get("fetch_duration_sec", 0), 2, lang=lg),
            tz=esc(meta.get("timezone", "UTC")),
        ),
    ]
    return "\n".join(lines)


def format_account_details(snapshot: dict[str, Any], lang: str = "en") -> str:
    lg = normalize_lang(lang)
    acct = snapshot.get("account") or {}
    info = snapshot.get("account_info") or {}
    meta = snapshot.get("meta") or {}
    cur = esc(acct.get("currency") or "")

    lines = [
        t(lg, "account.title"),
        "",
        t(lg, "account.field_title", val=esc(acct.get("title") or info.get("title") or "—")),
        t(lg, "account.field_id", val=esc(acct.get("account_id"))),
        t(lg, "account.field_number", val=esc(info.get("account_number") or "—")),
        t(lg, "account.field_currency", val=cur),
        t(lg, "account.field_name", val=esc(info.get("full_name") or "—")),
        t(
            lg,
            "account.field_location",
            country=esc(info.get("country") or "—"),
            city=esc(info.get("city") or "—"),
        ),
        "",
        t(lg, "account.budget_header"),
        t(lg, "account.spent", val=fmt_num(acct.get("spent_budget"), 4, lang=lg), cur=cur),
        t(lg, "account.remaining", val=fmt_num(acct.get("remaining_budget"), 4, lang=lg), cur=cur),
        t(lg, "account.allocated", val=fmt_num(acct.get("ads_budget"), 4, lang=lg), cur=cur),
        "",
        t(lg, "account.coverage_header"),
    ]

    for ep, status in (meta.get("api_coverage") or {}).items():
        if status.get("ok"):
            extra = ""
            if "rows" in status:
                extra = t(lg, "account.rows_suffix", n=fmt_int(status["rows"], lg))
            elif "count" in status:
                extra = t(lg, "account.count_suffix", n=fmt_int(status["count"], lg))
            lines.append(f"• ✅ <code>{esc(ep)}</code>{extra}")
        else:
            err_label = translate_api_error(status.get("error"), lg)
            lines.append(f"• ⚠️ <code>{esc(ep)}</code>: {esc(err_label)}")

    return "\n".join(lines)


def format_ads_list(ads: list[dict[str, Any]], currency: str = "", lang: str = "en") -> str:
    lg = normalize_lang(lang)
    if not ads:
        return t(lg, "empty.no_ads")

    lines = [t(lg, "ads.title", count=fmt_int(len(ads), lg)) + "\n"]
    for a in ads:
        st = str(a.get("status") or "unknown")
        em = STATUS_EMOJI.get(st, "•")
        k = a.get("kpis") or {}
        cur = esc(a.get("currency") or currency)
        lines.append(
            t(
                lg,
                "ads.item_header",
                em=em,
                ad_id=a.get("ad_id"),
                title=esc(a.get("title")),
                status=esc(translate_status(st, lg)),
            )
            + "\n"
            + t(
                lg,
                "ads.item_budget",
                spend=fmt_num(a.get("spent_budget"), 4, lang=lg),
                cur=cur,
                rem=fmt_num(a.get("remaining_budget"), 4, lang=lg),
                cpm=fmt_num(a.get("cpm"), 3, lang=lg),
            )
            + "\n"
            + t(
                lg,
                "ads.item_perf",
                views=fmt_int(a.get("views"), lg),
                clicks=fmt_int(a.get("clicks"), lg),
                ctr=fmt_num(k.get("ctr_pct"), 2, "%", lang=lg),
                actions=fmt_int(a.get("actions"), lg),
                cpa=fmt_num(k.get("cpa"), 4, lang=lg),
            )
            + "\n"
            + t(lg, "ads.item_inspect", ad_id=a.get("ad_id"))
        )
    return "\n".join(lines)


def format_ad_detail(
    ad: dict[str, Any],
    daily_stats: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    lang: str = "en",
) -> str:
    lg = normalize_lang(lang)
    k = ad.get("kpis") or {}
    ts = ad.get("target_summary") or {}
    cur = esc(ad.get("currency") or "")
    st = str(ad.get("status") or "unknown")
    em = STATUS_EMOJI.get(st, "•")

    lines = [
        t(lg, "ad_detail.header", em=em, ad_id=ad.get("ad_id"), title=esc(ad.get("title"))),
        t(
            lg,
            "ad_detail.meta",
            status=esc(translate_status(st, lg)),
            placement=esc(translate_placement(ad.get("placement"), lg)),
            action=esc(translate_action_type(ad.get("action_type"), lg)),
        ),
        t(lg, "ad_detail.url", url=esc(ad.get("promote_url") or "—")),
        "",
        t(lg, "ad_detail.copy_header"),
        f"<i>{esc(ad.get('text_clean') or '—')}</i>",
        "",
        t(lg, "ad_detail.budget_header"),
        t(
            lg,
            "ad_detail.cpm_line",
            cpm=fmt_num(ad.get("cpm"), 4, lang=lg),
            ecpm=fmt_num(k.get("effective_cpm"), 4, lang=lg),
            cur=cur,
        ),
        t(
            lg,
            "ad_detail.spend_line",
            spend=fmt_num(ad.get("spent_budget"), 4, lang=lg),
            rem=fmt_num(ad.get("remaining_budget"), 4, lang=lg),
            cur=cur,
        ),
        t(
            lg,
            "ad_detail.daily_line",
            daily_spent=fmt_num(ad.get("daily_spent_budget"), 4, lang=lg),
            daily_limit=fmt_num(ad.get("daily_budget_limit"), 4, lang=lg),
            cur=cur,
        ),
        t(
            lg,
            "ad_detail.freq_line",
            freq=esc(localize_digits(ad.get("impression_frequency") or "—", lg)),
            period=esc(ad.get("impression_frequency_period") or "—"),
        ),
        "",
        t(lg, "ad_detail.perf_header"),
        t(
            lg,
            "ad_detail.perf_line1",
            views=fmt_int(ad.get("views"), lg),
            opens=fmt_int(ad.get("opens"), lg),
            clicks=fmt_int(ad.get("clicks"), lg),
        ),
        t(
            lg,
            "ad_detail.perf_line2",
            joins=fmt_int(ad.get("joins"), lg),
            actions=fmt_int(ad.get("actions"), lg),
        ),
        t(
            lg,
            "ad_detail.perf_line3",
            ctr=fmt_num(k.get("ctr_pct"), 2, "%", lang=lg),
            cvr=fmt_num(k.get("cvr_click_to_action_pct"), 2, "%", lang=lg),
        ),
        t(
            lg,
            "ad_detail.perf_line4",
            cpc=fmt_num(k.get("cpc"), 5, lang=lg),
            cpa=fmt_num(k.get("cpa"), 4, lang=lg),
            cpj=fmt_num(k.get("cpj"), 4, lang=lg),
            cur=cur,
        ),
        "",
        t(lg, "ad_detail.target_header"),
    ]

    for key in (
        "target_type",
        "target_languages",
        "target_topics",
        "target_exclude_topics",
        "target_channels",
        "target_exclude_channels",
        "target_bots",
        "target_countries",
        "target_locations",
        "target_audiences",
        "target_search_queries",
    ):
        val = ts.get(key)
        if val:
            label = t(lg, f"ad_detail.target_labels.{key}")
            lines.append(f"• {esc(label)}: {esc(val)}")

    if ad.get("schedule_readable"):
        sched = translate_schedule(str(ad["schedule_readable"]), lg)
        lines.append(t(lg, "ad_detail.schedule", val=esc(sched)))
    if ad.get("decline_reason_text"):
        lines.append("\n" + t(lg, "ad_detail.decline_reason", val=esc(ad["decline_reason_text"])))

    active_days = [r for r in daily_stats if (r.get("views") or 0) > 0 or (r.get("spent_budget") or 0) > 0]
    if active_days:
        lines.append("\n" + t(lg, "ad_detail.recent_days_header"))
        lines.append("<pre>")
        lines.append(t(lg, "ad_detail.table_header"))
        for r in active_days[-10:]:
            lines.append(
                f"{str(r.get('date_utc', ''))[:10]:10s} "
                f"{int(r.get('views') or 0):7d} "
                f"{int(r.get('clicks') or 0):5d} "
                f"{int(r.get('actions') or 0):4d} "
                f"{float(r.get('spent_budget') or 0.0):8.4f}"
            )
        lines.append("</pre>")

    if transactions:
        lines.append("\n" + t(lg, "ad_detail.tx_header", count=fmt_int(len(transactions), lg)))
        for tx in transactions[:5]:
            peer_raw = tx.get("peer_type") or (tx.get("peer") or {}).get("type", "")
            peer_label = translate_peer_type(peer_raw, lg)
            views_note = (
                t(lg, "ad_detail.tx_views_note", views=fmt_int(tx["peer_views"], lg))
                if tx.get("peer_views")
                else ""
            )
            dt_str = esc(localize_digits(unix_to_local_dt(tx.get("date")), lg))
            amt_str = esc(fmt_signed_num(tx.get("amount"), 4, lang=lg))
            lines.append(f"• {dt_str} | <b>{amt_str} {cur}</b> | {esc(peer_label)}{views_note}")

    return "\n".join(lines)


def format_daily_stats(
    rows: list[dict[str, Any]],
    currency: str = "",
    days_label: int = 14,
    remove_zeros: bool = True,
    lang: str = "en",
) -> str:
    lg = normalize_lang(lang)
    if not rows:
        return t(lg, "empty.no_daily_stats")

    recent = rows[-days_label:]
    display_rows = recent
    skipped = 0
    if remove_zeros:
        display_rows = [
            r
            for r in recent
            if (int(r.get("views") or 0) > 0 or int(r.get("clicks") or 0) > 0 or float(r.get("spent_budget") or 0.0) > 0)
        ]
        skipped = len(recent) - len(display_rows)

    total_views = sum(int(r.get("views") or 0) for r in recent)
    total_clicks = sum(int(r.get("clicks") or 0) for r in recent)
    total_actions = sum(int(r.get("actions") or 0) for r in recent)
    total_spent = sum(float(r.get("spent_budget") or 0.0) for r in recent)
    ctr = (total_clicks / total_views * 100.0) if total_views > 0 else None
    cpa = (total_spent / total_actions) if total_actions > 0 else None

    header = t(lg, "daily.header", days=fmt_int(len(recent), lg))
    if remove_zeros and skipped > 0:
        header += t(
            lg,
            "daily.hidden_note",
            active=fmt_int(len(display_rows), lg),
            skipped=fmt_int(skipped, lg),
        )

    lines = [
        header,
        t(
            lg,
            "daily.totals",
            spend=fmt_num(total_spent, 4, lang=lg),
            cur=esc(currency),
            views=fmt_int(total_views, lg),
            clicks=fmt_int(total_clicks, lg),
            ctr=fmt_num(ctr, 2, "%", lang=lg),
            actions=fmt_int(total_actions, lg),
            cpa=fmt_num(cpa, 4, lang=lg),
        ),
    ]
    if not display_rows:
        lines.append("\n<i>" + t(lg, "empty.no_active_days") + "</i>")
        return "\n".join(lines)

    lines.append("<pre>")
    lines.append(t(lg, "daily.table_header"))
    for r in reversed(display_rows):
        lines.append(
            f"{str(r.get('date_utc', ''))[:10]:10s} "
            f"{int(r.get('views') or 0):7d} "
            f"{int(r.get('clicks') or 0):5d} "
            f"{int(r.get('actions') or 0):4d} "
            f"{float(r.get('spent_budget') or 0.0):8.4f}"
        )
    lines.append("</pre>")
    if remove_zeros and skipped > 0:
        lines.append(t(lg, "daily.tip_raw"))
    return "\n".join(lines)


def format_monthly_reports(rows: list[dict[str, Any]], currency: str = "", lang: str = "en") -> str:
    lg = normalize_lang(lang)
    if not rows:
        return t(lg, "empty.no_monthly")

    by_month: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_month.setdefault(str(r.get("month") or ""), []).append(r)

    lines = [t(lg, "monthly.title") + "\n"]
    for month in sorted(by_month.keys(), reverse=True):
        m_rows = by_month[month]
        v = sum(int(r.get("views") or 0) for r in m_rows)
        c = sum(int(r.get("clicks") or 0) for r in m_rows)
        a = sum(int(r.get("actions") or 0) for r in m_rows)
        s = sum(float(r.get("spent_budget") or 0.0) for r in m_rows)
        ctr = (c / v * 100.0) if v > 0 else None
        cpa = (s / a) if a > 0 else None
        deleted_cnt = sum(1 for r in m_rows if r.get("ad_is_deleted"))
        del_note = t(lg, "monthly.deleted_note", count=fmt_int(deleted_cnt, lg)) if deleted_cnt else ""
        lines.append(
            t(
                lg,
                "monthly.month_header",
                month=esc(localize_digits(month, lg)),
                count=fmt_int(len(m_rows), lg),
                deleted_note=del_note,
            )
            + "\n"
            + t(
                lg,
                "monthly.month_metrics",
                spend=fmt_num(s, 4, lang=lg),
                cur=esc(currency),
                views=fmt_int(v, lg),
                clicks=fmt_int(c, lg),
                ctr=fmt_num(ctr, 2, "%", lang=lg),
                actions=fmt_int(a, lg),
                cpa=fmt_num(cpa, 4, lang=lg),
            )
        )
    return "\n".join(lines)


def format_transactions_summary(txs: list[dict[str, Any]], currency: str = "", lang: str = "en") -> str:
    lg = normalize_lang(lang)
    if not txs:
        return t(lg, "empty.no_transactions")

    inflows = sum(float(t_row.get("amount") or 0.0) for t_row in txs if float(t_row.get("amount") or 0.0) > 0)
    outflows = sum(float(t_row.get("amount") or 0.0) for t_row in txs if float(t_row.get("amount") or 0.0) < 0)
    by_type: dict[str, float] = {}
    for t_row in txs:
        pt = str(t_row.get("peer_type") or (t_row.get("peer") or {}).get("type") or "other")
        by_type[pt] = by_type.get(pt, 0.0) + float(t_row.get("amount") or 0.0)

    cur = esc(currency)
    lines = [
        t(lg, "transactions.title", count=fmt_int(len(txs), lg)),
        t(lg, "transactions.inflows", val=fmt_num(inflows, 4, lang=lg), cur=cur),
        t(lg, "transactions.outflows", val=esc(fmt_signed_num(outflows, 4, lang=lg)), cur=cur),
        t(lg, "transactions.net", val=esc(fmt_signed_num(inflows + outflows, 4, lang=lg)), cur=cur),
        "",
        t(lg, "transactions.by_type"),
    ]
    for pt, amt in sorted(by_type.items(), key=lambda x: abs(x[1]), reverse=True):
        label = translate_peer_type(pt, lg)
        lines.append(f"• {esc(label)}: <b>{esc(fmt_signed_num(amt, 4, lang=lg))} {cur}</b>")

    lines.append("\n" + t(lg, "transactions.latest"))
    for t_row in txs[:15]:
        pt = t_row.get("peer_type") or (t_row.get("peer") or {}).get("type", "")
        pt_label = translate_peer_type(pt, lg)
        title = t_row.get("peer_ad_title") or ""
        label = f"{pt_label}: {title}" if title else pt_label
        dt_str = esc(localize_digits(unix_to_local_dt(t_row.get("date")), lg))
        amt_str = esc(fmt_signed_num(t_row.get("amount"), 4, lang=lg))
        lines.append(f"• {dt_str} | <b>{amt_str} {cur}</b> | {esc(label)}")
    return "\n".join(lines)
