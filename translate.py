from __future__ import annotations

from collections import abc
from typing import Any, TypedDict, TYPE_CHECKING

from exceptions import MinerException
from utils import json_load, json_save
from constants import IS_PACKAGED, LANG_PATH, DEFAULT_LANG

if TYPE_CHECKING:
    from typing_extensions import NotRequired


class StatusMessages(TypedDict):
    terminated: str
    watching: str
    goes_online: str
    goes_offline: str
    claimed_drop: str
    no_channel: str
    no_campaign: str
    twitch_disabled: str


class KickMessages(TypedDict):
    enable_first: str
    missing_dependency: str
    login_required: str
    browser_login: str
    logged_in: str
    logged_out: str
    session_invalid: str
    cloudflare: str
    no_campaign: str
    watching: str
    goes_offline: str
    campaign_done: str
    stalled: str
    ws_lost: str
    ws_failed: str
    claimed: str
    needs_link: str
    error: str
    retrying: str
    cant_switch: str


class BrowserMessages(TypedDict):
    startup: str
    login_to_complete: str
    no_token: str
    closed_window: str
    not_found: str


class LoginMessages(TypedDict):
    browser: BrowserMessages
    error_code: str
    unexpected_content: str
    email_code_required: str
    twofa_code_required: str
    incorrect_login_pass: str
    incorrect_email_code: str
    incorrect_twofa_code: str


class ErrorMessages(TypedDict):
    captcha: str
    no_connection: str
    site_down: str


class GUIStatus(TypedDict):
    name: str
    idle: str
    exiting: str
    terminated: str
    cleanup: str
    gathering: str
    switching: str
    fetching_inventory: str
    fetching_campaigns: str
    adding_campaigns: str
    twitch_disabled: str


class GUITabs(TypedDict):
    overview: str
    campaigns: str
    main: str
    twitch: str
    inventory: str
    kick: str
    settings: str
    help: str


class GUITray(TypedDict):
    notification_title: str
    minimize: str
    show: str
    quit: str


class GUILoginForm(TypedDict):
    name: str
    labels: str
    logging_in: str
    logged_in: str
    logged_out: str
    request: str
    required: str
    username: str
    password: str
    twofa_code: str
    button: str


class GUIWebsocket(TypedDict):
    name: str
    websocket: str
    initializing: str
    connected: str
    disconnected: str
    connecting: str
    disconnecting: str
    reconnecting: str


class GUIProgress(TypedDict):
    name: str
    drop: str
    game: str
    campaign: str
    remaining: str
    drop_progress: str
    campaign_progress: str


class GUIChannelHeadings(TypedDict):
    channel: str
    status: str
    game: str
    drops: str
    viewers: str
    acl_base: str


class GUIChannels(TypedDict):
    name: str
    switch: str
    online: str
    pending: str
    offline: str
    yes: str
    no: str
    headings: GUIChannelHeadings


class GUIInvFilter(TypedDict):
    name: str
    show: str
    not_linked: str
    upcoming: str
    expired: str
    excluded: str
    finished: str
    refresh: str


class GUIInvStatus(TypedDict):
    linked: str
    not_linked: str
    active: str
    expired: str
    upcoming: str
    claimed: str
    ready_to_claim: str


class GUIInvEmpty(TypedDict):
    not_loaded: str
    filtered: str
    twitch_disabled: str


class GUIInventory(TypedDict):
    filter: GUIInvFilter
    empty: GUIInvEmpty
    status: GUIInvStatus
    starts: str
    ends: str
    allowed_channels: str
    all_channels: str
    and_more: str
    percent_progress: str
    minutes_progress: str


class GUISettingsGeneral(TypedDict):
    name: str
    autostart: str
    tray: str
    tray_notifications: str
    dark_mode: str
    priority_mode: str
    proxy: str
    twitch_enabled: str
    cross_priority: str


class GUISettingsAdvanced(TypedDict):
    name: str
    warning: str
    warning_text: str
    enable_badges_emotes: str
    available_drops_check: str


