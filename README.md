# Telegram Ads Report Bot

A Python Telegram bot that collects **all available read-only data** from the official [Telegram Ads API](https://ads.telegram.org/docs/api) (`https://promoteapi.telegram.org`) and delivers both interactive Telegram summaries and analysis-ready **ZIP bundles** (UTF-8 BOM CSVs, full JSON, and Markdown).

## Features

- **Full API Coverage**
  - Account balances & profile (`getCurrentAccount`, `getAccountInfo`, `getRelatedAccountsList`)
  - All advertisements with full targeting, decoded schedules, and decline reasons (`getAdsList` + `getAdsById`)
  - Account & per-ad daily time-series statistics (`getAccountStats`, `getAdStats` with `interval=86400`)
  - Optional 5-minute intraday statistics (`interval=300`, last 3 days) for hour-of-day analysis
  - Monthly account reports across all active months — including deleted ads (`getAccountReport`)
  - Full paginated account and per-ad financial ledgers (`getAccountTransactionsList`, `getAdTransactionsList`)
  - Custom audiences, Pixel & Pixel events (`getAudiencesList`, `getPixel`, `getPixelEventsList`) when enabled
  - Reference targeting lists (`getTargetLanguagesList`, `getTargetTopicsList`, `getTargetCountriesList`)
- **Automatic Rate-Limit Handling**: Built-in `FLOOD_WAIT_<N>` sleep-and-retry, HTTP 429/5xx backoff, and concurrency throttling.
- **Derived Analytics KPIs**: Automatically computes `CTR`, `Open Rate`, `CVR (Click → Action / Join)`, `Action Rate`, `Effective CPM`, `CPC`, `CPA`, `CPJ`, and `Budget Utilization %`.
- **Excel & BI Ready**: All CSVs are encoded in `UTF-8 with BOM` (`utf-8-sig`) so non-Latin ad titles (e.g. Persian/Arabic/Cyrillic) open cleanly in Excel and Google Sheets.
- **Private Access Control**: Optionally restrict the bot to specific Telegram user IDs via `ALLOWED_USER_IDS`.

## Bot Commands

| Command | Description |
|---|---|
| `/start` | Open interactive inline button menu (Clean & Raw buttons) |
| `/report [days]` | Executive summary + **Clean** ZIP without zero rows/empty cols (default `90` days) |
| `/export [days]` | **Clean** analysis ZIP (`full_report.json`, `summary.md`, pruned CSVs) |
| `/export5m` | **Clean** ZIP including 5-minute intraday stats (last 3 days, no zero rows) |
| `/report_raw [days]` | Executive summary + **Raw** full ZIP keeping all zero rows & reference lists |
| `/export_raw [days]` | **Raw** full ZIP keeping all zero rows & empty columns |
| `/export5m_raw` | **Raw** full ZIP including all 5-minute rows (with zeros) |
| `/json [days]` | **Clean** JSON snapshot (no zero rows) |
| `/json_raw [days]` | **Raw** JSON snapshot (with all zero rows) |
| `/csv` | Download ads overview CSV (Excel-ready UTF-8 BOM) |
| `/account` | Account balances, profile info, and live API endpoint coverage |
| `/ads` | Performance leaderboard for all ads with inspect buttons |
| `/ad <id>` | Deep dive on a single ad (copy, targeting, schedule, KPIs, recent trend, transactions) |
| `/stats [days]` | Active daily performance table (zero days hidden, default `14` days) |
| `/stats_raw [days]` | All daily stats including zero-activity days |
| `/monthly` | Monthly totals across all active months (including deleted ads) |
| `/transactions` | Account financial ledger summary |
| `/help` | Show all commands |

## Setup

1. **Clone & install dependencies**

   ```bash
   git clone https://github.com/emadbagheri96/telegram-ads-report-bot.git
   cd telegram-ads-report-bot
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

2. **Configure environment**

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

   Fill in `.env`:
   - `TELEGRAM_ADS_TOKEN` — API token from `https://ads.telegram.org/account/api`
   - `TELEGRAM_ADS_BOT_TOKEN` — Bot token from `@BotFather`
   - `ALLOWED_USER_IDS` — Optional comma-separated Telegram user IDs allowed to access the bot
   - `TIMEZONE_NAME` — Display timezone (default: `Asia/Tehran`)

3. **Run**

   ```bash
   .venv/bin/python main.py
   ```

## Running with systemd

```ini
[Unit]
Description=Telegram Ads Analytics & Report Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/telegram-ads-report-bot
ExecStart=/opt/telegram-ads-report-bot/.venv/bin/python /opt/telegram-ads-report-bot/main.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
MemoryMax=300M

[Install]
WantedBy=multi-user.target
```
