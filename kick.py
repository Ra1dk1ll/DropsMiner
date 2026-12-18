"""
Kick.com drops mining support.

Kick sits behind Cloudflare bot protection, which rejects the TLS fingerprint of most HTTP
libraries (including aiohttp). Because of this, all Kick traffic goes through `curl_cffi`,
which impersonates a real Chrome browser on the TLS/HTTP2 level.

How mining works on Kick:
• Drop campaigns and the account's progress are read from the `web.kick.com` drops API.
• Watch time is accrued by keeping a "viewer" websocket connection open to the channel,
  periodically sending a channel handshake, a ping, and a "watch livestream" tracking event.
  No video is ever downloaded.
• Rewards that reach 100% progress are claimed automatically.
"""

from __future__ import annotations

import re
import json
import asyncio
import logging
from time import time
from contextlib import suppress
from urllib.parse import unquote
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, NoReturn, TYPE_CHECKING

from translate import _
from utils import ExponentialBackoff
from exceptions import MinerException
from constants import KICK_COOKIES_PATH, PriorityMode, MAX_INT

if TYPE_CHECKING:
    from curl_cffi.requests import AsyncSession, AsyncWebSocket, Response

    from twitch import Twitch
    from gui import KickTab
    from settings import Settings
    from constants import JsonType


logger = logging.getLogger("TwitchDrops")
kick_logger = logging.getLogger("TwitchDrops.kick")

KICK_URL = "https://kick.com"
KICK_WEB_URL = "https://web.kick.com"
KICK_WS_TOKEN_URL = "https://websockets.kick.com/viewer/v1/token"
KICK_WS_CONNECT_URL = "wss://websockets.kick.com/viewer/v1/connect"
KICK_FILES_URL = "https://ext.cdn.kick.com/"
# A static, public client token that Kick's own website sends when requesting a viewer token.
KICK_CLIENT_TOKEN = "e1393935a959b4020a4491574f6490129f678acdaa92760471263db43487f823"
# The browser that curl_cffi impersonates on the TLS and HTTP/2 level
IMPERSONATE = "chrome"
# Timings
WS_HANDSHAKE_INTERVAL = 12  # seconds, alternates between a channel handshake and a ping
WS_EVENT_INTERVAL = 60  # seconds, "watching livestream" tracking event
WS_MAX_FAILURES = 6  # consecutive websocket failures before giving up on a channel
PROGRESS_INTERVAL = 60  # seconds between progress checks while watching
LIVE_CHECK_INTERVAL = 120  # seconds between channel status checks while watching
REEVALUATE_INTERVAL = 30 * 60  # seconds, re-fetch campaigns and re-pick the channel
IDLE_INTERVAL = 15 * 60  # seconds, how long to wait before checking again when idle
STALL_TIMEOUT = 20 * 60  # seconds without any progress before switching the channel
BAD_CHANNEL_COOLDOWN = timedelta(hours=1)
MAX_CHANNEL_CANDIDATES = 24
# status codes Kick answers with for a missing or invalid session
AUTH_ERRORS = (401, 403, 419)
# category slugs that channels don't stream under, but which campaigns can use
SPECIAL_CATEGORIES = {"special-events"}


class KickException(MinerException):
    """
    Raised for Kick-related errors.
    """


class KickAuthError(KickException):
    """
    Raised when the stored Kick session is invalid or missing.
    """


class KickBlocked(KickException):
    """
    Raised when Cloudflare blocks the request.
    """