class GUIPriorityModes(TypedDict):
    priority_only: str
    ending_soonest: str
    low_availability: str


class GUISettings(TypedDict):
    app: str
    language: str
    general: GUISettingsGeneral
    advanced: GUISettingsAdvanced
    priority_modes: GUIPriorityModes
    game_name: str
    priority: str
    exclude: str
    reload: str
    reload_text: str


class GUIHelpLinks(TypedDict):
    name: str
    inventory: str
    campaigns: str


class GUIHelpInvalidate(TypedDict):
    button: str
    text: str


class GUIHelp(TypedDict):
    links: GUIHelpLinks
    how_it_works: str
    how_it_works_text: str
    getting_started: str
    getting_started_text: str
    invalidate: GUIHelpInvalidate


class GUIKickHeadings(TypedDict):
    game: str
    campaign: str
    rewards: str
    progress: str
    ends: str
    status: str


class GUIKickStatus(TypedDict):
    active: str
    upcoming: str
    finished: str
    needs_link: str


class GUIKick(TypedDict):
    account: str
    enable: str
    logged_in: str
    logged_out: str
    logging_in: str
    login_browser: str
    logout: str
    token_label: str
    token_use: str
    mining: str
    status: str
    channel: str
    campaign: str
    reward: str
    reload: str
    campaigns: str
    priority: str
    exclude: str
    game_name: str
    headings: GUIKickHeadings
    campaign_status: GUIKickStatus
    minutes_progress: str
    viewers: str
    notification_title: str
    disabled: str
    idle: str
    fetching: str
    gathering: str
    login_required: str
    error: str
    links: str
    drops_link: str
    app_settings_note: str
    app_settings_button: str
    empty: str
    skip_badges_emotes: str


class GUICard(TypedDict):
    account: str
    account_id: str
    left: str
    nothing: str
    nothing_hint: str
    campaign_line: str
    score: str
    drops: str
    more: str
    claimed: str
    minutes_of: str
    minutes: str
    turn_on: str
    twitch_off: str
    kick_off: str


class GUIChip(TypedDict):
    mining: str
    idle: str
    off: str
    login: str
    error: str
    busy: str


class GUIAlerts(TypedDict):
    twitch_login: str
    twitch_connection: str
    twitch_link: str
    twitch_idle: str
    kick_login: str
    kick_error: str
    kick_cloudflare: str
    kick_link: str
    kick_idle: str
    login: str
    connect: str
    show_activity: str
    open_settings: str
    kick_suggest: str
    twitch_suggest: str
    add_kick: str
    add_twitch: str
    suggest_title: str
    games_more: str


class GUIMessages(TypedDict):
    output: str
    card: GUICard
    chip: GUIChip
    alerts: GUIAlerts
    status: GUIStatus
    tabs: GUITabs
    tray: GUITray
    login: GUILoginForm
    websocket: GUIWebsocket
    progress: GUIProgress
    channels: GUIChannels
    inventory: GUIInventory
    settings: GUISettings
    kick: GUIKick
    help: GUIHelp


class Translation(TypedDict):
    language_name: NotRequired[str]
    english_name: str
    status: StatusMessages
    login: LoginMessages
    error: ErrorMessages
    kick: KickMessages
    gui: GUIMessages


