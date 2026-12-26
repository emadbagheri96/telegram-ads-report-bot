"""Telegram HTML message formatters for Telegram Ads reports."""

from __future__ import annotations

import html
from typing import Any

from collector import unix_to_local_dt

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


def fmt_num(val: Any, decimals: int = 2, suffix: str = "") -> str:
    if val is None or val == "":
        return "—"
    try:
        return f"{float(val):,.{decimals}f}{suffix}"
    except (TypeError, ValueError):
        return esc(val)


def fmt_int(val: Any) -> str:
    try:
        return f"{int(val or 0):,}"
    except (TypeError, ValueError):
        return "0"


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


def format_executive_summary(snapshot: dict[str, Any]) -> str:
    meta = snapshot.get("meta") or {}
    acct = snapshot.get("account") or {}
    summary = snapshot.get("summary") or {}
    cur = esc(summary.get("currency") or acct.get("currency") or "")

    s7 = summary.get("last_7d") or {}
    s30 = summary.get("last_30d") or {}
    s_life = summary.get("current_ads_lifetime") or {}
    tx_sum = summary.get("transactions_summary") or {}
    status_counts = summary.get("ad_status_counts") or {}

    status_parts = [f"{STATUS_EMOJI.get(k, '•')} {k}: <b>{v}</b>" for k, v in sorted(status_counts.items())]
    status_line = " | ".join(status_parts) if status_parts else "No ads"

    lines = [
        f"📊 <b>Telegram Ads Executive Report</b>",
        f"👤 <b>{esc(acct.get('title') or 'Account')}</b>  •  <code>{cur}</code>",
        "",
        "💰 <b>Balances</b>",
        f"• Total Spent (All-Time): <b>{fmt_num(summary.get('account_spent_budget'), 4)} {cur}</b>",
        f"• Available Balance: <b>{fmt_num(summary.get('account_remaining_budget'), 4)} {cur}</b>",
        f"• Allocated in Ads: <b>{fmt_num(summary.get('account_ads_budget'), 4)} {cur}</b>",
        "",
        f"📣 <b>Ads ({summary.get('total_ads', 0)})</b>",
        f"{status_line}",
        "",
        "📈 <b>Last 7 Days</b>",
        f"• Spend: <b>{fmt_num(s7.get('spent_budget'), 4)} {cur}</b> | Views: <b>{fmt_int(s7.get('views'))}</b>",
        f"• Clicks: <b>{fmt_int(s7.get('clicks'))}</b> (CTR {fmt_num(s7.get('ctr_pct'), 2, '%')}) | Actions: <b>{fmt_int(s7.get('actions'))}</b> (CVR {fmt_num(s7.get('cvr_click_to_action_pct'), 2, '%')})",
        f"• eCPM: <b>{fmt_num(s7.get('effective_cpm'), 4)}</b> | CPC: <b>{fmt_num(s7.get('cpc'), 5)}</b> | CPA: <b>{fmt_num(s7.get('cpa'), 4)}</b>",
        "",
        "📅 <b>Last 30 Days</b>",
        f"• Spend: <b>{fmt_num(s30.get('spent_budget'), 4)} {cur}</b> | Views: <b>{fmt_int(s30.get('views'))}</b>",
        f"• Clicks: <b>{fmt_int(s30.get('clicks'))}</b> (CTR {fmt_num(s30.get('ctr_pct'), 2, '%')}) | Actions: <b>{fmt_int(s30.get('actions'))}</b> (CVR {fmt_num(s30.get('cvr_click_to_action_pct'), 2, '%')})",
        f"• eCPM: <b>{fmt_num(s30.get('effective_cpm'), 4)}</b> | CPC: <b>{fmt_num(s30.get('cpc'), 5)}</b> | CPA: <b>{fmt_num(s30.get('cpa'), 4)}</b>",
        "",
        "🏆 <b>Current Ads Lifetime</b>",
        f"• Spend: <b>{fmt_num(s_life.get('spent_budget'), 4)} {cur}</b> | Views: <b>{fmt_int(s_life.get('views'))}</b> | Clicks: <b>{fmt_int(s_life.get('clicks'))}</b> | Actions: <b>{fmt_int(s_life.get('actions'))}</b>",
        f"• CTR: <b>{fmt_num(s_life.get('ctr_pct'), 2, '%')}</b> | CVR: <b>{fmt_num(s_life.get('cvr_click_to_action_pct'), 2, '%')}</b> | CPA: <b>{fmt_num(s_life.get('cpa'), 4)} {cur}</b>",
        "",
        f"🧾 <b>Ledger:</b> {tx_sum.get('total_count', 0)} account txs | {len(snapshot.get('ad_transactions') or [])} ad txs | {len(snapshot.get('monthly_reports') or [])} monthly rows",
        f"⏱️ <i>Fetched in {meta.get('fetch_duration_sec', 0)}s • {esc(meta.get('timezone', 'UTC'))}</i>",
    ]
    return "\n".join(lines)


