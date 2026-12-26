"""Bilingual (EN / FA) Telegram bot for Telegram Ads API reporting and exports."""

from __future__ import annotations

import io
import logging
import re
import time
from typing import Any

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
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
from config import ADS_API_BASE_URL, ALLOWED_USER_IDS, DEFAULT_LANG, TELEGRAM_ADS_BOT_TOKEN, TELEGRAM_ADS_TOKEN
from exporter import build_ads_csv_export, build_export_zip, build_json_export
from formatter import (
    chunk_html,
    esc,
    fmt_int,
    fmt_num,
    format_account_details,
    format_ad_detail,
    format_ads_list,
    format_daily_stats,
    format_executive_summary,
    format_guide,
    format_help,
    format_monthly_reports,
    format_transactions_summary,
    format_welcome,
)
from i18n import get_user_lang, normalize_lang, set_user_lang, t

logger = logging.getLogger(__name__)

COMMAND_ORDER = (
    "start",
    "report",
    "export",
    "export5m",
    "export_raw",
    "json",
    "json_raw",
    "csv",
    "account",
    "ads",
    "ad",
    "stats",
    "stats_raw",
    "monthly",
    "transactions",
    "guide",
    "lang",
    "help",
)


def _other_lang(lang: str) -> str:
    return "en" if normalize_lang(lang) == "fa" else "fa"


def _active_lang(update: Update) -> str:
    user = update.effective_user
    return get_user_lang(user.id if user else None)


def _build_commands(lang: str) -> list[BotCommand]:
    lg = normalize_lang(lang)
    return [BotCommand(cmd, t(lg, f"bot_commands.{cmd}")) for cmd in COMMAND_ORDER]


def _main_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    lg = normalize_lang(lang)
    other = _other_lang(lg)
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lg, "buttons.clean_report"), callback_data="act:report:90"),
            ],
            [
                InlineKeyboardButton(t(lg, "buttons.clean_zip_30"), callback_data="act:export:30"),
                InlineKeyboardButton(t(lg, "buttons.clean_zip_365"), callback_data="act:export:365"),
                InlineKeyboardButton(t(lg, "buttons.clean_zip_5m"), callback_data="act:export5m:30"),
            ],
            [
                InlineKeyboardButton(t(lg, "buttons.raw_zip"), callback_data="act:export_raw:90"),
                InlineKeyboardButton(t(lg, "buttons.clean_json"), callback_data="act:json:90"),
            ],
            [
                InlineKeyboardButton(t(lg, "buttons.all_ads"), callback_data="act:ads"),
                InlineKeyboardButton(t(lg, "buttons.daily_14"), callback_data="act:stats:14"),
                InlineKeyboardButton(t(lg, "buttons.monthly"), callback_data="act:monthly"),
            ],
            [
                InlineKeyboardButton(t(lg, "buttons.ledger"), callback_data="act:transactions"),
                InlineKeyboardButton(t(lg, "buttons.account"), callback_data="act:account"),
            ],
            [
                InlineKeyboardButton(t(lg, "buttons.guide"), callback_data="act:guide"),
                InlineKeyboardButton(t(lg, "buttons.switch_lang"), callback_data=f"act:lang:{other}:menu"),
            ],
        ]
    )