default_translation: Translation = {
    "english_name": "English",
    "status": {
        "terminated": "\nApplication Terminated.\nClose the window to exit the application.",
        "watching": "Watching: {channel}",
        "goes_online": "{channel} goes ONLINE, switching...",
        "goes_offline": "{channel} goes OFFLINE, switching...",
        "claimed_drop": "Claimed drop: {drop}",
        "no_channel": "No available channels to watch. Waiting for an ONLINE channel...",
        "no_campaign": "No active campaigns to mine drops for. Waiting for an active campaign...",
        "twitch_disabled": "Twitch mining is disabled. It can be enabled on the Settings page.",
    },
    "login": {
        "unexpected_content": (
            "Unexpected content type returned, usually due to being redirected. "
            "Do you need to login for internet access?"
        ),
        "browser": {
            "startup": "Opening the browser...",
            "login_to_complete": (
                "Complete the login procedure manually by pressing the Login button again."
            ),
            "no_token": "No authorization token could be found.",
            "closed_window": (
                "The browser window was closed before the login procedure could be completed."
            ),
            "not_found": (
                "No compatible browser could be found. "
                "Please install a compatible browser (Chrome, Edge, or Brave) and try again."
            ),
        },
        "error_code": "Login error code: {error_code}",
        "incorrect_login_pass": "Incorrect username or password.",
        "incorrect_email_code": "Incorrect email code.",
        "incorrect_twofa_code": "Incorrect 2FA code.",
        "email_code_required": "Email code required. Check your email.",
        "twofa_code_required": "2FA token required.",
    },
    "error": {
        "captcha": "Your login attempt was denied by CAPTCHA.\nPlease try again in 12+ hours.",
        "site_down": "Twitch is down, retrying in {seconds} seconds...",
        "no_connection": "Cannot connect to Twitch, retrying in {seconds} seconds... ({url})",
    },
    "kick": {
        "enable_first": "Kick mining is disabled - enable it in the Kick column of the Settings page first.",
        "missing_dependency": (
            "The 'curl_cffi' package is required for Kick support. "
            "Install it with: pip install curl_cffi"
        ),
        "login_required": (
            "Kick login required. Use the login button on the Overview, "
            "or paste your Kick 'session_token' cookie on the Settings page."
        ),
        "browser_login": (
            "Log into your Kick account in the browser window that just opened. "
            "It will close automatically once the login is detected."
        ),
        "logged_in": "Logged in as: {user}",
        "logged_out": "Logged out of Kick.",
        "session_invalid": "The saved Kick session is invalid or has expired.",
        "cloudflare": "Kick's Cloudflare protection blocked the request.",
        "no_campaign": (
            "No Kick campaigns can be mined right now. "
            "Check the priority list and the priority mode, or wait for a live channel."
        ),
        "watching": "Watching: {channel} ({game})",
        "goes_offline": "{channel} went offline or changed the game, switching...",
        "campaign_done": "Nothing more to mine for {game} right now, switching...",
        "stalled": "Drop progress is not advancing on {channel}, switching...",
        "ws_lost": "Lost the viewer connection to {channel}, switching...",
        "ws_failed": "The viewer websocket keeps failing",
        "claimed": "Claimed drop: {drop}",
        "needs_link": (
            "A {game} reward can't be claimed until you connect your game account: {url} "
            "- press Reload once it's connected."
        ),
        "error": "Error: {error}",
        "retrying": "Retrying in {seconds} seconds...",
        "cant_switch": (
            "{channel} can't progress any of your Kick campaigns right now, "
            "picking a channel automatically..."
        ),
    },
    "gui": {
        "output": "Activity",
        "card": {
            "account": "Account: {status}",
            "account_id": "Account: {status} (ID {user_id})",
            "left": "left on this drop",
            "nothing": "Not mining yet",
            "nothing_hint": "A drop shows up here once a channel is being watched.",
            "campaign_line": "Campaign: {claimed} of {total} drops claimed, {time} to finish",
            "score": "claimed",
            "drops": "Drops in this campaign",
            "more": "+{amount} more",
            "claimed": "Claimed",
            "minutes_of": "{current} of {required} min",
            "minutes": "{minutes} min",
            "turn_on": "Turn on",
            "twitch_off": "Twitch mining is off.",
            "kick_off": "Kick mining is off.",
        },
        "chip": {
            "mining": "Mining",
            "idle": "Idle",
            "off": "Off",
            "login": "Log in",
            "error": "Error",
            "busy": "Working",
        },
        "alerts": {
            "twitch_login": "Twitch needs you to log in before it can mine.",
            "twitch_connection": (
                "Twitch can't be reached right now. The miner keeps retrying, "
                "the details are in Activity."
            ),
            "twitch_link": (
                "Link your {game} account on Twitch to earn its drops, then press Reload."
            ),
            "twitch_idle": (
                "Twitch has nothing to mine right now. Add games to the priority list, "
                "or change the priority mode."
            ),
            "kick_login": "Kick needs you to log in before it can mine.",
            "kick_error": "Kick mining hit an error. The details are in Activity.",
            "kick_cloudflare": (
                "Kick's Cloudflare protection is blocking the miner. It keeps retrying; "
                "a VPN or a proxy can cause this."
            ),
            "kick_link": (
                "Connect your {game} account on Kick to claim its rewards, then press Reload."
            ),
            "kick_idle": (
                "Kick has nothing to mine right now. Add games to the Kick priority list, "
                "or change the priority mode."
            ),
            "login": "Log in",
            "connect": "Connect account",
            "show_activity": "Show activity",
            "open_settings": "Open settings",
            "kick_suggest": (
                "Kick has drops for {games}, which you have on your Twitch priority list "
                "but not on your Kick one."
            ),
            "twitch_suggest": (
                "Twitch has drops for {games}, which you have on your Kick priority list "
                "but not on your Twitch one."
            ),
            "add_kick": "Add to Kick list",
            "add_twitch": "Add to Twitch list",
            "suggest_title": "Drops on {platform} too",
            "games_more": "{games} and {amount} more",
        },
        "status": {
            "name": "Status",
            "idle": "Idle",
            "exiting": "Exiting...",
            "terminated": "Terminated",
            "cleanup": "Cleaning up channels...",
            "gathering": "Gathering channels...",
            "switching": "Switching the channel...",
            "fetching_inventory": "Fetching inventory...",
            "fetching_campaigns": "Fetching campaigns...",
            "adding_campaigns": "Adding campaigns to inventory... {counter}",
            "twitch_disabled": "Twitch mining disabled",
        },
        "tabs": {
            "overview": "Overview",
            "campaigns": "Campaigns",
            "main": "Main",
            "twitch": "Twitch",
            "inventory": "Inventory",
            "kick": "Kick",
            "settings": "Settings",
            "help": "Help",
        },
        "tray": {
            "notification_title": "Mined Drop",
            "minimize": "Minimize to Tray",
            "show": "Show",
            "quit": "Quit",
        },
        "login": {
            "name": "Login Form",
            "labels": "Status:\nUser ID:",
            "logged_in": "Logged in",
            "logged_out": "Logged out",
            "logging_in": "Logging in...",
            "required": "Login required",
            "request": "Please log in to continue.",
            "username": "Username",
            "password": "Password",
            "twofa_code": "2FA code (optional)",
            "button": "Login",
        },
        "websocket": {
            "name": "Websocket Status",
            "websocket": "Websocket #{id}:",
            "initializing": "Initializing...",
            "connected": "Connected",
            "disconnected": "Disconnected",
            "connecting": "Connecting...",
            "disconnecting": "Disconnecting...",
            "reconnecting": "Reconnecting...",
        },
        "progress": {
            "name": "Campaign Progress",
            "drop": "Drop:",
            "game": "Game:",
            "campaign": "Campaign:",
            "remaining": "{time} remaining",
            "drop_progress": "Progress:",
            "campaign_progress": "Progress:",
        },
        "channels": {
            "name": "Twitch channels",
            "switch": "Switch",
            "online": "Online",
            "pending": "Going online",
            "offline": "Offline",
            "yes": "Yes",
            "no": "No",
            "headings": {
                "channel": "Channel",
                "status": "Status",
                "game": "Game",
                "drops": "Drops",
                "viewers": "Viewers",
                "acl_base": "Allowed",
            },
        },
        "inventory": {
            "empty": {
                "not_loaded": "Your Twitch drop campaigns show up here once you're logged in.",
                "filtered": (
                    "No campaigns match the filters above, or the priority list in Settings."
                ),
                "twitch_disabled": (
                    "Twitch mining is turned off. Turn it on in Settings "
                    "to see your Twitch drop campaigns."
                ),
            },
            "filter": {
                "name": "Filter",
                "show": "Show:",
                "not_linked": "Not linked",
                "upcoming": "Upcoming",
                "expired": "Expired",
                "excluded": "Excluded",
                "finished": "Finished",
                "refresh": "Refresh",
            },
            "status": {
                "linked": "Linked",
                "not_linked": "Not linked",
                "active": "Active",
                "upcoming": "Upcoming",
                "expired": "Expired",
                "claimed": "Claimed",
                "ready_to_claim": "Ready to claim",
            },
            "starts": "Starts: {time}",
            "ends": "Ends: {time}",
            "allowed_channels": "Allowed Channels:",
            "all_channels": "All",
            "and_more": "and {amount} more...",
            "percent_progress": "{percent} of {minutes} minutes",
            "minutes_progress": "{minutes} minutes",
        },
        "settings": {
            "app": "App",
            "language": "Language (requires restart)",
            "general": {
                "name": "General",
                "autostart": "Autostart: ",
                "tray": "Autostart into tray: ",
                "tray_notifications": "Tray notifications: ",
                "dark_mode": "Dark mode: ",
                "priority_mode": "Priority mode: ",
                "proxy": "Proxy (requires restart):",
                "twitch_enabled": "Twitch mining: ",
                "cross_priority": "Tell me about drops for my priority games on the other platform",
            },
            "advanced": {
                "name": "Advanced",
                "warning": "Warning!",
                "warning_text": (
                    "These options will cause the miner to misbehave.\n"
                    "If you're experiencing any issues, "
                    "make sure all of these options are disabled."
                ),
                "enable_badges_emotes": "Enable partial support for badges and emotes: ",
                "available_drops_check": "Enable extra available drops check: ",
            },
            "priority_modes": {
                "priority_only": "Priority list only",
                "ending_soonest": "Ending soonest",
                "low_availability": "Low availability first",
            },
            "game_name": "Game name",
            "priority": "Priority",
            "exclude": "Exclude",
            "reload": "Reload",
            "reload_text": "Most changes require a reload to take an immediate effect: ",
        },
        "kick": {
            "account": "Kick Account",
            "enable": "Enable Kick mining",
            "logged_in": "Logged in as: {user}",
            "logged_out": "Not logged in",
            "logging_in": "Logging in...",
            "login_browser": "Login with browser",
            "logout": "Log out",
            "token_label": "Or paste your kick.com 'session_token' cookie:",
            "token_use": "Use token",
            "mining": "Kick Mining",
            "status": "Status:",
            "channel": "Channel:",
            "campaign": "Campaign:",
            "reward": "Reward:",
            "reload": "Reload",
            "campaigns": "Kick Campaigns",
            "priority": "Kick Priority",
            "exclude": "Kick Exclude",
            "game_name": "Game name",
            "headings": {
                "game": "Game",
                "campaign": "Campaign",
                "rewards": "Claimed",
                "progress": "Next reward",
                "ends": "Ends",
                "status": "Status",
            },
            "campaign_status": {
                "active": "Active",
                "upcoming": "Upcoming",
                "finished": "Finished",
                "needs_link": "Link account",
            },
            "minutes_progress": "{current}/{required} minutes ({percent})",
            "viewers": "{viewers} viewers",
            "notification_title": "Mined Kick Drop",
            "disabled": "Disabled",
            "idle": "Idle - nothing to mine",
            "fetching": "Fetching campaigns...",
            "gathering": "Looking for a channel...",
            "login_required": "Login required",
            "error": "Error - see the output",
            "links": "Links:",
            "drops_link": "Kick drops page (campaigns, account connections)",
            "app_settings_note": (
                "Settings for the whole app, like dark mode, language, autostart, "
                "the proxy and the priority mode, are in Twitch's Settings tab."
            ),
            "app_settings_button": "Open app settings",
            "empty": "Your Kick drop campaigns show up here once Kick mining is on and you're logged in.",
            "skip_badges_emotes": "Skip campaigns with only emotes or badges",
        },
        "help": {
            "links": {
                "name": "Useful Links",
                "inventory": "See Twitch inventory",
                "campaigns": "See all campaigns and manage account links",
            },
            "how_it_works": "How It Works",
            "how_it_works_text": (
                "Every several seconds, the application pretends to watch a particular stream "
                "by fetching stream metadata - this is enough to advance the drops. "
                "Note that this completely bypasses the need to download "
                "any actual stream of video and sound. "
                "To keep the status (ONLINE or OFFLINE) of the channels up-to-date, "
                "there's a websocket connection established that receives events about streams "
                "going up or down, or updates regarding the current number of viewers."
            ),
            "getting_started": "Getting Started",
            "getting_started_text": (
                "1. Login to the application.\n"
                "2. Ensure your Twitch account is linked to all campaigns "
                "you're interested in mining.\n"
                "3. If you're interested in mining everything possible, "
                "change the Priority Mode to anything other than \"Priority list only\" "
                "and press on \"Reload\".\n"
                "4. If you want to mine specific games first, use the \"Priority\" list "
                "to set up an ordered list of games of your choice. "
                "Games from the top of the list will be attempted to be mined first, "
                "before the ones lower down the list.\n"
                "5. Keep the \"Priority mode\" selected as \"Priority list only\", "
                "to avoid mining games that are not on the priority list. "
                "Or not - it's up to you.\n"
                "6. Use the \"Exclude\" list to tell the application "
                "which games should never be mined.\n"
                "7. Changing the contents of either of the lists, or changing "
                "the \"Priority mode\", requires you to press on \"Reload\" "
                "for the changes to take an effect."
            ),
            "invalidate": {
                "button": "Invalidate",
                "text": "Invalidate the authentication token (log out):",
            },
        },
    },
}