def format_account_details(snapshot: dict[str, Any]) -> str:
    acct = snapshot.get("account") or {}
    info = snapshot.get("account_info") or {}
    meta = snapshot.get("meta") or {}
    cur = esc(acct.get("currency") or "")

    lines = [
        "👤 <b>Telegram Ads Account Details</b>",
        "",
        f"• Title: <b>{esc(acct.get('title') or info.get('title') or '—')}</b>",
        f"• Account ID: <code>{esc(acct.get('account_id'))}</code>",
        f"• Account Number: <code>{esc(info.get('account_number') or '—')}</code>",
        f"• Currency: <b>{cur}</b>",
        f"• Full Name: {esc(info.get('full_name') or '—')}",
        f"• Country / City: {esc(info.get('country') or '—')} / {esc(info.get('city') or '—')}",
        "",
        "💰 <b>Budget</b>",
        f"• Spent (All-Time): <b>{fmt_num(acct.get('spent_budget'), 4)} {cur}</b>",
        f"• Remaining Balance: <b>{fmt_num(acct.get('remaining_budget'), 4)} {cur}</b>",
        f"• Allocated in Ads: <b>{fmt_num(acct.get('ads_budget'), 4)} {cur}</b>",
        "",
        "🔌 <b>API Endpoint Coverage</b>",
    ]

    for ep, status in (meta.get("api_coverage") or {}).items():
        if status.get("ok"):
            extra = ""
            if "rows" in status:
                extra = f" ({status['rows']} rows)"
            elif "count" in status:
                extra = f" ({status['count']})"
            lines.append(f"• ✅ <code>{esc(ep)}</code>{extra}")
        else:
            lines.append(f"• ⚠️ <code>{esc(ep)}</code>: {esc(status.get('error'))}")

    return "\n".join(lines)


def format_ads_list(ads: list[dict[str, Any]], currency: str = "") -> str:
    if not ads:
        return "📣 No advertisements found on this account."

    lines = [f"📣 <b>All Advertisements ({len(ads)})</b> — sorted by spend\n"]
    for a in ads:
        st = str(a.get("status") or "unknown")
        em = STATUS_EMOJI.get(st, "•")
        k = a.get("kpis") or {}
        cur = esc(a.get("currency") or currency)
        lines.append(
            f"{em} <b>#{a.get('ad_id')} — {esc(a.get('title'))}</b> [{esc(st)}]\n"
            f"   Spend: <b>{fmt_num(a.get('spent_budget'), 4)} {cur}</b> (Rem: {fmt_num(a.get('remaining_budget'), 4)}) | CPM: {fmt_num(a.get('cpm'), 3)}\n"
            f"   Views: <b>{fmt_int(a.get('views'))}</b> | Clicks: <b>{fmt_int(a.get('clicks'))}</b> ({fmt_num(k.get('ctr_pct'), 2, '%')}) | "
            f"Actions: <b>{fmt_int(a.get('actions'))}</b> | CPA: <b>{fmt_num(k.get('cpa'), 4)}</b>\n"
            f"   Inspect: /ad_{a.get('ad_id')}"
        )
    return "\n".join(lines)