def _view_keyboard(
    lang: str,
    view: str,
    extra_rows: list[list[InlineKeyboardButton]] | None = None,
) -> InlineKeyboardMarkup:
    lg = normalize_lang(lang)
    other = _other_lang(lg)
    rows: list[list[InlineKeyboardButton]] = list(extra_rows or [])
    rows.append(
        [
            InlineKeyboardButton(t(lg, "buttons.back_menu"), callback_data="act:menu"),
            InlineKeyboardButton(t(lg, "buttons.switch_lang"), callback_data=f"act:lang:{other}:{view}"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def _ads_keyboard(ads: list[dict[str, Any]], lang: str) -> InlineKeyboardMarkup:
    lg = normalize_lang(lang)
    extra: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for a in ads[:12]:
        label = f"#{a['ad_id']} {str(a.get('title') or '')[:16]}"
        row.append(InlineKeyboardButton(label, callback_data=f"act:ad:{a['ad_id']}"))
        if len(row) == 2:
            extra.append(row)
            row = []
    if row:
        extra.append(row)
    extra.append([InlineKeyboardButton(t(lg, "buttons.export_ads_csv"), callback_data="act:csv")])
    return _view_keyboard(lg, "ads", extra)


def _daily_keyboard(days: int, remove_zeros: bool, lang: str) -> InlineKeyboardMarkup:
    lg = normalize_lang(lang)
    toggle_btn = (
        InlineKeyboardButton(t(lg, "buttons.show_zero_days"), callback_data=f"act:stats_raw:{days}")
        if remove_zeros
        else InlineKeyboardButton(t(lg, "buttons.hide_zero_days"), callback_data=f"act:stats:{days}")
    )
    return _view_keyboard(lg, "daily", [[toggle_btn]])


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
    lang = _active_lang(update)
    if update.callback_query:
        await update.callback_query.answer(t(lang, "toast.access_denied"), show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text("⛔ " + t(lang, "errors.private_bot"))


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


def _cache_view(context: ContextTypes.DEFAULT_TYPE, view: str, data: dict[str, Any] | None = None) -> None:
    context.user_data["last_view"] = {"view": view, "data": data or {}}


def _render_cached_view(
    view: str,
    data: dict[str, Any],
    lang: str,
) -> tuple[str, InlineKeyboardMarkup]:
    lg = normalize_lang(lang)
    if view == "guide":
        return format_guide(lg), _view_keyboard(lg, "guide")
    if view == "help":
        return format_help(lg), _view_keyboard(lg, "help")
    if view == "summary" and data.get("snapshot"):
        return format_executive_summary(data["snapshot"], lg), _view_keyboard(lg, "summary")
    if view == "account" and data.get("snapshot"):
        return format_account_details(data["snapshot"], lg), _view_keyboard(lg, "account")
    if view == "ads" and "ads" in data:
        return (
            format_ads_list(data["ads"], currency=data.get("currency", ""), lang=lg),
            _ads_keyboard(data["ads"], lg),
        )
    if view == "ad_detail" and data.get("ad"):
        return (
            format_ad_detail(data["ad"], data.get("daily", []), data.get("txs", []), lang=lg),
            _view_keyboard(lg, "ad_detail"),
        )
    if view == "daily" and "rows" in data:
        days = int(data.get("days", 14))
        remove_zeros = bool(data.get("remove_zeros", True))
        return (
            format_daily_stats(
                data["rows"],
                currency=data.get("currency", ""),
                days_label=days,
                remove_zeros=remove_zeros,
                lang=lg,
            ),
            _daily_keyboard(days, remove_zeros, lg),
        )
    if view == "monthly" and "rows" in data:
        return (
            format_monthly_reports(data["rows"], currency=data.get("currency", ""), lang=lg),
            _view_keyboard(lg, "monthly"),
        )
    if view == "transactions" and "txs" in data:
        return (
            format_transactions_summary(data["txs"], currency=data.get("currency", ""), lang=lg),
            _view_keyboard(lg, "transactions"),
        )
    return format_welcome(lg), _main_menu_keyboard(lg)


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


async def _edit_or_send_html(
    update: Update,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    query = update.callback_query
    chunks = chunk_html(text)
    if query and len(chunks) == 1:
        try:
            await query.edit_message_text(
                text=chunks[0],
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=reply_markup,
            )
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            logger.debug("edit_message_text fallback: %s", exc)
    await _send_html(update, text, reply_markup=reply_markup)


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


async def _show_error(status_msg: Any, lang: str, key: str, code: str | None = None, **kwargs: Any) -> None:
    body = t(lang, key, **kwargs)
    if code:
        body += "\n" + t(lang, "errors.api_code_line", code=esc(code))
    await status_msg.edit_text(body, parse_mode=ParseMode.HTML)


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
    lang = _active_lang(update)
    mode_label = t(lang, "loading.mode_clean" if remove_zeros else "loading.mode_raw")
    extra_5m = t(lang, "loading.extra_5m") if include_5min else ""
    status_msg = await chat.send_message(
        t(
            lang,
            "loading.collecting_report",
            mode=mode_label,
            days=fmt_int(days, lang),
            extra_5m=extra_5m,
        )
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
            _cache_view(context, "summary", {"snapshot": snapshot})
            await _send_html(
                update,
                format_executive_summary(snapshot, lang=lang),
                reply_markup=_view_keyboard(lang, "summary"),
            )

        if send_zip:
            await chat.send_action(ChatAction.UPLOAD_DOCUMENT)
            filename, zip_bytes = build_export_zip(snapshot, lang=lang)
            meta = snapshot.get("meta") or {}
            removed = (meta.get("removed_zero_rows") or {}).get("total_removed", 0)
            mode_note = (
                t(lang, "captions.zip_clean", removed=fmt_int(removed, lang))
                if remove_zeros
                else t(lang, "captions.zip_raw")
            )
            caption = "\n".join(
                [
                    t(lang, "captions.zip_title"),
                    mode_note,
                    t(
                        lang,
                        "captions.zip_counts",
                        ads=fmt_int(len(snapshot.get("ads") or []), lang),
                        daily=fmt_int(len(snapshot.get("ad_daily_stats") or []), lang),
                        monthly=fmt_int(len(snapshot.get("monthly_reports") or []), lang),
                    ),
                    t(
                        lang,
                        "captions.zip_txs",
                        acct_txs=fmt_int(len(snapshot.get("account_transactions") or []), lang),
                        ad_txs=fmt_int(len(snapshot.get("ad_transactions") or []), lang),
                    ),
                    t(
                        lang,
                        "captions.zip_contents",
                        extra_5m=t(lang, "captions.zip_extra_5m") if include_5min else "",
                    ),
                    t(
                        lang,
                        "captions.zip_footer",
                        sec=fmt_num(meta.get("fetch_duration_sec", 0), 2, lang=lang),
                        kb=fmt_num(len(zip_bytes) / 1024, 1, lang=lang),
                    ),
                ]
            )
            await _send_document(update, filename, zip_bytes, caption)
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error during report: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error generating full report")
        await _show_error(status_msg, lang, "errors.report_failed")


async def _run_json_export(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    days: int = 90,
    remove_zeros: bool = True,
) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    mode_label = t(lang, "loading.mode_clean" if remove_zeros else "loading.mode_raw")
    status_msg = await chat.send_message(
        t(lang, "loading.fetching_json", mode=mode_label, days=fmt_int(days, lang))
    )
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
        caption = (
            t(
                lang,
                "captions.json_clean",
                days=fmt_int(days, lang),
                removed=fmt_int(removed, lang),
                kb=fmt_num(len(data) / 1024, 1, lang=lang),
            )
            if remove_zeros
            else t(
                lang,
                "captions.json_raw",
                days=fmt_int(days, lang),
                kb=fmt_num(len(data) / 1024, 1, lang=lang),
            )
        )
        await _send_document(update, filename, data, caption)
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error during JSON export: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error generating JSON export")
        await _show_error(status_msg, lang, "errors.json_failed")


async def _run_csv_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.fetching_csv"))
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
            t(lang, "captions.csv_overview", count=fmt_int(len(ads), lang)),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error during CSV export: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error generating CSV export")
        await _show_error(status_msg, lang, "errors.csv_failed")


async def _run_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.checking_account"))
    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(client=client, days=7, include_5min=False, include_reference_lists=True)
        await status_msg.delete()
        _cache_view(context, "account", {"snapshot": snapshot})
        await _send_html(
            update,
            format_account_details(snapshot, lang=lang),
            reply_markup=_view_keyboard(lang, "account"),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error during account check: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching account details")
        await _show_error(status_msg, lang, "errors.account_failed")


async def _run_ads(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.fetching_ads"))
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        ads_raw = await client.get_all_ads(return_target=True, enrich_by_id=True)
        ads = [enrich_ad(a) for a in ads_raw]
        ads.sort(key=lambda a: float(a.get("spent_budget") or 0.0), reverse=True)
        currency = str(acct.get("currency") or "")
        await status_msg.delete()
        _cache_view(context, "ads", {"ads": ads, "currency": currency})
        await _send_html(
            update,
            format_ads_list(ads, currency=currency, lang=lang),
            reply_markup=_ads_keyboard(ads, lang),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error during ads fetch: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching ads")
        await _show_error(status_msg, lang, "errors.ads_failed")


async def _run_single_ad(update: Update, context: ContextTypes.DEFAULT_TYPE, ad_id: int) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.loading_ad", ad_id=fmt_int(ad_id, lang)))
    try:
        client = _get_client(context)
        ad_raw = await client.get_ad_by_id(ad_id, return_target=True)
        if not ad_raw:
            await _show_error(status_msg, lang, "errors.ad_not_found", ad_id=fmt_int(ad_id, lang))
            return
        ad = enrich_ad(ad_raw)
        now_ts = int(time.time())
        daily_raw = await client.get_ad_stats(ad_id, now_ts - 30 * 86400, now_ts, interval=86400)
        txs_raw = await client.get_all_ad_transactions(ad_id)
        daily = [enrich_stat_row(r) for r in daily_raw]
        txs = [
            {
                **t_row,
                "peer_type": (t_row.get("peer") or {}).get("type", ""),
                "peer_views": (t_row.get("peer") or {}).get("views", ""),
            }
            for t_row in txs_raw
        ]
        await status_msg.delete()
        _cache_view(context, "ad_detail", {"ad": ad, "daily": daily, "txs": txs})
        await _send_html(
            update,
            format_ad_detail(ad, daily, txs, lang=lang),
            reply_markup=_view_keyboard(lang, "ad_detail"),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error fetching ad %s: %s", ad_id, exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching single ad %s", ad_id)
        await _show_error(status_msg, lang, "errors.ad_failed", ad_id=fmt_int(ad_id, lang))


async def _run_daily_stats(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    days: int = 14,
    remove_zeros: bool = True,
) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.fetching_daily", days=fmt_int(days, lang)))
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        now_ts = int(time.time())
        raw = await client.get_account_stats(now_ts - days * 86400, now_ts, interval=86400)
        rows = [enrich_stat_row(r) for r in raw]
        currency = str(acct.get("currency") or "")
        await status_msg.delete()
        _cache_view(
            context,
            "daily",
            {"rows": rows, "currency": currency, "days": days, "remove_zeros": remove_zeros},
        )
        await _send_html(
            update,
            format_daily_stats(
                rows,
                currency=currency,
                days_label=days,
                remove_zeros=remove_zeros,
                lang=lang,
            ),
            reply_markup=_daily_keyboard(days, remove_zeros, lang),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error fetching daily stats: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching daily stats")
        await _show_error(status_msg, lang, "errors.stats_failed")


async def _run_monthly(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.fetching_monthly"))
    try:
        client = _get_client(context)
        snapshot = await collect_full_snapshot(client=client, days=7, include_5min=False, include_reference_lists=False)
        await status_msg.delete()
        cur = str((snapshot.get("account") or {}).get("currency") or "")
        rows = snapshot.get("monthly_reports") or []
        _cache_view(context, "monthly", {"rows": rows, "currency": cur})
        await _send_html(
            update,
            format_monthly_reports(rows, currency=cur, lang=lang),
            reply_markup=_view_keyboard(lang, "monthly"),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error fetching monthly reports: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching monthly reports")
        await _show_error(status_msg, lang, "errors.monthly_failed")


async def _run_transactions(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat:
        return
    lang = _active_lang(update)
    status_msg = await chat.send_message(t(lang, "loading.fetching_tx"))
    try:
        client = _get_client(context)
        acct = await client.get_current_account()
        txs_raw = await client.get_all_account_transactions()
        txs = [
            {
                **t_row,
                "peer_type": (t_row.get("peer") or {}).get("type", ""),
                "peer_ad_title": (t_row.get("peer") or {}).get("ad_title", ""),
            }
            for t_row in txs_raw
        ]
        currency = str(acct.get("currency") or "")
        await status_msg.delete()
        _cache_view(context, "transactions", {"txs": txs, "currency": currency})
        await _send_html(
            update,
            format_transactions_summary(txs, currency=currency, lang=lang),
            reply_markup=_view_keyboard(lang, "transactions"),
        )
    except TelegramAdsAPIError as exc:
        logger.warning("Telegram Ads API error fetching transactions: %s", exc)
        await _show_error(status_msg, lang, "errors.api_error", code=exc.code)
    except Exception:
        logger.exception("Error fetching transactions")
        await _show_error(status_msg, lang, "errors.tx_failed")


# ── Command Handlers ─────────────────────────────────────────────────────────


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    lang = _active_lang(update)
    _cache_view(context, "menu")
    await _send_html(update, format_welcome(lang), reply_markup=_main_menu_keyboard(lang))


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    lang = _active_lang(update)
    _cache_view(context, "help")
    await _send_html(update, format_help(lang), reply_markup=_view_keyboard(lang, "help"))


async def cmd_guide(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    lang = _active_lang(update)
    _cache_view(context, "guide")
    await _send_html(update, format_guide(lang), reply_markup=_view_keyboard(lang, "guide"))


async def cmd_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    user = update.effective_user
    current = get_user_lang(user.id if user else None)
    arg = context.args[0].strip().lower() if context.args else ""
    target = arg if arg in {"en", "fa"} else _other_lang(current)
    if user:
        set_user_lang(user.id, target)
    _cache_view(context, "menu")
    text = f"✅ <b>{esc(t(target, 'toast.lang_switched'))}</b>\n\n{format_welcome(target)}"
    await _send_html(update, text, reply_markup=_main_menu_keyboard(target))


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
    lang = _active_lang(update)
    if not context.args or not context.args[0].isdigit():
        await _send_html(update, t(lang, "errors.ad_usage"))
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

    parts = query.data.split(":")
    if len(parts) < 2 or parts[0] != "act":
        await query.answer()
        return

    action = parts[1]
    arg = parts[2] if len(parts) > 2 else ""

    if action == "lang":
        target = normalize_lang(arg if arg in {"en", "fa"} else _other_lang(_active_lang(update)))
        view = parts[3] if len(parts) > 3 else "menu"
        user = update.effective_user
        if user:
            set_user_lang(user.id, target)
        await query.answer(t(target, "toast.lang_switched"))

        cached = context.user_data.get("last_view") or {}
        cached_data = cached.get("data", {}) if cached.get("view") == view else {}
        text, markup = _render_cached_view(view, cached_data, target)
        await _edit_or_send_html(update, text, reply_markup=markup)
        return

    await query.answer()

    if action == "menu":
        lang = _active_lang(update)
        _cache_view(context, "menu")
        await _edit_or_send_html(update, format_welcome(lang), reply_markup=_main_menu_keyboard(lang))
    elif action == "guide":
        lang = _active_lang(update)
        _cache_view(context, "guide")
        await _edit_or_send_html(update, format_guide(lang), reply_markup=_view_keyboard(lang, "guide"))
    elif action == "report":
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
    elif action == "stats_raw":
        days = int(arg) if arg.isdigit() else 14
        await _run_daily_stats(update, context, days=days, remove_zeros=False)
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
    await app.bot.set_my_commands(_build_commands(DEFAULT_LANG))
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
    app.add_handler(CommandHandler("guide", cmd_guide))
    app.add_handler(CommandHandler("lang", cmd_lang))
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
