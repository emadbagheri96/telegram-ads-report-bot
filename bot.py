"""Telegram bot interface for comprehensive Telegram Ads API reporting and exports."""

from __future__ import annotations

import io
import logging
import re
import time
from typing import Any

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from ads_client import TelegramAdsAPIError, TelegramAdsClient
from collector import collect_full_snapshot, enrich_ad, enrich_stat_row
from config import ADS_API_BASE_URL, ALLOWED_USER_IDS, TELEGRAM_ADS_BOT_TOKEN, TELEGRAM_ADS_TOKEN
from exporter import build_ads_csv_export, build_export_zip, build_json_export
from formatter import (
    chunk_html,
    esc,
    format_account_details,
    format_ad_detail,
    format_ads_list,
    format_daily_stats,
    format_executive_summary,
    format_monthly_reports,
    format_transactions_summary,
)

logger = logging.getLogger(__name__)

BOT_COMMANDS = [
    BotCommand("start", "Open main menu"),
    BotCommand("report", "Clean summary + ZIP without zero rows [days]"),
    BotCommand("export", "Clean analysis ZIP (no zero rows/empty cols) [days]"),
    BotCommand("export5m", "Clean ZIP + 5-min intraday stats (no zeros)"),
    BotCommand("export_raw", "Full raw ZIP keeping all zero rows & empty cols [days]"),
    BotCommand("json", "Clean JSON snapshot (no zero rows) [days]"),
    BotCommand("json_raw", "Raw JSON snapshot (with all zero rows) [days]"),
    BotCommand("csv", "Download ads overview CSV"),
    BotCommand("account", "Account balances, profile & API coverage"),
    BotCommand("ads", "All ads performance leaderboard"),
    BotCommand("ad", "Inspect a single ad by ID (/ad <id>)"),
    BotCommand("stats", "Active daily stats (zero days hidden) [days]"),
    BotCommand("stats_raw", "All daily stats including zero days [days]"),
    BotCommand("monthly", "Monthly breakdown (incl. deleted ads)"),
    BotCommand("transactions", "Account financial ledger summary"),
    BotCommand("help", "Show all commands"),
]


def _main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✨ Clean Report + ZIP (no 0s)", callback_data="act:report:90"),
            ],
            [
                InlineKeyboardButton("📦 Clean ZIP (30d)", callback_data="act:export:30"),
                InlineKeyboardButton("📦 Clean ZIP (365d)", callback_data="act:export:365"),
                InlineKeyboardButton("⏱️ Clean + 5m", callback_data="act:export5m:30"),
            ],
            [
                InlineKeyboardButton("🗂️ Raw Full ZIP (with 0s)", callback_data="act:export_raw:90"),
                InlineKeyboardButton("📄 Clean JSON", callback_data="act:json:90"),
            ],
            [
                InlineKeyboardButton("📣 All Ads", callback_data="act:ads"),
                InlineKeyboardButton("📅 Daily (14d)", callback_data="act:stats:14"),
                InlineKeyboardButton("📆 Monthly", callback_data="act:monthly"),
            ],
            [
                InlineKeyboardButton("🧾 Ledger", callback_data="act:transactions"),
                InlineKeyboardButton("👤 Account & API", callback_data="act:account"),
            ],
        ]
    )


def _is_authorized(update: Update) -> bool:
    if not ALLOWED_USER_IDS:
        return True
    user = update.effective_user
    if user and user.id in ALLOWED_USER_IDS:
        return True
    logger.warning(
        "Unauthorized access attempt by user_id=%s username=%s",
        user.id if user else None,
        user.username if user else None,
    )
    return False