def format_ad_detail(
    ad: dict[str, Any],
    daily_stats: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
) -> str:
    k = ad.get("kpis") or {}
    ts = ad.get("target_summary") or {}
    cur = esc(ad.get("currency") or "")
    st = str(ad.get("status") or "unknown")
    em = STATUS_EMOJI.get(st, "•")

    lines = [
        f"{em} <b>Ad #{ad.get('ad_id')} — {esc(ad.get('title'))}</b>",
        f"Status: <b>{esc(st)}</b> | Placement: <code>{esc(ad.get('placement'))}</code> | Action: <code>{esc(ad.get('action_type') or '—')}</code>",
        f"URL: {esc(ad.get('promote_url') or '—')}",
        "",
        "📝 <b>Ad Copy</b>",
        f"<i>{esc(ad.get('text_clean') or '—')}</i>",
        "",
        "💰 <b>Budget & Pricing</b>",
        f"• CPM Bid: <b>{fmt_num(ad.get('cpm'), 4)} {cur}</b> | Effective CPM: <b>{fmt_num(k.get('effective_cpm'), 4)} {cur}</b>",
        f"• Spent: <b>{fmt_num(ad.get('spent_budget'), 4)} {cur}</b> | Remaining: <b>{fmt_num(ad.get('remaining_budget'), 4)} {cur}</b>",
        f"• Daily Spent / Limit: <b>{fmt_num(ad.get('daily_spent_budget'), 4)}</b> / <b>{fmt_num(ad.get('daily_budget_limit'), 4)} {cur}</b>",
        f"• Freq Cap: {esc(ad.get('impression_frequency') or '—')} / {esc(ad.get('impression_frequency_period') or '—')}",
        "",
        "📊 <b>Lifetime Performance</b>",
        f"• Views: <b>{fmt_int(ad.get('views'))}</b> | Opens: <b>{fmt_int(ad.get('opens'))}</b> | Clicks: <b>{fmt_int(ad.get('clicks'))}</b>",
        f"• Joins: <b>{fmt_int(ad.get('joins'))}</b> | Actions: <b>{fmt_int(ad.get('actions'))}</b>",
        f"• CTR: <b>{fmt_num(k.get('ctr_pct'), 2, '%')}</b> | CVR (Click→Act): <b>{fmt_num(k.get('cvr_click_to_action_pct'), 2, '%')}</b>",
        f"• CPC: <b>{fmt_num(k.get('cpc'), 5)} {cur}</b> | CPA: <b>{fmt_num(k.get('cpa'), 4)} {cur}</b> | CPJ: <b>{fmt_num(k.get('cpj'), 4)} {cur}</b>",
        "",
        "🎯 <b>Targeting</b>",
    ]

    for label, key in [
        ("Type", "target_type"),
        ("Languages", "target_languages"),
        ("Topics", "target_topics"),
        ("Exclude Topics", "target_exclude_topics"),
        ("Channels", "target_channels"),
        ("Exclude Channels", "target_exclude_channels"),
        ("Bots", "target_bots"),
        ("Countries", "target_countries"),
        ("Locations", "target_locations"),
        ("Audiences", "target_audiences"),
        ("Queries", "target_search_queries"),
    ]:
        val = ts.get(key)
        if val:
            lines.append(f"• {label}: {esc(val)}")

    if ad.get("schedule_readable"):
        lines.append(f"• Schedule: <code>{esc(ad['schedule_readable'])}</code>")
    if ad.get("decline_reason_text"):
        lines.append(f"\n⚠️ <b>Decline Reason:</b> {esc(ad['decline_reason_text'])}")

    active_days = [r for r in daily_stats if (r.get("views") or 0) > 0 or (r.get("spent_budget") or 0) > 0]
    if active_days:
        lines.append("\n📅 <b>Recent Active Days (last 10)</b>")
        lines.append("<pre>")
        lines.append(f"{'Date':10s} {'Views':>7s} {'Clk':>5s} {'Act':>4s} {'Spend':>8s}")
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
        lines.append(f"\n🧾 <b>Recent Ad Transactions ({len(transactions)} total)</b>")
        for tx in transactions[:5]:
            peer_type = tx.get("peer_type") or (tx.get("peer") or {}).get("type", "")
            views_note = f" ({tx['peer_views']} views)" if tx.get("peer_views") else ""
            lines.append(
                f"• {unix_to_local_dt(tx.get('date'))} | <b>{float(tx.get('amount') or 0):+.4f} {cur}</b> | {esc(peer_type)}{esc(views_note)}"
            )

    return "\n".join(lines)