def _parse_time(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    value = value.strip().replace(' ', 'T')
    if value.endswith(('Z', 'z')):
        value = value[:-1] + "+00:00"
    # normalize the fractional part to 6 digits, which is what fromisoformat expects in 3.10
    match = re.match(r'^(.+T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(.*)$', value)
    if match is not None:
        base, fraction, rest = match.groups()
        value = base + (f".{fraction[:6].ljust(6, '0')}" if fraction else '') + rest
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def _get(data: Any, *keys: str, default: Any = None) -> Any:
    """
    Return the first non-empty value under any of the given keys.
    Kick's API is undocumented and its field names drift, so we stay tolerant.
    """
    if not isinstance(data, dict):
        return default
    for key in keys:
        value = data.get(key)
        if value is not None and value != '':
            return value
    return default


def _get_list(data: Any, *keys: str) -> list[JsonType]:
    value = _get(data, *keys, default=[])
    if isinstance(value, dict):
        # sometimes it's wrapped one level deeper: {"data": {"campaigns": [...]}}
        for key in keys:
            if isinstance(value.get(key), list):
                value = value[key]
                break
        else:
            return []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _absolute_image(url: Any) -> str:
    if not url or not isinstance(url, str):
        return ''
    if url.startswith(("http://", "https://")):
        return url
    return KICK_FILES_URL + url.lstrip('/')


def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip().casefold()


class KickGame:
    """
    A Kick category (game).
    """
    def __init__(
        self, *, id: Any = None, name: str = '', slug: str = '', image_url: str = ''
    ) -> None:
        self.id: int | None = _as_int(id, 0) or None
        self.name: str = name or slug or "Unknown"
        self.slug: str = slug
        self.image_url: str = image_url

    @classmethod
    def from_api(cls, data: Any) -> KickGame:
        if isinstance(data, str):
            return cls(name=data)
        if not isinstance(data, dict):
            return cls()
        return cls(
            id=_get(data, "id", "category_id"),
            name=_get(data, "name", "title", default=''),
            slug=_get(data, "slug", default=''),
            image_url=_absolute_image(
                _get(data, "image_url", "imageUrl", "banner", "thumbnail", "thumbnail_url")
            ),
        )

    def is_special(self) -> bool:
        """
        Special categories (like "Special Events") are never streamed under directly.
        Campaigns using them are tied to specific channels, whatever they're streaming.
        """
        return (self.slug or _norm(self.name).replace(' ', '-')) in SPECIAL_CATEGORIES

    def matches(self, other: KickGame | None) -> bool:
        if other is None:
            return False
        if self.id is not None and other.id is not None:
            return self.id == other.id
        if self.slug and other.slug:
            return self.slug.casefold() == other.slug.casefold()
        return _norm(self.name) == _norm(other.name)

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"KickGame({self.id}, {self.name})"


class KickChannel:
    """
    A Kick channel, as returned by the `/api/v2/channels/<slug>` endpoint.
    """
    def __init__(
        self,
        slug: str,
        *,
        id: int | None = None,
        name: str = '',
        livestream_id: int | None = None,
        viewers: int = 0,
        category: KickGame | None = None,
        title: str = '',
    ) -> None:
        self.slug: str = slug
        self.id: int | None = id
        self.name: str = name or slug
        self.livestream_id: int | None = livestream_id
        self.viewers: int = viewers
        self.category: KickGame | None = category
        self.title: str = title

    @classmethod
    def from_api(cls, slug: str, data: JsonType) -> KickChannel:
        user = data.get("user") or {}
        livestream = data.get("livestream") or None
        livestream_id: int | None = None
        viewers = 0
        category: KickGame | None = None
        title = ''
        if isinstance(livestream, dict) and livestream.get("is_live", True):
            livestream_id = _as_int(livestream.get("id"), 0) or None
            viewers = _as_int(_get(livestream, "viewer_count", "viewers"), 0)
            title = _get(livestream, "session_title", "title", default='')
            categories = _get_list(livestream, "categories")
            if categories:
                category = KickGame.from_api(categories[0])
            elif isinstance(livestream.get("category"), dict):
                category = KickGame.from_api(livestream["category"])
        return cls(
            _get(data, "slug", default=slug),
            id=_as_int(data.get("id"), 0) or None,
            name=_get(user, "username", default=slug),
            livestream_id=livestream_id,
            viewers=viewers,
            category=category,
            title=title,
        )

    @property
    def live(self) -> bool:
        return self.livestream_id is not None

    @property
    def url(self) -> str:
        return f"{KICK_URL}/{self.slug}"

    def __repr__(self) -> str:
        return f"KickChannel({self.slug}, live={self.live})"


class KickReward:
    def __init__(self, campaign: KickCampaign, data: JsonType) -> None:
        self.campaign: KickCampaign = campaign
        self.id: str = str(_get(data, "id", "reward_id", "rewardId", default=''))
        self.name: str = _get(data, "name", "title", default="Reward")
        self.image_url: str = _absolute_image(_get(data, "image_url", "imageUrl", "image"))
        # "emote" or "badge" for Kick's own rewards, "none" for in-game items
        self.reward_type: str = str(
            _get(data, "in_app_reward_type", "reward_type", "type", default='') or ''
        ).lower()
        self.required_minutes: int = _as_int(
            _get(
                data,
                "required_units",
                "required_minutes",
                "requiredMinutes",
                "required_watch_time",
                "minutes",
            ),
            0,
        )
        self.progress: float = 0.0  # 0.0 - 1.0
        self.claimed: bool = False

    def __repr__(self) -> str:
        return f"KickReward({self.name}, {self.current_minutes}/{self.required_minutes})"

    @property
    def current_minutes(self) -> int:
        if self.claimed:
            return self.required_minutes
        return min(round(self.progress * self.required_minutes), self.required_minutes)

    @property
    def remaining_minutes(self) -> int:
        return max(self.required_minutes - self.current_minutes, 0)

    @property
    def is_badge_or_emote(self) -> bool:
        return self.reward_type in ("emote", "badge")

    @property
    def can_claim(self) -> bool:
        return not self.claimed and self.progress >= 1.0 and bool(self.id)

    @property
    def can_earn(self) -> bool:
        return (
            not self.claimed
            and self.required_minutes > 0
            and self.progress < 1.0
            and self.campaign.active
        )

    def update(self, progress: float, claimed: bool) -> None:
        self.progress = max(0.0, min(progress, 1.0))
        self.claimed = claimed


class KickCampaign:
    def __init__(self, data: JsonType) -> None:
        self.id: str = str(_get(data, "id", "campaign_id", "campaignId", default=''))
        self.name: str = _get(data, "name", "title", default="Campaign")
        self.game: KickGame = KickGame.from_api(_get(data, "category", "game", default={}))
        self.status: str = str(_get(data, "status", "state", default='')).lower()
        now = datetime.now(timezone.utc)
        self.starts_at: datetime = (
            _parse_time(_get(data, "starts_at", "startsAt", "start_at", "start_time")) or now
        )
        self.ends_at: datetime = (
            _parse_time(_get(data, "ends_at", "endsAt", "end_at", "end_time"))
            or now + timedelta(days=365)
        )
        self.connect_url: str = _get(data, "connect_url", "connectUrl", default='')
        self.needs_link: bool = False
        self.channel_slugs: list[str] = []
        for channel_data in _get_list(data, "channels"):
            slug = _get(channel_data, "slug", default='') or _get(
                channel_data.get("user") or {}, "username", default=''
            )
            if slug and slug not in self.channel_slugs:
                self.channel_slugs.append(slug)
        self.rewards: list[KickReward] = [
            KickReward(self, reward_data)
            for reward_data in _get_list(data, "rewards", "benefits", "drops")
        ]

    def __repr__(self) -> str:
        return f"KickCampaign({self.game}, {self.name}, {self.claimed_rewards}/{self.total_rewards})"

    @property
    def active(self) -> bool:
        return (
            self.status not in ("expired", "ended", "cancelled", "canceled")
            and self.starts_at <= datetime.now(timezone.utc) < self.ends_at
        )

    @property
    def upcoming(self) -> bool:
        return datetime.now(timezone.utc) < self.starts_at

    @property
    def expired(self) -> bool:
        return not self.active and not self.upcoming

    @property
    def total_rewards(self) -> int:
        return len(self.rewards)

    @property
    def badges_emotes_only(self) -> bool:
        """
        Whether every reward of the campaign is a Kick emote or badge (no in-game item).
        """
        return bool(self.rewards) and all(r.is_badge_or_emote for r in self.rewards)

    @property
    def claimed_rewards(self) -> int:
        return sum(reward.claimed for reward in self.rewards)

    @property
    def finished(self) -> bool:
        return all(reward.claimed or reward.required_minutes <= 0 for reward in self.rewards)

    @property
    def remaining_minutes(self) -> int:
        # Kick rewards progress concurrently from the same watch time,
        # so the longest remaining reward determines how long the campaign takes
        return max((r.remaining_minutes for r in self.rewards if r.can_earn), default=0)

    @property
    def availability(self) -> float:
        remaining = self.remaining_minutes
        if remaining <= 0:
            return float("inf")
        minutes_left = (self.ends_at - datetime.now(timezone.utc)).total_seconds() / 60
        return minutes_left / remaining

    @property
    def next_reward(self) -> KickReward | None:
        rewards = sorted(
            (r for r in self.rewards if r.can_earn), key=lambda r: r.remaining_minutes
        )
        return rewards[0] if rewards else None

    def can_earn(self) -> bool:
        return self.active and not self.needs_link and any(r.can_earn for r in self.rewards)

    def get_reward(self, reward_id: str) -> KickReward | None:
        for reward in self.rewards:
            if reward.id == reward_id:
                return reward
        return None


class KickMiner:
    """
    Mines Kick drops alongside the Twitch miner.
    """
    def __init__(self, twitch: Twitch) -> None:
        self._twitch: Twitch = twitch
        self._settings: Settings = twitch.settings
        self._session: AsyncSession[Response] | None = None
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._login_queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._cookies: dict[str, str] = {}
        self._cookies_loaded: bool = False
        self.username: str | None = None
        self.campaigns: list[KickCampaign] = []
        self.watching: KickChannel | None = None
        self.watching_campaign: KickCampaign | None = None
        # the live channels found for the campaign being mined, best first
        self.channel_choices: list[KickChannel] = []
        # a channel the user picked: kept for as long as it can earn a wanted campaign
        self._preferred: str | None = None
        # set by a reload: retry the campaigns that needed an account connected
        self._retry_links: bool = False
        self._bad_channels: dict[str, datetime] = {}

    @property
    def _gui(self) -> KickTab:
        return self._twitch.gui.kick

    @property
    def enabled(self) -> bool:
        return bool(self._settings.kick_enabled)

    def _print(self, message: str) -> None:
        self._twitch.print(f"[Kick] {message}")

    # Lifecycle

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        await self._close_session()

    def switch_channel(self, slug: str) -> None:
        """
        Switch to the given channel, picked by the user, and stay on it for as long as it can
        progress one of the wanted campaigns.
        """
        self._preferred = slug
        self._bad_channels.pop(slug, None)
        self.wake()

    def reload(self) -> None:
        """
        The user pressed Reload: fetch the campaigns again, and retry claiming the ones that
        needed a game account connected - the user may have connected it meanwhile.
        """
        self._retry_links = True
        self.wake()

    def wake(self) -> None:
        """
        Interrupts any waiting or watching, forcing a re-evaluation (reload).
        """
        self._wake.set()

    def set_enabled(self, enabled: bool) -> None:
        self._settings.kick_enabled = enabled
        self.wake()

    def request_browser_login(self) -> None:
        self._login_queue.put_nowait(("browser", ''))
        if not self.enabled:
            self._print(_("kick", "enable_first"))

    def submit_token(self, token: str) -> None:
        token = unquote(token.strip().strip('"'))
        if token:
            self._login_queue.put_nowait(("token", token))
            if not self.enabled:
                self._print(_("kick", "enable_first"))

    def logout(self) -> None:
        self._cookies.clear()
        self._cookies_loaded = True
        KICK_COOKIES_PATH.unlink(missing_ok=True)
        self.username = None
        self._gui.set_login(None)
        self._print(_("kick", "logged_out"))
        self.wake()

    async def _wait(self, timeout: float | None) -> bool:
        """
        Sleep for up to `timeout` seconds. Returns True if woken up early (reload requested).
        """
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False
        self._wake.clear()
        return True

    # Cookies and HTTP

    def _load_cookies(self) -> None:
        if self._cookies_loaded:
            return
        self._cookies_loaded = True
        try:
            with KICK_COOKIES_PATH.open('r', encoding="utf8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            self._cookies = {str(k): str(v) for k, v in data.items() if v}

    def _save_cookies(self) -> None:
        if not self._cookies:
            KICK_COOKIES_PATH.unlink(missing_ok=True)
            return
        new_path = KICK_COOKIES_PATH.with_name(f"{KICK_COOKIES_PATH.name}.new")
        with new_path.open('w', encoding="utf8") as file:
            json.dump(self._cookies, file, indent=4, sort_keys=True)
        new_path.replace(KICK_COOKIES_PATH)

    @property
    def _session_token(self) -> str:
        return unquote(self._cookies.get("session_token", ''))

    def _get_session(self) -> AsyncSession[Response]:
        if self._session is None:
            try:
                from curl_cffi.requests import AsyncSession
            except ImportError as exc:
                raise KickException(_("kick", "missing_dependency")) from exc
            self._session = AsyncSession(impersonate=IMPERSONATE, timeout=20)
        return self._session

    async def _close_session(self) -> None:
        if self._session is not None:
            with suppress(Exception):
                await self._session.close()
            self._session = None

    @property
    def _proxy(self) -> str | None:
        proxy = str(self._settings.proxy or '')
        return proxy or None

    def _headers(self, *, auth: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": KICK_URL,
            "Referer": f"{KICK_URL}/",
        }
        if auth and self._cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
            if (token := self._session_token):
                # Kick's website sends the entire "id|token" value as the bearer token
                headers["Authorization"] = f"Bearer {token}"
            if (xsrf := self._cookies.get("XSRF-TOKEN")):
                headers["X-XSRF-TOKEN"] = unquote(xsrf)
        return headers

    async def _request(
        self,
        method: Literal["GET", "POST"],
        url: str,
        *,
        auth: bool = True,
        json_data: Any = None,
        headers: dict[str, str] | None = None,
        retries: int = 2,
    ) -> tuple[int, Any]:
        """
        Perform a request and return the status code and the decoded JSON (or text) body.
        """
        from curl_cffi import CurlError

        session = self._get_session()
        request_headers = self._headers(auth=auth)
        if headers:
            request_headers.update(headers)
        kick_logger.debug(f"Kick request: {method} {url}")
        backoff = ExponentialBackoff(maximum=10)
        for attempt in range(retries + 1):
            # we manage cookies ourselves, don't let the session send stale duplicates
            session.cookies.clear()
            try:
                response = await session.request(
                    method,
                    url,
                    headers=request_headers,
                    json=json_data,
                    proxy=self._proxy,
                )
            except CurlError as exc:
                if attempt >= retries:
                    raise KickException(f"Connection error: {exc}") from exc
                await asyncio.sleep(next(backoff))
                continue
            self._absorb_cookies(response)
            body: Any
            text = response.text
            try:
                body = json.loads(text) if text else None
            except ValueError:
                body = text
            kick_logger.debug(f"Kick response: {response.status_code}: {str(body)[:500]}")
            if response.status_code == 403 and self._is_cloudflare(body):
                # Cloudflare sometimes throws random 403s - a quick retry usually clears them
                if attempt >= retries:
                    raise KickBlocked(_("kick", "cloudflare"))
                await asyncio.sleep(next(backoff))
                continue
            if response.status_code >= 500 and attempt < retries:
                await asyncio.sleep(next(backoff))
                continue
            return response.status_code, body
        raise KickException("Retry loop was broken")

    async def fetch_image(self, url: str) -> bytes | None:
        """
        Download an image from Kick's CDN with the Kick session, which gets past Cloudflare
        where a plain client may not. Returns None if it can't be had.
        """
        try:
            session = self._get_session()
            response = await session.get(
                url,
                headers={"Accept": "image/webp,image/png,image/jpeg,image/*;q=0.8"},
                proxy=self._proxy,
            )
        except Exception:
            kick_logger.debug(f"Kick image failed: {url}", exc_info=True)
            return None
        if response.status_code != 200:
            kick_logger.debug(f"Kick image failed: {response.status_code} {url}")
            return None
        return response.content

    @staticmethod
    def _is_cloudflare(body: Any) -> bool:
        return isinstance(body, str) and (
            "cloudflare" in body.lower() or "just a moment" in body.lower()
        )

    def _absorb_cookies(self, response: Response) -> None:
        changed = False
        with suppress(Exception):
            for name, value in response.cookies.items():
                if value and self._cookies.get(name) != value:
                    self._cookies[name] = value
                    changed = True
        if changed and "session_token" in self._cookies:
            with suppress(OSError):
                self._save_cookies()

    # Login

    async def _ensure_login(self) -> None:
        if self.username is not None:
            return
        self._load_cookies()
        while True:
            if self._session_token:
                self._gui.set_login(None, _("gui", "kick", "logging_in"))
                try:
                    self.username = await self._fetch_username()
                except KickAuthError:
                    self._print(_("kick", "session_invalid"))
                    self._cookies.clear()
                    self._save_cookies()
                else:
                    self._save_cookies()
                    self._gui.set_login(self.username)
                    self._print(_("kick", "logged_in").format(user=self.username))
                    return
            self._gui.set_login(None)
            self._gui.set_status(_("gui", "kick", "login_required"))
            self._print(_("kick", "login_required"))
            # wait for the user to either press the login button, or submit a token
            while True:
                getter = asyncio.ensure_future(self._login_queue.get())
                waker = asyncio.ensure_future(self._wake.wait())
                try:
                    await asyncio.wait({getter, waker}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    getter.cancel()
                    waker.cancel()
                if getter.done() and not getter.cancelled():
                    kind, value = getter.result()
                    break
                # woken up - bail out if we got disabled, otherwise keep waiting
                self._wake.clear()
                if not self.enabled:
                    raise KickAuthError()
            if kind == "token":
                self._cookies = {"session_token": value}
            elif kind == "browser":
                cookies = await self._browser_login()
                if cookies:
                    self._cookies = cookies

    async def _fetch_username(self) -> str:
        username: str | None = None
        status, body = await self._request("GET", f"{KICK_URL}/api/v1/user")
        if status in AUTH_ERRORS:
            raise KickAuthError()
        if status == 200 and isinstance(body, dict):
            user = body.get("user") if isinstance(body.get("user"), dict) else body
            username = _get(user, "username", "slug", "name")
        # NOTE: The user endpoint answers "200 {}" for an invalid session,
        # so we always verify the session against the drops progress endpoint as well
        status, body = await self._request("GET", f"{KICK_WEB_URL}/api/v1/drops/progress")
        if status in AUTH_ERRORS:
            raise KickAuthError()
        if status != 200:
            raise KickException(f"Unable to verify the Kick session (status {status})")
        return str(username or "?")

    async def _browser_login(self) -> dict[str, str] | None:
        import zendriver

        gui = self._twitch.gui
        self._print(_("login", "browser", "startup"))
        browser: zendriver.Browser | None = None
        try:
            browser = await zendriver.start()
            await browser.get(f"{KICK_URL}/")
            self._print(_("kick", "browser_login"))
            while True:
                if (
                    gui.close_requested
                    or not await browser.test_connection()
                    or browser.main_tab is None
                ):
                    self._print(_("login", "browser", "closed_window"))
                    return None
                cookies: dict[str, str] = {}
                for cookie in await browser.cookies.get_all():
                    domain = str(getattr(cookie, "domain", '')).lstrip('.').lower()
                    if domain == "kick.com" or domain.endswith(".kick.com"):
                        cookies[cookie.name] = cookie.value
                if cookies.get("session_token"):
                    return cookies
                await asyncio.sleep(1)
        except FileNotFoundError:
            self._print(_("login", "browser", "not_found"))
            return None
        except Exception as exc:
            logger.exception("Kick browser login failed")
            self._print(_("kick", "error").format(error=exc))
            return None
        finally:
            if browser is not None:
                with suppress(Exception):
                    await browser.stop()

    # API

    async def fetch_campaigns(self) -> list[KickCampaign]:
        status, body = await self._request("GET", f"{KICK_WEB_URL}/api/v1/drops/campaigns")
        if status in (401, 419):
            raise KickAuthError()
        if status != 200:
            raise KickException(f"Fetching Kick campaigns failed (status {status})")
        if isinstance(body, list):
            campaigns_data = [c for c in body if isinstance(c, dict)]
        else:
            campaigns_data = _get_list(body, "data", "campaigns", "drops")
        campaigns = [KickCampaign(data) for data in campaigns_data]
        return [c for c in campaigns if c.id and not c.expired]

    async def fetch_progress(self) -> dict[str, JsonType]:
        """
        Returns a mapping of campaign ID -> progress data.
        """
        status, body = await self._request("GET", f"{KICK_WEB_URL}/api/v1/drops/progress")
        if status in AUTH_ERRORS:
            raise KickAuthError()
        if status != 200:
            raise KickException(f"Fetching Kick drops progress failed (status {status})")
        if isinstance(body, list):
            items = [c for c in body if isinstance(c, dict)]
        else:
            items = _get_list(body, "data", "progress", "drops")
        return {
            str(_get(item, "id", "campaign_id", "campaignId", default='')): item
            for item in items
        }

    def _apply_progress(self, progress: dict[str, JsonType]) -> None:
        for campaign in self.campaigns:
            campaign_data = progress.get(campaign.id)
            if campaign_data is None:
                continue
            # campaign-wide watched minutes, used if a reward doesn't report its own progress
            units = _as_float(_get(campaign_data, "progress_units", "units"), -1)
            rewards_data = {
                str(_get(r, "id", "reward_id", "rewardId", default='')): r
                for r in _get_list(campaign_data, "rewards", "benefits", "drops")
            }
            for reward in campaign.rewards:
                reward_data = rewards_data.get(reward.id)
                if reward_data is not None:
                    fraction = _as_float(_get(reward_data, "progress", "progress_fraction"), -1)
                    claimed = bool(_get(reward_data, "claimed", "is_claimed", default=False))
                    if fraction < 0 and units >= 0 and reward.required_minutes > 0:
                        fraction = units / reward.required_minutes
                    reward.update(max(fraction, 0.0), claimed)
                elif units >= 0 and reward.required_minutes > 0:
                    reward.update(units / reward.required_minutes, reward.claimed)

    async def claim(self, reward: KickReward) -> bool:
        campaign = reward.campaign
        status, body = await self._request(
            "POST",
            f"{KICK_WEB_URL}/api/v1/drops/claim",
            json_data={"reward_id": reward.id, "campaign_id": campaign.id},
            headers={"Content-Type": "application/json"},
        )
        if status in (401, 419):
            raise KickAuthError()
        if status in (200, 201, 204):
            reward.claimed = True
            text = f"{campaign.game.name}\n{reward.name} ({campaign.claimed_rewards}/{campaign.total_rewards})"
            self._print(_("kick", "claimed").format(drop=text.replace('\n', ' ')))
            self._twitch.gui.tray.notify(text, _("gui", "kick", "notification_title"))
            return True
        connect_url = ''
        if isinstance(body, dict):
            connect_url = _get(body, "connect_url", "connectUrl", default='') or _get(
                body.get("data") or {}, "connect_url", "connectUrl", default=''
            )
        if connect_url or status == 412:
            campaign.needs_link = True
            campaign.connect_url = connect_url or campaign.connect_url
            self._print(
                _("kick", "needs_link").format(
                    game=campaign.game.name, url=campaign.connect_url or f"{KICK_URL}/drops"
                )
            )
        else:
            logger.error(f"Kick drop claim failed ({status}): {str(body)[:300]}")
        return False

    async def get_channel(self, slug: str) -> KickChannel | None:
        status, body = await self._request(
            "GET", f"{KICK_URL}/api/v2/channels/{slug}", retries=3
        )
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict):
            raise KickException(f"Fetching Kick channel '{slug}' failed (status {status})")
        return KickChannel.from_api(slug, body)

    async def _category_id(self, game: KickGame) -> int | None:
        if game.id is not None:
            return game.id
        slug = game.slug or re.sub(r'[^a-z0-9]+', '-', game.name.lower()).strip('-')
        status, body = await self._request("GET", f"{KICK_URL}/api/v1/subcategories/{slug}")
        if status == 200 and isinstance(body, dict):
            game.id = _as_int(body.get("id"), 0) or None
        return game.id

    async def get_live_slugs(self, game: KickGame) -> list[str]:
        """
        Returns slugs of live channels streaming the given category, sorted by viewers.
        """
        category_id = await self._category_id(game)
        if category_id is None:
            return []
        status, body = await self._request(
            "GET",
            (
                f"{KICK_WEB_URL}/api/v1/livestreams?limit={MAX_CHANNEL_CANDIDATES}"
                f"&sort=viewer_count_desc&category_id={category_id}"
            ),
        )
        if status != 200:
            raise KickException(f"Fetching Kick livestreams failed (status {status})")
        livestreams = _get_list(body, "data", "livestreams")
        slugs: list[str] = []
        for stream in livestreams:
            channel_data = stream.get("channel") or {}
            slug = _get(channel_data, "slug", default='')
            category = stream.get("category")
            if not slug:
                continue
            if isinstance(category, dict) and not game.matches(KickGame.from_api(category)):
                continue
            slugs.append(slug)
        return slugs

    async def _viewer_token(self) -> str:
        status, body = await self._request(
            "GET",
            KICK_WS_TOKEN_URL,
            headers={"X-Client-Token": KICK_CLIENT_TOKEN},
        )
        if status in AUTH_ERRORS:
            raise KickAuthError()
        token = _get((body or {}).get("data") if isinstance(body, dict) else {}, "token")
        if status != 200 or not token:
            raise KickException(f"Unable to obtain a Kick viewer token (status {status})")
        return str(token)

    # Watching

    async def _presence(self, channel: KickChannel) -> NoReturn:
        """
        Keeps a viewer websocket connection open to the channel, which accrues watch time.
        Reconnects on errors, and raises once too many consecutive failures occur.
        """
        failures = 0
        while True:
            started = time()
            try:
                token = await self._viewer_token()
                session = self._get_session()
                ws = await session.ws_connect(
                    f"{KICK_WS_CONNECT_URL}?token={token}",
                    headers={"Origin": KICK_URL},
                    impersonate=IMPERSONATE,
                    proxy=self._proxy,
                )
                try:
                    await self._pump(ws, channel)
                finally:
                    with suppress(Exception):
                        await ws.close()
            except asyncio.CancelledError:
                raise
            except KickAuthError:
                raise
            except Exception as exc:
                if time() - started > 5 * 60:
                    # the connection worked for a while, so this is a fresh failure streak
                    failures = 0
                failures += 1
                kick_logger.info(f"Kick viewer websocket error ({failures}): {exc!r}")
                if failures >= WS_MAX_FAILURES:
                    raise KickException(_("kick", "ws_failed")) from exc
                await asyncio.sleep(min(2 ** failures, 60))

    async def _pump(self, ws: AsyncWebSocket, channel: KickChannel) -> None:
        handshake = {
            "type": "channel_handshake",
            "data": {"message": {"channelId": channel.id}},
        }
        ping = {"type": "ping"}
        watch_event = {
            "type": "user_event",
            "data": {
                "message": {
                    "name": "tracking.user.watch.livestream",
                    "channel_id": channel.id,
                    "livestream_id": channel.livestream_id,
                }
            },
        }

        async def drain() -> None:
            # Kick only sends pongs and acknowledgements back, we just need to read them
            while True:
                await ws.recv()

        reader = asyncio.create_task(drain())
        try:
            await ws.send_json(handshake)
            last_event = time()
            counter = 0
            while True:
                done, _pending = await asyncio.wait({reader}, timeout=WS_HANDSHAKE_INTERVAL)
                if done:
                    reader.result()  # re-raise the reading error, if any
                    raise KickException("Websocket closed")
                counter += 1
                await ws.send_json(handshake if counter % 2 else ping)
                if time() - last_event >= WS_EVENT_INTERVAL:
                    await ws.send_json(watch_event)
                    last_event = time()
        finally:
            reader.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await reader

    async def _refresh(self) -> None:
        self._gui.set_status(_("gui", "kick", "fetching"))
        campaigns = await self.fetch_campaigns()
        # preserve the "needs link" state between refreshes, unless a reload asked to retry
        if self._retry_links:
            self._retry_links = False
            needs_link: set[str] = set()
        else:
            needs_link = {c.id for c in self.campaigns if c.needs_link}
        for campaign in campaigns:
            campaign.needs_link = campaign.id in needs_link
        self.campaigns = campaigns
        self._apply_progress(await self.fetch_progress())
        await self._claim_completed()
        self._gui.set_campaigns(self.campaigns)

    async def _claim_completed(self) -> None:
        for campaign in self.campaigns:
            if campaign.needs_link:
                continue
            for reward in campaign.rewards:
                if reward.can_claim:
                    await self.claim(reward)
                    if campaign.needs_link:
                        break

    def wanted_campaigns(self) -> list[KickCampaign]:
        priority: list[str] = self._settings.kick_priority
        exclude: set[str] = self._settings.kick_exclude
        priority_mode: PriorityMode = self._settings.priority_mode
        priority_only = priority_mode is PriorityMode.PRIORITY_ONLY
        priority_names = [_norm(name) for name in priority]
        exclude_names = {_norm(name) for name in exclude}

        def priority_key(campaign: KickCampaign) -> int:
            name = _norm(campaign.game.name)
            return priority_names.index(name) if name in priority_names else MAX_INT

        skip_cosmetic: bool = self._settings.kick_skip_badges_emotes
        campaigns = [
            c for c in self.campaigns
            if (
                c.can_earn()
                and not (skip_cosmetic and c.badges_emotes_only)
                and _norm(c.game.name) not in exclude_names
                and (not priority_only or _norm(c.game.name) in priority_names)
            )
        ]
        if priority_mode is PriorityMode.ENDING_SOONEST:
            campaigns.sort(key=lambda c: c.ends_at)
        elif priority_mode is PriorityMode.LOW_AVBL_FIRST:
            campaigns.sort(key=lambda c: c.availability)
        campaigns.sort(key=priority_key)
        return campaigns

    def _is_bad(self, slug: str) -> bool:
        until = self._bad_channels.get(slug)
        if until is None:
            return False
        if until <= datetime.now(timezone.utc):
            del self._bad_channels[slug]
            return False
        return True

    async def find_channel(self, campaign: KickCampaign) -> KickChannel | None:
        candidates = await self.find_candidates(campaign)
        return candidates[0] if candidates else None

    async def find_candidates(self, campaign: KickCampaign) -> list[KickChannel]:
        """
        The live channels that can progress the campaign, most viewers first.
        """
        if campaign.channel_slugs:
            # restricted campaign - only these channels can progress it
            slugs = campaign.channel_slugs
        else:
            slugs = await self.get_live_slugs(campaign.game)
        slugs = [s for s in slugs if not self._is_bad(s)][:MAX_CHANNEL_CANDIDATES]
        if not slugs:
            return []
        semaphore = asyncio.Semaphore(4)

        async def check(slug: str) -> KickChannel | None:
            async with semaphore:
                try:
                    return await self.get_channel(slug)
                except KickBlocked:
                    raise
                except KickException as exc:
                    kick_logger.info(f"Kick channel check failed for {slug}: {exc}")
                    return None

        results = await asyncio.gather(*(check(slug) for slug in slugs))
        candidates = [
            channel for channel in results
            if (
                channel is not None
                and channel.live
                and channel.id is not None
                and self._category_ok(campaign, channel)
            )
        ]
        candidates.sort(key=lambda ch: ch.viewers, reverse=True)
        return candidates

    @staticmethod
    def _category_ok(campaign: KickCampaign, channel: KickChannel) -> bool:
        return (
            channel.category is None
            or campaign.game.matches(channel.category)
            or (bool(campaign.channel_slugs) and campaign.game.is_special())
        )

    async def _select(self) -> tuple[KickCampaign, KickChannel] | None:
        self._gui.set_status(_("gui", "kick", "gathering"))
        if self._preferred is not None:
            target = await self._select_preferred(self._preferred)
            if target is not None:
                return target
            self._print(_("kick", "cant_switch").format(channel=self._preferred))
            self._preferred = None
        for campaign in self.wanted_campaigns():
            candidates = await self.find_candidates(campaign)
            if candidates:
                self._set_choices(candidates)
                return campaign, candidates[0]
        self._set_choices([])
        return None

    async def _select_preferred(self, slug: str) -> tuple[KickCampaign, KickChannel] | None:
        """
        The campaign the user's chosen channel can progress, if any.
        """
        if self._is_bad(slug):
            return None
        try:
            channel = await self.get_channel(slug)
        except KickBlocked:
            raise
        except KickException as exc:
            kick_logger.info(f"Kick channel check failed for {slug}: {exc}")
            return None
        if channel is None or not channel.live or channel.id is None:
            return None
        for campaign in self.wanted_campaigns():
            if campaign.channel_slugs:
                # restricted campaign - only its own channels count
                fits = slug in campaign.channel_slugs and self._category_ok(campaign, channel)
            else:
                fits = channel.category is not None and campaign.game.matches(channel.category)
            if fits:
                choices = [ch for ch in self.channel_choices if ch.slug != slug]
                self._set_choices([channel, *choices])
                return campaign, channel
        return None

    def _set_choices(self, channels: list[KickChannel]) -> None:
        self.channel_choices = channels
        self._gui.set_channel_choices(channels)

    async def _watch(self, campaign: KickCampaign, channel: KickChannel) -> None:
        self.watching = channel
        self.watching_campaign = campaign
        self._gui.set_watching(channel, campaign)
        self._gui.display_reward(campaign.next_reward)
        status_text = _("kick", "watching").format(channel=channel.name, game=campaign.game.name)
        self._print(status_text)
        self._gui.set_status(status_text)
        presence = asyncio.create_task(self._presence(channel))
        started = last_live_check = last_change = time()
        last_minutes = campaign.next_reward.current_minutes if campaign.next_reward else 0
        try:
            while True:
                waker = asyncio.ensure_future(self._wake.wait())
                try:
                    await asyncio.wait(
                        {presence, waker},
                        timeout=PROGRESS_INTERVAL,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    waker.cancel()
                if presence.done():
                    exc = presence.exception()
                    if isinstance(exc, KickAuthError):
                        raise exc
                    self._print(_("kick", "ws_lost").format(channel=channel.name))
                    self._bad_channels[channel.slug] = (
                        datetime.now(timezone.utc) + BAD_CHANNEL_COOLDOWN
                    )
                    return
                if self._wake.is_set():
                    # reload requested - the main loop's wait will consume the event
                    return
                self._apply_progress(await self.fetch_progress())
                await self._claim_completed()
                self._gui.set_campaigns(self.campaigns)
                reward = campaign.next_reward
                self._gui.display_reward(reward)
                if not campaign.can_earn():
                    self._print(_("kick", "campaign_done").format(game=campaign.game.name))
                    return
                now = time()
                minutes = reward.current_minutes if reward is not None else 0
                if minutes != last_minutes:
                    last_minutes = minutes
                    last_change = now
                elif now - last_change >= STALL_TIMEOUT:
                    self._print(_("kick", "stalled").format(channel=channel.name))
                    self._bad_channels[channel.slug] = (
                        datetime.now(timezone.utc) + BAD_CHANNEL_COOLDOWN
                    )
                    return
                if now - last_live_check >= LIVE_CHECK_INTERVAL:
                    last_live_check = now
                    current = await self.get_channel(channel.slug)
                    if (
                        current is None
                        or not current.live
                        or current.livestream_id != channel.livestream_id
                        or not self._category_ok(campaign, current)
                    ):
                        self._print(_("kick", "goes_offline").format(channel=channel.name))
                        return
                    channel.viewers = current.viewers
                    self._gui.set_watching(channel, campaign)
                if now - started >= REEVALUATE_INTERVAL:
                    return
        finally:
            presence.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await presence
            self.watching = None
            self.watching_campaign = None
            self._gui.set_watching(None, None)
            self._gui.display_reward(None)

    async def _run(self) -> None:
        backoff = ExponentialBackoff(maximum=15 * 60, shift=30)
        while True:
            if self._twitch.gui.close_requested:
                return
            if not self.enabled:
                self._gui.set_status(_("gui", "kick", "disabled"))
                self._gui.set_watching(None, None)
                self._gui.display_reward(None)
                await self._wait(None)
                continue
            try:
                await self._ensure_login()
                await self._refresh()
                target = await self._select()
                backoff.reset()
                if target is None:
                    self._gui.set_status(_("gui", "kick", "idle"))
                    self._print(_("kick", "no_campaign"))
                    await self._wait(IDLE_INTERVAL)
                    continue
                await self._watch(*target)
                # consume a pending wake event, if any, so it doesn't interrupt the next cycle
                self._wake.clear()
            except asyncio.CancelledError:
                raise
            except KickAuthError:
                if not self.enabled:
                    continue
                self.username = None
                self._cookies.clear()
                self._save_cookies()
                self._gui.set_login(None)
            except KickException as exc:
                delay = next(backoff)
                self._print(_("kick", "error").format(error=exc))
                self._print(_("kick", "retrying").format(seconds=round(delay)))
                self._gui.set_status(_("gui", "kick", "error"))
                await self._wait(delay)
            except Exception as exc:
                logger.exception("Exception in the Kick miner")
                delay = next(backoff)
                self._print(_("kick", "error").format(error=repr(exc)))
                self._print(_("kick", "retrying").format(seconds=round(delay)))
                self._gui.set_status(_("gui", "kick", "error"))
                await self._wait(delay)