async def _reject_unauthorized(update: Update) -> None:
    if update.callback_query:
        await update.callback_query.answer("Access denied.", show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text("⛔ This bot is private. Access denied.")


def _parse_days(args: list[str] | None, default: int = 90, max_days: int = 990) -> int:
    if not args:
        return default
    try:
        val = int(args[0])
        return max(1, min(val, max_days))
    except ValueError:
        return default


def _get_client(context: ContextTypes.DEFAULT_TYPE) -> TelegramAdsClient:
    return context.application.bot_data["ads_client"]


async def _send_html(update: Update, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    chat = update.effective_chat
    if not chat:
        return
    chunks = chunk_html(text)
    for idx, part in enumerate(chunks):
        markup = reply_markup if idx == len(chunks) - 1 else None
        await chat.send_message(
            text=part,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=markup,
        )


async def _send_document(update: Update, filename: str, payload: bytes, caption: str) -> None:
    chat = update.effective_chat
    if not chat:
        return
    bio = io.BytesIO(payload)
    bio.name = filename
    await chat.send_document(
        document=bio,
        filename=filename,
        caption=caption,
        parse_mode=ParseMode.HTML,
    )


# ── Core Action Runners ──────────────────────────────────────────────────────


async def _run_full_report(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    days: int = 90,
    include_5min: bool = False,
    send_summary: bool = True,
    send_zip: bool = True,
    remove_zeros: bool = True,
) -> None:
    chat = update.effective_chat
    if not chat:
        return
    mode_label = "clean (no zero rows)" if remove_zeros else "raw (incl. all zero rows)"
    status_msg = await chat.send_message(
        f"⏳ Collecting Telegram Ads data — {mode_label} ({days}d daily"
        f"{' + 3d 5-min' if include_5min else ''})..."
    )
    await chat.send_action(ChatAction.TYPING)

    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(
            client=client,
            days=days,
            include_5min=include_5min,
            include_reference_lists=not remove_zeros,
            remove_zeros=remove_zeros,
        )
        await status_msg.delete()

        if send_summary:
            await _send_html(update, format_executive_summary(snapshot), reply_markup=_main_menu_keyboard())

        if send_zip:
            await chat.send_action(ChatAction.UPLOAD_DOCUMENT)
            filename, zip_bytes = build_export_zip(snapshot)
            meta = snapshot.get("meta") or {}
            removed = (meta.get("removed_zero_rows") or {}).get("total_removed", 0)
            mode_note = (
                f"✨ Clean mode: <b>{removed:,}</b> zero-activity rows &amp; empty cols removed"
                if remove_zeros
                else "🗂️ Raw mode: all zero-activity rows &amp; reference lists kept"
            )
            caption = (
                f"📦 <b>Telegram Ads Analysis Bundle</b>\n"
                f"{mode_note}\n"
                f"• Ads: <b>{len(snapshot.get('ads') or [])}</b> | "
                f"Active daily rows: <b>{len(snapshot.get('ad_daily_stats') or [])}</b> | "
                f"Monthly rows: <b>{len(snapshot.get('monthly_reports') or [])}</b>\n"
                f"• Account txs: <b>{len(snapshot.get('account_transactions') or [])}</b> | "
                f"Ad txs: <b>{len(snapshot.get('ad_transactions') or [])}</b>\n"
                f"• Includes: <code>full_report.json</code>, <code>summary.md</code>, UTF-8 CSVs"
                f"{' (incl. 5-min)' if include_5min else ''}\n"
                f"• Fetched in {meta.get('fetch_duration_sec', 0)}s ({len(zip_bytes) / 1024:.1f} KB)"
            )
            await _send_document(update, filename, zip_bytes, caption)
    except TelegramAdsAPIError as exc:
        await status_msg.edit_text(f"❌ Telegram Ads API error: {exc}")
    except Exception as exc:
        logger.exception("Error generating full report")
        await status_msg.edit_text(f"❌ Failed to generate report: {exc}")


async def _run_json_export(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    days: int = 90,
    remove_zeros: bool = True,
) -> None:
    chat = update.effective_chat
    if not chat:
        return
    mode_label = "clean (no zeros)" if remove_zeros else "raw (with zeros)"
    status_msg = await chat.send_message(f"⏳ Fetching {mode_label} JSON snapshot ({days}d)...")
    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(
            client=client,
            days=days,
            include_5min=False,
            include_reference_lists=not remove_zeros,
            remove_zeros=remove_zeros,
        )
        filename, data = build_json_export(snapshot)
        removed = ((snapshot.get("meta") or {}).get("removed_zero_rows") or {}).get("total_removed", 0)
        await status_msg.delete()
        await chat.send_action(ChatAction.UPLOAD_DOCUMENT)
        extra = f", {removed:,} zero rows removed" if remove_zeros else ", all zero rows kept"
        await _send_document(
            update,
            filename,
            data,
            f"📄 <b>Telegram Ads JSON Snapshot</b> ({days}d{extra}, {len(data) / 1024:.1f} KB)",
        )
    except Exception as exc:
        logger.exception("Error generating JSON export")
        await status_msg.edit_text(f"❌ Failed to export JSON: {exc}")


async def _run_csv_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message("⏳ Fetching ads overview CSV...")
    try:
        client = _get_client(context)
        ads_raw = await client.get_all_ads(return_target=True, enrich_by_id=True)
        ads = [enrich_ad(a) for a in ads_raw]
        ads.sort(key=lambda a: float(a.get("spent_budget") or 0.0), reverse=True)
        filename, data = build_ads_csv_export({"ads": ads})
        await status_msg.delete()
        await chat.send_action(ChatAction.UPLOAD_DOCUMENT)
        await _send_document(
            update,
            filename,
            data,
            f"📊 <b>Ads Overview CSV</b> ({len(ads)} ads, UTF-8 BOM for Excel)",
        )
    except Exception as exc:
        logger.exception("Error generating CSV export")
        await status_msg.edit_text(f"❌ Failed to export CSV: {exc}")


async def _run_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message("⏳ Checking account details & API coverage...")
    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(client=client, days=7, include_5min=False, include_reference_lists=True)
        await status_msg.delete()
        await _send_html(update, format_account_details(snapshot), reply_markup=_main_menu_keyboard())
    except Exception as exc:
        logger.exception("Error fetching account details")
        await status_msg.edit_text(f"❌ Failed to fetch account details: {exc}")


async def _run_ads(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message("⏳ Fetching all advertisements...")
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        ads_raw = await client.get_all_ads(return_target=True, enrich_by_id=True)
        ads = [enrich_ad(a) for a in ads_raw]
        ads.sort(key=lambda a: float(a.get("spent_budget") or 0.0), reverse=True)
        await status_msg.delete()

        buttons: list[list[InlineKeyboardButton]] = []
        row: list[InlineKeyboardButton] = []
        for a in ads[:12]:
            label = f"#{a['ad_id']} {str(a.get('title') or '')[:18]}"
            row.append(InlineKeyboardButton(label, callback_data=f"act:ad:{a['ad_id']}"))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("📊 Export Ads CSV", callback_data="act:csv")])

        await _send_html(
            update,
            format_ads_list(ads, currency=str(acct.get("currency") or "")),
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    except Exception as exc:
        logger.exception("Error fetching ads")
        await status_msg.edit_text(f"❌ Failed to fetch ads: {exc}")


async def _run_single_ad(update: Update, context: ContextTypes.DEFAULT_TYPE, ad_id: int) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message(f"⏳ Loading details for Ad #{ad_id}...")
    try:
        client = _get_client(context)
        ad_raw = await client.get_ad_by_id(ad_id, return_target=True)
        if not ad_raw:
            await status_msg.edit_text(f"❌ Ad #{ad_id} not found.")
            return
        ad = enrich_ad(ad_raw)
        now_ts = int(time.time())
        daily_raw = await client.get_ad_stats(ad_id, now_ts - 30 * 86400, now_ts, interval=86400)
        txs_raw = await client.get_all_ad_transactions(ad_id)
        daily = [enrich_stat_row(r) for r in daily_raw]
        txs = [
            {
                **t,
                "peer_type": (t.get("peer") or {}).get("type", ""),
                "peer_views": (t.get("peer") or {}).get("views", ""),
            }
            for t in txs_raw
        ]
        await status_msg.delete()
        await _send_html(update, format_ad_detail(ad, daily, txs))
    except Exception as exc:
        logger.exception("Error fetching single ad %s", ad_id)
        await status_msg.edit_text(f"❌ Failed to fetch Ad #{ad_id}: {exc}")


async def _run_daily_stats(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    days: int = 14,
    remove_zeros: bool = True,
) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message(f"⏳ Fetching last {days} days of account stats...")
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        now_ts = int(time.time())
        raw = await client.get_account_stats(now_ts - days * 86400, now_ts, interval=86400)
        rows = [enrich_stat_row(r) for r in raw]
        await status_msg.delete()
        await _send_html(
            update,
            format_daily_stats(
                rows,
                currency=str(acct.get("currency") or ""),
                days_label=days,
                remove_zeros=remove_zeros,
            ),
        )
    except Exception as exc:
        logger.exception("Error fetching daily stats")
        await status_msg.edit_text(f"❌ Failed to fetch daily stats: {exc}")


async def _run_monthly(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message("⏳ Fetching monthly reports across all active months...")
    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(client=client, days=7, include_5min=False, include_reference_lists=False)
        await status_msg.delete()
        cur = str((snapshot.get("account") or {}).get("currency") or "")
        await _send_html(update, format_monthly_reports(snapshot.get("monthly_reports") or [], currency=cur))
    except Exception as exc:
        logger.exception("Error fetching monthly reports")
        await status_msg.edit_text(f"❌ Failed to fetch monthly reports: {exc}")


async def _run_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    status_msg = await chat.send_message("⏳ Fetching complete account transaction ledger...")
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        txs_raw = await client.get_all_account_transactions()
        txs = [
            {
                **t,
                "peer_type": (t.get("peer") or {}).get("type", ""),
                "peer_ad_title": (t.get("peer") or {}).get("ad_title", ""),
            }
            for t in txs_raw
        ]
        await status_msg.delete()
        await _send_html(
            update,
            format_transactions_summary(txs, currency=str(acct.get("currency") or "")),
        )
    except Exception as exc:
        logger.exception("Error fetching transactions")
        await status_msg.edit_text(f"❌ Failed to fetch transactions: {exc}")


# ── Command Handlers ─────────────────────────────────────────────────────────


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    text = (
        "📊 <b>Telegram Ads Analytics &amp; Report Bot</b>\n\n"
        "Pulls <b>every available metric</b> from the official Telegram Ads API "
        "(account balances, all ads with full targeting &amp; schedules, daily &amp; 5-min stats, "
        "monthly reports including deleted ads, full financial ledgers, audiences &amp; pixels).\n\n"
        "✨ <b>Clean mode</b> (default) strips all-zero inactive time-series rows and always-empty CSV columns.\n"
        "🗂️ <b>Raw mode</b> preserves every zero row and reference list for continuous time-series charting."
    )
    await _send_html(update, text, reply_markup=_main_menu_keyboard())


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    text = (
        "📖 <b>Available Commands</b>\n\n"
        "<b>Clean Reports (zero-activity rows &amp; empty cols removed):</b>\n"
        "• /report <code>[days]</code> — Executive summary + clean ZIP (default 90d)\n"
        "• /export <code>[days]</code> — Clean analysis ZIP (CSVs + JSON + MD)\n"
        "• /export5m — Clean ZIP including 5-min intraday stats (last 3d)\n"
        "• /json <code>[days]</code> — Clean JSON snapshot\n"
        "• /stats <code>[days]</code> — Active daily stats table (default 14d)\n\n"
        "<b>Raw Full Reports (all zero rows kept):</b>\n"
        "• /report_raw <code>[days]</code> — Executive summary + full raw ZIP\n"
        "• /export_raw <code>[days]</code> — Full raw ZIP with all zero rows &amp; cols\n"
        "• /export5m_raw — Full raw ZIP + 5-min stats with all zero rows\n"
        "• /json_raw <code>[days]</code> — Full raw JSON snapshot\n"
        "• /stats_raw <code>[days]</code> — Daily stats including zero days\n\n"
        "<b>Other Views:</b>\n"
        "• /csv — Ads overview CSV (Excel-ready UTF-8)\n"
        "• /account — Account balances, profile &amp; API coverage\n"
        "• /ads — All advertisements leaderboard with inspect buttons\n"
        "• /ad <code>&lt;id&gt;</code> — Deep dive into a specific ad (or /ad_66)\n"
        "• /monthly — Monthly totals across all active months (incl. deleted ads)\n"
        "• /transactions — Account financial ledger summary"
    )
    await _send_html(update, text, reply_markup=_main_menu_keyboard())


async def cmd_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_full_report(update, context, days=days, include_5min=False, send_summary=True, send_zip=True, remove_zeros=True)


async def cmd_report_raw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_full_report(update, context, days=days, include_5min=False, send_summary=True, send_zip=True, remove_zeros=False)


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_full_report(update, context, days=days, include_5min=False, send_summary=False, send_zip=True, remove_zeros=True)


async def cmd_export_raw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_full_report(update, context, days=days, include_5min=False, send_summary=False, send_zip=True, remove_zeros=False)


async def cmd_export5m(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=30)
    await _run_full_report(update, context, days=days, include_5min=True, send_summary=False, send_zip=True, remove_zeros=True)


async def cmd_export5m_raw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=30)
    await _run_full_report(update, context, days=days, include_5min=True, send_summary=False, send_zip=True, remove_zeros=False)


async def cmd_json(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_json_export(update, context, days=days, remove_zeros=True)


async def cmd_json_raw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=90)
    await _run_json_export(update, context, days=days, remove_zeros=False)


async def cmd_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await _run_csv_export(update, context)


async def cmd_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await _run_account(update, context)


async def cmd_ads(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await _run_ads(update, context)


async def cmd_ad(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    if not context.args or not context.args[0].isdigit():
        await _send_html(update, "Usage: <code>/ad &lt;ad_id&gt;</code> (for example, <code>/ad 66</code>).")
        return
    await _run_single_ad(update, context, int(context.args[0]))


async def cmd_ad_shortcut(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    text = (update.effective_message.text or "").strip() if update.effective_message else ""
    m = re.match(r"^/ad_(\d+)(?:@\w+)?$", text)
    if m:
        await _run_single_ad(update, context, int(m.group(1)))


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=14, max_days=60)
    await _run_daily_stats(update, context, days=days, remove_zeros=True)


async def cmd_stats_raw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    days = _parse_days(context.args, default=14, max_days=60)
    await _run_daily_stats(update, context, days=days, remove_zeros=False)


async def cmd_monthly(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await _run_monthly(update, context)


async def cmd_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await _run_transactions(update, context)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    query = update.callback_query
    if not query or not query.data:
        return
    await query.answer()

    parts = query.data.split(":")
    if len(parts) < 2 or parts[0] != "act":
        return

    action = parts[1]
    arg = parts[2] if len(parts) > 2 else ""

    if action == "report":
        days = int(arg) if arg.isdigit() else 90
        await _run_full_report(update, context, days=days, include_5min=False, send_summary=True, send_zip=True, remove_zeros=True)
    elif action == "export":
        days = int(arg) if arg.isdigit() else 90
        await _run_full_report(update, context, days=days, include_5min=False, send_summary=False, send_zip=True, remove_zeros=True)
    elif action == "export_raw":
        days = int(arg) if arg.isdigit() else 90
        await _run_full_report(update, context, days=days, include_5min=False, send_summary=False, send_zip=True, remove_zeros=False)
    elif action == "export5m":
        days = int(arg) if arg.isdigit() else 30
        await _run_full_report(update, context, days=days, include_5min=True, send_summary=False, send_zip=True, remove_zeros=True)
    elif action == "json":
        days = int(arg) if arg.isdigit() else 90
        await _run_json_export(update, context, days=days, remove_zeros=True)
    elif action == "csv":
        await _run_csv_export(update, context)
    elif action == "ads":
        await _run_ads(update, context)
    elif action == "ad" and arg.isdigit():
        await _run_single_ad(update, context, int(arg))
    elif action == "stats":
        days = int(arg) if arg.isdigit() else 14
        await _run_daily_stats(update, context, days=days, remove_zeros=True)
    elif action == "monthly":
        await _run_monthly(update, context)
    elif action == "transactions":
        await _run_transactions(update, context)
    elif action == "account":
        await _run_account(update, context)


async def _post_init(app: Application) -> None:
    app.bot_data["ads_client"] = TelegramAdsClient(
        token=TELEGRAM_ADS_TOKEN,
        base_url=ADS_API_BASE_URL,
    )
    await app.bot.set_my_commands(BOT_COMMANDS)
    me = await app.bot.get_me()
    logger.info("Telegram Ads Report Bot started as @%s (id=%s)", me.username, me.id)


async def _post_shutdown(app: Application) -> None:
    client: TelegramAdsClient | None = app.bot_data.get("ads_client")
    if client:
        await client.aclose()


def build_application() -> Application:
    app = (
        Application.builder()
        .token(TELEGRAM_ADS_BOT_TOKEN)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("report", cmd_report))
    app.add_handler(CommandHandler("report_raw", cmd_report_raw))
    app.add_handler(CommandHandler("export", cmd_export))
    app.add_handler(CommandHandler("export_raw", cmd_export_raw))
    app.add_handler(CommandHandler("export5m", cmd_export5m))
    app.add_handler(CommandHandler("export5m_raw", cmd_export5m_raw))
    app.add_handler(CommandHandler("json", cmd_json))
    app.add_handler(CommandHandler("json_raw", cmd_json_raw))
    app.add_handler(CommandHandler("csv", cmd_csv))
    app.add_handler(CommandHandler("account", cmd_account))
    app.add_handler(CommandHandler("ads", cmd_ads))
    app.add_handler(CommandHandler("ad", cmd_ad))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("stats_raw", cmd_stats_raw))
    app.add_handler(CommandHandler("monthly", cmd_monthly))
    app.add_handler(CommandHandler("transactions", cmd_transactions))
    app.add_handler(MessageHandler(filters.Regex(r"^/ad_\d+(?:@\w+)?$"), cmd_ad_shortcut))
    app.add_handler(CallbackQueryHandler(on_callback))
    return app