def format_daily_stats(
    rows: list[dict[str, Any]],
    currency: str = "",
    days_label: int = 14,
    remove_zeros: bool = True,
) -> str:
    if not rows:
        return "📅 No daily statistics available for this period."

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

    header = f"📅 <b>Account Daily Stats (Last {len(recent)} Days)</b>"
    if remove_zeros and skipped > 0:
        header += f" — <i>{len(display_rows)} active, {skipped} zero days hidden</i>"

    lines = [
        header,
        f"Total: <b>{fmt_num(total_spent, 4)} {esc(currency)}</b> | Views: <b>{fmt_int(total_views)}</b> | "
        f"Clicks: <b>{fmt_int(total_clicks)}</b> ({fmt_num(ctr, 2, '%')}) | Actions: <b>{fmt_int(total_actions)}</b> (CPA {fmt_num(cpa, 4)})",
    ]
    if not display_rows:
        lines.append("\n<i>No active days in this window. Use /stats_raw to view all zero rows.</i>")
        return "\n".join(lines)

    lines.append("<pre>")
    lines.append(f"{'Date':10s} {'Views':>7s} {'Clk':>5s} {'Act':>4s} {'Spend':>8s}")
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
        lines.append("<i>Tip: use /stats_raw to include zero-activity days.</i>")
    return "\n".join(lines)


def format_monthly_reports(rows: list[dict[str, Any]], currency: str = "") -> str:
    if not rows:
        return "📆 No monthly report data found."

    by_month: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_month.setdefault(str(r.get("month") or ""), []).append(r)

    lines = ["📆 <b>Monthly Performance Breakdown (Incl. Deleted Ads)</b>\n"]
    for month in sorted(by_month.keys(), reverse=True):
        m_rows = by_month[month]
        v = sum(int(r.get("views") or 0) for r in m_rows)
        c = sum(int(r.get("clicks") or 0) for r in m_rows)
        a = sum(int(r.get("actions") or 0) for r in m_rows)
        s = sum(float(r.get("spent_budget") or 0.0) for r in m_rows)
        ctr = (c / v * 100.0) if v > 0 else None
        cpa = (s / a) if a > 0 else None
        deleted_cnt = sum(1 for r in m_rows if r.get("ad_is_deleted"))
        del_note = f" ({deleted_cnt} deleted)" if deleted_cnt else ""
        lines.append(
            f"🗓️ <b>{esc(month)}</b> — {len(m_rows)} ads{del_note}\n"
            f"   Spend: <b>{fmt_num(s, 4)} {esc(currency)}</b> | Views: <b>{fmt_int(v)}</b> | Clicks: <b>{fmt_int(c)}</b> ({fmt_num(ctr, 2, '%')}) | "
            f"Actions: <b>{fmt_int(a)}</b> | CPA: <b>{fmt_num(cpa, 4)}</b>"
        )
    return "\n".join(lines)


def format_transactions_summary(txs: list[dict[str, Any]], currency: str = "") -> str:
    if not txs:
        return "🧾 No account transactions found."

    inflows = sum(float(t.get("amount") or 0.0) for t in txs if float(t.get("amount") or 0.0) > 0)
    outflows = sum(float(t.get("amount") or 0.0) for t in txs if float(t.get("amount") or 0.0) < 0)
    by_type: dict[str, float] = {}
    for t in txs:
        pt = str(t.get("peer_type") or (t.get("peer") or {}).get("type") or "other")
        by_type[pt] = by_type.get(pt, 0.0) + float(t.get("amount") or 0.0)

    lines = [
        f"🧾 <b>Account Financial Ledger ({len(txs)} transactions)</b>",
        f"• Total Inflows: <b>+{fmt_num(inflows, 4)} {esc(currency)}</b>",
        f"• Total Outflows: <b>{fmt_num(outflows, 4)} {esc(currency)}</b>",
        f"• Net Flow: <b>{fmt_num(inflows + outflows, 4)} {esc(currency)}</b>",
        "",
        "📂 <b>By Peer Type</b>",
    ]
    for pt, amt in sorted(by_type.items(), key=lambda x: abs(x[1]), reverse=True):
        lines.append(f"• <code>{esc(pt)}</code>: <b>{amt:+.4f} {esc(currency)}</b>")

    lines.append("\n🕒 <b>Latest 15 Transactions</b>")
    for t in txs[:15]:
        pt = t.get("peer_type") or (t.get("peer") or {}).get("type", "")
        title = t.get("peer_ad_title") or ""
        label = f"{pt}: {title}" if title else pt
        lines.append(
            f"• {unix_to_local_dt(t.get('date'))} | <b>{float(t.get('amount') or 0):+.4f} {esc(currency)}</b> | {esc(label)}"
        )
    return "\n".join(lines)
