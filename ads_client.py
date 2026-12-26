"""Async client for the official Telegram Ads API (https://promoteapi.telegram.org)."""

from __future__ import annotations

import asyncio
import logging
import random
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
FLOOD_WAIT_RE = re.compile(r"FLOOD_WAIT_(\d+)", re.IGNORECASE)


class TelegramAdsAPIError(Exception):
    """Raised when the Telegram Ads API returns an error response."""

    def __init__(
        self,
        method: str,
        code: str,
        description: str | None = None,
        http_status: int | None = None,
    ) -> None:
        self.method = method
        self.code = code
        self.description = description
        self.http_status = http_status
        msg = f"{method} failed: {code}"
        if description:
            msg += f" ({description})"
        super().__init__(msg)


class TelegramAdsClient:
    """Read-only async client for https://promoteapi.telegram.org."""

    def __init__(
        self,
        token: str,
        base_url: str = "https://promoteapi.telegram.org",
        timeout: float = 30.0,
        max_retries: int = 5,
        max_concurrent: int = 2,
    ) -> None:
        if not token:
            raise ValueError("TELEGRAM_ADS_TOKEN is required.")
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max_retries
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "telegram-ads-report-bot/1.0",
            },
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> TelegramAdsClient:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """Invoke a read-only Telegram Ads API method with retries and FLOOD_WAIT handling."""
        url = f"{self._base_url}/{method}"
        payload = {k: v for k, v in (params or {}).items() if v is not None}

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with self._semaphore:
                    resp = await self._client.post(url, json=payload)

                try:
                    data = resp.json()
                except Exception:
                    data = None

                # Check for Telegram FLOOD_WAIT_<N> error in JSON payload (can come with HTTP 200 or 429)
                if isinstance(data, dict) and data.get("ok") is False:
                    code = str(data.get("error") or data.get("error_code") or "")
                    fw = FLOOD_WAIT_RE.search(code)
                    if fw and attempt < self._max_retries:
                        wait_s = min(int(fw.group(1)) + 0.5, 60.0)
                        logger.info("FLOOD_WAIT on %s (attempt %s): sleeping %.1fs", method, attempt + 1, wait_s)
                        await asyncio.sleep(wait_s)
                        continue

                if resp.status_code in RETRYABLE_STATUS_CODES and attempt < self._max_retries:
                    retry_after = resp.headers.get("retry-after")
                    delay = self._compute_delay(attempt, retry_after)
                    logger.warning(
                        "Retryable HTTP %s on %s (attempt %s), sleeping %.2fs",
                        resp.status_code,
                        method,
                        attempt + 1,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue

                if data is None:
                    raise TelegramAdsAPIError(
                        method=method,
                        code=f"HTTP_{resp.status_code}",
                        description=resp.text[:300],
                        http_status=resp.status_code,
                    )

                if not resp.is_success or (isinstance(data, dict) and data.get("ok") is False):
                    code = str(data.get("error") or data.get("error_code") or f"HTTP_{resp.status_code}")
                    desc = data.get("description") or data.get("message")
                    raise TelegramAdsAPIError(
                        method=method,
                        code=code,
                        description=str(desc) if desc else None,
                        http_status=resp.status_code,
                    )

                if isinstance(data, dict) and "result" in data:
                    return data["result"]
                return data

            except TelegramAdsAPIError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    delay = self._compute_delay(attempt)
                    logger.warning(
                        "Network error on %s (attempt %s): %s; retrying in %.2fs",
                        method,
                        attempt + 1,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise TelegramAdsAPIError(
                    method=method,
                    code="NETWORK_ERROR",
                    description=str(exc),
                ) from exc

        raise TelegramAdsAPIError(
            method=method,
            code="UNKNOWN_ERROR",
            description=str(last_exc) if last_exc else "Request failed",
        )

    @staticmethod
    def _compute_delay(attempt: int, retry_after: str | None = None) -> float:
        if retry_after:
            try:
                return max(0.2, min(float(retry_after), 30.0))
            except ValueError:
                pass
        ceiling = min(0.5 * (2**attempt), 8.0)
        return ceiling * (0.5 + random.random() * 0.5)

    # ── Account endpoints ────────────────────────────────────────────────────

    async def get_current_account(self) -> dict[str, Any]:
        return await self.call("getCurrentAccount")

    async def get_account_info(self, account_id: str | None = None) -> dict[str, Any]:
        return await self.call("getAccountInfo", {"account_id": account_id})

    async def get_related_accounts_list(self) -> dict[str, Any]:
        return await self.call("getRelatedAccountsList")

    async def get_accounts_by_id(self, account_ids: list[str]) -> list[dict[str, Any]]:
        if not account_ids:
            return []
        return await self.call("getAccountsById", {"account_ids": account_ids})

    async def get_all_account_transactions(
        self,
        account_id: str | None = None,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        offset: Any = None
        for _ in range(max_pages):
            res = await self.call(
                "getAccountTransactionsList",
                {"account_id": account_id, "offset": offset, "limit": 100},
            )
            batch = res.get("transactions") or []
            items.extend(batch)
            next_offset = res.get("next_offset")
            if next_offset is None or next_offset == "" or not batch:
                break
            offset = next_offset
        return items

    async def get_account_stats(
        self,
        from_time: int,
        to_time: int,
        interval: int = 86400,
        account_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch account stats, auto-chunking if period > 1000 * interval."""
        return await self._fetch_chunked_stats(
            method="getAccountStats",
            base_params={"account_id": account_id},
            from_time=from_time,
            to_time=to_time,
            interval=interval,
        )

    async def get_account_report(
        self,
        year: int,
        month: int,
        account_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return await self.call(
            "getAccountReport",
            {"account_id": account_id, "year": year, "month": month},
        )

    # ── Advertisement endpoints ──────────────────────────────────────────────

    async def get_all_ads(
        self,
        account_id: str | None = None,
        return_target: bool = True,
        enrich_by_id: bool = True,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        ads: list[dict[str, Any]] = []
        offset: Any = None
        for _ in range(max_pages):
            res = await self.call(
                "getAdsList",
                {
                    "account_id": account_id,
                    "offset": offset,
                    "limit": 100,
                    "return_target": return_target,
                },
            )
            batch = res.get("ads") or []
            ads.extend(batch)
            next_offset = res.get("next_offset")
            if not next_offset or not batch:
                break
            offset = next_offset

        if enrich_by_id and ads:
            by_id_map: dict[int, dict[str, Any]] = {}
            ad_ids = [a["ad_id"] for a in ads if "ad_id" in a]
            for i in range(0, len(ad_ids), 100):
                chunk = ad_ids[i : i + 100]
                try:
                    detailed = await self.call(
                        "getAdsById",
                        {
                            "account_id": account_id,
                            "ad_ids": chunk,
                            "return_target": return_target,
                        },
                    )
                    if isinstance(detailed, list):
                        for item in detailed:
                            if isinstance(item, dict) and "ad_id" in item:
                                by_id_map[item["ad_id"]] = item
                except TelegramAdsAPIError as exc:
                    logger.warning("getAdsById enrichment failed: %s", exc)

            merged: list[dict[str, Any]] = []
            for ad in ads:
                ad_id = ad.get("ad_id")
                if ad_id in by_id_map:
                    combined = dict(ad)
                    combined.update(by_id_map[ad_id])
                    merged.append(combined)
                else:
                    merged.append(ad)
            ads = merged

        return ads

    async def get_ad_by_id(
        self,
        ad_id: int,
        account_id: str | None = None,
        return_target: bool = True,
    ) -> dict[str, Any] | None:
        res = await self.call(
            "getAdsById",
            {"account_id": account_id, "ad_ids": [ad_id], "return_target": return_target},
        )
        if isinstance(res, list) and res:
            return res[0]
        return None

    async def get_ad_stats(
        self,
        ad_id: int,
        from_time: int,
        to_time: int,
        interval: int = 86400,
        account_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return await self._fetch_chunked_stats(
            method="getAdStats",
            base_params={"account_id": account_id, "ad_id": ad_id},
            from_time=from_time,
            to_time=to_time,
            interval=interval,
        )

    async def get_all_ad_transactions(
        self,
        ad_id: int,
        account_id: str | None = None,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        offset: Any = None
        for _ in range(max_pages):
            res = await self.call(
                "getAdTransactionsList",
                {"account_id": account_id, "ad_id": ad_id, "offset": offset, "limit": 100},
            )
            batch = res.get("transactions") or []
            items.extend(batch)
            next_offset = res.get("next_offset")
            if next_offset is None or next_offset == "" or not batch:
                break
            offset = next_offset
        return items

    # ── Audiences & Pixel endpoints ──────────────────────────────────────────

    async def get_audiences_list(self, account_id: str | None = None) -> dict[str, Any]:
        return await self.call("getAudiencesList", {"account_id": account_id})

    async def get_pixel(self, account_id: str | None = None) -> dict[str, Any]:
        return await self.call("getPixel", {"account_id": account_id})

    async def get_pixel_events_list(self, account_id: str | None = None) -> dict[str, Any]:
        return await self.call("getPixelEventsList", {"account_id": account_id})

    # ── Targeting reference endpoints ────────────────────────────────────────

    async def get_target_languages_list(self) -> list[dict[str, Any]]:
        return await self.call("getTargetLanguagesList")

    async def get_target_topics_list(self) -> list[dict[str, Any]]:
        return await self.call("getTargetTopicsList")

    async def get_target_countries_list(self) -> list[dict[str, Any]]:
        return await self.call("getTargetCountriesList")

    async def get_target_locations_by_id(self, location_ids: list[int]) -> list[dict[str, Any]]:
        if not location_ids:
            return []
        return await self.call("getTargetLocationsById", {"location_ids": location_ids})

    # ── Internal helpers ─────────────────────────────────────────────────────

    async def _fetch_chunked_stats(
        self,
        method: str,
        base_params: dict[str, Any],
        from_time: int,
        to_time: int,
        interval: int,
    ) -> list[dict[str, Any]]:
        """Telegram Ads API allows at most 1000 * interval per request."""
        max_span = 990 * interval
        if to_time <= from_time:
            return []

        results: list[dict[str, Any]] = []
        seen_from: set[int] = set()
        cursor = from_time
        while cursor < to_time:
            chunk_end = min(cursor + max_span, to_time)
            params = dict(base_params)
            params.update({"from_time": cursor, "to_time": chunk_end, "interval": interval})
            batch = await self.call(method, params)
            if isinstance(batch, list):
                for row in batch:
                    ft = row.get("from_time")
                    if ft not in seen_from:
                        seen_from.add(ft)
                        results.append(row)
            cursor = chunk_end

        results.sort(key=lambda x: x.get("from_time", 0))
        return results
