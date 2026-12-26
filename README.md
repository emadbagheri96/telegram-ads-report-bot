<div align="center">

# Telegram Ads Report Bot
### Complete Read-Only Analytics, Clean/Raw ZIP Exports & Bilingual (EN / FA) Telegram Interface

**🇬🇧 English** | **[🇮🇷 راهنمای فارسی (README.fa.md)](./README.fa.md)**

</div>

---

## Why Does This Exist? (The Gap in Native Telegram Ads Reporting)

If you advertise seriously on [Telegram Ads](https://ads.telegram.org), you quickly hit hard limits in the native web dashboard. This bot exists to bridge six real-world gaps by collecting **every available read-only endpoint** from the official API (`https://promoteapi.telegram.org`) into a private, single-owner Telegram bot:

1. **No Bulk Multi-Table Export for Real Analysis**
   The web dashboard only shows basic counters inside individual cards. It cannot export your ads, targeting rules, daily time series, financial ledgers, and monthly reports together for Excel, Google Sheets, Python/pandas, BI tools, or AI analysis. This bot packages **all of them in one timestamped ZIP** (`full_report.json`, `summary.md`, and Excel-ready `UTF-8 BOM` CSVs).

2. **Deleted Ads Disappear From the Dashboard — Not From the API**
   Once you delete an underperforming or completed ad in the web UI, it vanishes from your normal list—leaving holes in your historical spend and conversion math. By querying `getAccountReport` across every active month alongside `getAccountTransactionsList`, this bot recovers **historical spend, views, clicks, joins, and actions for deleted ads** so your monthly totals stay accurate.

3. **Raw Counters Without Derived Efficiency Metrics or Readable Schedules**
   The API gives raw numbers (`views`, `clicks`, `joins`, `actions`, `spent_budget`) and encodes ad schedules as 7-day 24-bit integer bitmasks (`week_hours_mask`). This bot automatically computes **CTR, Open Rate, CVR (Click → Action / Join), Action Rate, eCPM, CPC, CPA, CPJ, and Budget Utilization %**, unescapes HTML ad copy, flattens targeting rules, and decodes schedules into human-readable hours.

4. **90%–96% of Raw Time-Series Rows Are Empty Zeros (Clean Mode vs. Raw Mode)**
   When you request 90 days of daily stats or 3 days of 5-minute stats from the API, Telegram returns a row for every single interval—even when an ad was paused or hadn't been created yet. On a real account we measured:
   - `account_daily_stats` (90d): **81 of 90 rows (90.0%)** were all zeros.
   - `ad_daily_stats` (90d): **692 of 720 rows (96.1%)** were all zeros.
   - `account_5min_stats` (3d): **641 of 864 rows (74.2%)** were all zeros.
   - `ad_5min_stats` (3d): **6,342 of 6,912 rows (91.8%)** were all zeros.
   - Plus **15 columns** in `ads_overview.csv` were blank across every ad.

   **Clean Mode (default)** computes exact calendar totals (`last_7d`, `last_30d`, `period_total`) *first*, then strips all-zero rows and always-empty columns—shrinking `full_report.json` by ~75%–80% with zero data loss for pivot tables and LLM analysis. **Raw Mode** (`*_raw` commands and the Raw ZIP button) stays one tap away when you need continuous zero-padded dates for rolling averages or gap charts.

5. **5-Minute Intraday Resolution & Automatic Rate-Limit Handling**
   Daily aggregates hide *when* your audience actually clicks and converts. `/export5m` fetches the last 3 days at 5-minute resolution (`interval=300`) so you can tune `week_hours_mask` schedules. Built-in `FLOOD_WAIT_<N>` sleep-and-retry, HTTP 429/5xx backoff, and concurrency limits prevent dropped ads.

6. **100% Read-Only, Self-Hosted Privacy & Instant EN / FA Translation**
   This bot runs on your own VPS, locks access to `ALLOWED_USER_IDS`, **never modifies ads or budgets**, and lets you toggle the entire interface—buttons, reports, guide, and exported `summary.md`—between **English and فارسی** in one tap (with your preference persisted across restarts).

### At a Glance: Native Web UI vs. This Bot

| Capability | Native `ads.telegram.org` UI | This Bot |
| --- | --- | --- |
| Multi-table export (CSV + JSON + Markdown ZIP) | No | **Yes** (`UTF-8 BOM` for Excel/Sheets) |
| Historical data for **deleted ads** | Hidden after deletion | **Yes** (recovered via `getAccountReport`) |
| Derived KPIs (`CTR`, `CVR`, `eCPM`, `CPC`, `CPA`, `CPJ`) | Manual calculation | **Automatic** on ads, daily, monthly & totals |
| Remove 90%–96% zero-row padding on demand | N/A | **Yes** (Clean default + Raw toggle) |
| 5-minute intraday stats (`interval=300`) | Limited view | **Yes** (`/export5m` & `/export5m_raw`) |
| Decoded targeting, clean copy & 7×24 schedules | Spread across edit pages | **Yes** (flattened columns in CSV & `/ad <id>`) |
| Bilingual **English / فارسی** with one-tap toggle | English only | **Yes** (in-place translation, saved per user) |
| Read-only, single-owner self-hosted privacy | Browser session | **Yes** (`ALLOWED_USER_IDS` + `.env` `chmod 600`) |

---

## Inside the ZIP Bundle

| File | Contents |
| --- | --- |
| `summary.md` | Executive overview rendered in your active language (EN or RTL Persian) |
| `full_report.json` | Complete structured raw + enriched snapshot, metadata & API coverage |
| `ads_overview.csv` | Every ad with copy, targeting, decoded schedule, budgets & KPIs |
| `account_daily_stats.csv` | Account-wide daily time series with KPIs |
| `ad_daily_stats.csv` | Per-ad daily time series with KPIs |
| `account_5min_stats.csv` | Account 5-minute intraday series (included with `/export5m`) |
| `ad_5min_stats.csv` | Per-ad 5-minute intraday series (included with `/export5m`) |
| `monthly_reports.csv` | Monthly per-ad totals including deleted ads |
| `account_transactions.csv` | Full paginated account financial ledger |
| `ad_transactions.csv` | Full paginated per-ad financial ledger |
| `audiences.csv`, `pixel_events.csv`, `related_accounts.csv` | Automatically included when enabled on your account |

*(All CSVs use `UTF-8 with BOM` encoding so Persian, Arabic, Cyrillic, and other non-Latin titles open cleanly in Microsoft Excel. CSV column headers remain in English for pandas/BI compatibility.)*

## KPI Formulas

| Metric | Formula |
| --- | --- |
| `CTR (%)` | `(clicks / views) × 100` |
| `Open Rate (%)` | `(opens / views) × 100` |
| `CVR Click→Action (%)` | `(actions / clicks) × 100` |
| `CVR Click→Join (%)` | `(joins / clicks) × 100` |
| `Action Rate (%)` | `(actions / views) × 100` |
| `Effective CPM (eCPM)` | `(spent_budget / views) × 1000` |
| `CPC` | `spent_budget / clicks` |
| `CPA` | `spent_budget / actions` |
| `CPJ` | `spent_budget / joins` |
| `Budget Utilization (%)` | `(spent_budget / (spent_budget + remaining_budget)) × 100` |

---

## Bot Commands

| Command | Description |
| --- | --- |
| `/start` | Open interactive inline button menu (Clean, Raw, Guide & Translate) |
| `/guide` | In-bot guide explaining why the bot exists, Clean vs. Raw, ZIP files & KPIs |
| `/lang [en\|fa]` | Switch bot language between English and فارسی (saved per user) |
| `/report [days]` | Executive summary + **Clean** ZIP without zero rows/empty cols (default `90` days) |
| `/export [days]` | **Clean** analysis ZIP (`full_report.json`, `summary.md`, pruned CSVs) |
| `/export5m` | **Clean** ZIP including 5-minute intraday stats (last 3 days, no zero rows) |
| `/report_raw [days]` | Executive summary + **Raw** full ZIP keeping all zero rows & reference lists |
| `/export_raw [days]` | **Raw** full ZIP keeping all zero rows & empty columns |
| `/export5m_raw` | **Raw** full ZIP including all 5-minute rows (with zeros) |
| `/json [days]` | **Clean** JSON snapshot (no zero rows) |
| `/json_raw [days]` | **Raw** JSON snapshot (with all zero rows) |
| `/csv` | Download ads overview CSV (Excel-ready `UTF-8 BOM`) |
| `/account` | Account balances, profile info, and live API endpoint coverage |
| `/ads` | Performance leaderboard for all ads with inspect buttons |
| `/ad <id>` | Deep dive on a single ad (copy, targeting, schedule, KPIs, recent trend, transactions) |
| `/stats [days]` | Active daily performance table (zero days hidden, default `14` days) |
| `/stats_raw [days]` | All daily stats including zero-activity days |
| `/monthly` | Monthly totals across all active months (including deleted ads) |
| `/transactions` | Account financial ledger summary |
| `/help` | Show all commands |

---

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

   | Variable | Description |
   | --- | --- |
   | `TELEGRAM_ADS_TOKEN` | Read-only API token from `https://ads.telegram.org/account/api` |
   | `TELEGRAM_ADS_BOT_TOKEN` | Bot token from `@BotFather` |
   | `ALLOWED_USER_IDS` | Optional comma-separated Telegram user IDs allowed to use the bot |
   | `TIMEZONE_NAME` | Display timezone (default: `Asia/Tehran`) |
   | `DEFAULT_LANG` | Initial UI language for new users: `en` or `fa` (default: `en`) |
   | `ADS_API_BASE_URL` | Optional override (default: `https://promoteapi.telegram.org`) |

3. **Run**

   ```bash
   .venv/bin/python main.py
   ```

> **Bot Naming Safety Tip:** When creating the bot in `@BotFather`, avoid starting the display name with `"Telegram"` or putting `"telegram_ads"` inside the username. Automated anti-impersonation sweeps on Telegram frequently flag newly created bots that look like official Telegram Ads support bots, especially if they send `.zip` attachments. Use a neutral personal name instead (for example, `My Metrics Helper`).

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

---

## Contributing & Persian Copy Checks

All Persian strings live in [`locales/fa.json`](./locales/fa.json) and follow the glossary and rules in [`ux-writing-fa.json`](./ux-writing-fa.json) (consistent formal «شما», ZWNJ/نیم‌فاصله, Persian `ی`/`ک`, Persian digits `۰–۹` in prose, calm actionable errors, and concise verb+object buttons).