class Translator:
    def __init__(self) -> None:
        self._langs: list[str] = []
        # start with (and always copy) the default translation
        self._translation: Translation = default_translation.copy()
        # if we're in dev, update the template English.json file
        if not IS_PACKAGED:
            default_langpath = LANG_PATH.joinpath(f"{DEFAULT_LANG}.json")
            json_save(default_langpath, default_translation)
        self._translation["language_name"] = DEFAULT_LANG
        # load available translation names
        for filepath in LANG_PATH.glob("*.json"):
            self._langs.append(filepath.stem)
        self._langs.sort()
        if DEFAULT_LANG in self._langs:
            self._langs.remove(DEFAULT_LANG)
        self._langs.insert(0, DEFAULT_LANG)

    @property
    def languages(self) -> abc.Iterable[str]:
        return iter(self._langs)

    @property
    def current(self) -> str:
        return self._translation["language_name"]

    def set_language(self, language: str):
        if language not in self._langs:
            raise ValueError("Unrecognized language")
        elif self._translation["language_name"] == language:
            # same language as loaded selected
            return
        elif language == DEFAULT_LANG:
            # default language selected - use the memory value
            self._translation = default_translation.copy()
        else:
            self._translation = json_load(
                LANG_PATH.joinpath(f"{language}.json"), default_translation
            )
            if "language_name" in self._translation:
                raise ValueError("Translations cannot define 'language_name'")
        self._translation["language_name"] = language

    def __call__(self, *path: str) -> str:
        if not path:
            raise ValueError("Language path expected")
        v: Any = self._translation
        try:
            for key in path:
                v = v[key]
        except KeyError:
            # this can only really happen for the default translation
            raise MinerException(
                f"{self.current} translation is missing the '{' -> '.join(path)}' translation key"
            )
        return v


_ = Translator()
