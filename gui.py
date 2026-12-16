from __future__ import annotations

import os
import re
import sys
import shlex
import ctypes
import asyncio
import logging
import plistlib
import tkinter as tk
from pathlib import Path
from collections import abc
from textwrap import dedent
from math import log10, ceil
from contextlib import suppress
from dataclasses import dataclass
from tkinter.font import Font, nametofont, families as font_families
from functools import partial, cached_property
from datetime import datetime, timedelta, timezone
from tkinter import Tk, ttk, StringVar, DoubleVar, IntVar
from typing import Any, Union, Tuple, TypedDict, NoReturn, Generic, TYPE_CHECKING

import pystray
from yarl import URL
from PIL.ImageTk import PhotoImage
from PIL import Image as Image_module, ImageDraw

if sys.platform == "win32":
    import win32api
    import win32con
    import win32gui

if sys.platform == "darwin":
    import AppKit

from translate import _
from cache import ImageCache
from exceptions import MinerException, ExitRequest
from utils import resource_path, set_root_icon, webopen, task_wrapper, Game, _T
from constants import (
    MAX_INT,
    SELF_PATH,
    IS_PACKAGED,
    SCRIPTS_PATH,
    WINDOW_TITLE,
    LOGGING_LEVELS,
    MAX_WEBSOCKETS,
    WS_TOPICS_LIMIT,
    OUTPUT_FORMATTER,
    State,
    PriorityMode,
)
if sys.platform == "win32":
    from registry import RegistryKey, ValueType, ValueNotFound


if TYPE_CHECKING:
    from twitch import Twitch
    from channel import Channel
    from settings import Settings
    from inventory import DropsCampaign, TimedDrop
    from kick import KickCampaign, KickChannel, KickReward


logger = logging.getLogger("TwitchDrops")
TK_PADDING = Union[int, Tuple[int, int], Tuple[int, int, int], Tuple[int, int, int, int]]
DIGITS = ceil(log10(WS_TOPICS_LIMIT))


@dataclass(frozen=True)
class Palette:
    """
    "Ore & graphite": rock-grey surfaces, gold for loot (rewards and claimed drops),
    and the platform colors only ever marking which platform something belongs to.
    """
    bg: str  # the window, bedrock
    card: str  # raised surfaces
    raised: str  # buttons and headings, one step above cards
    well: str  # sunken areas: lists, logs, inputs
    seam: str  # borders and dividers
    text: str
    muted: str
    select: str
    loot: str  # rewards and claimed drops
    loot_bar: str
    twitch: str  # Twitch, as text on this background
    twitch_bar: str
    twitch_tint: str  # the watched channel's row
    kick_text: str  # Kick, as text on this background
    kick_bar: str
    ok: str
    warn: str
    danger: str
    link: str


PALETTES: dict[bool, Palette] = {
    # dark
    True: Palette(
        bg="#1D2026",
        card="#262A32",
        raised="#313641",
        well="#191C21",
        seam="#3A404B",
        text="#E6E2D8",
        muted="#959DAA",
        select="#3D4555",
        loot="#E6A93A",
        loot_bar="#E6A93A",
        twitch="#B28BFF",
        twitch_bar="#9146FF",
        twitch_tint="#342C47",
        kick_text="#6EF23A",
        kick_bar="#53FC18",
        ok="#72C277",
        warn="#E8913A",
        danger="#EF6461",
        link="#8CB8FF",
    ),
    # light
    False: Palette(
        bg="#E5E7EA",
        card="#F7F8F9",
        raised="#D8DCE2",
        well="#FFFFFF",
        seam="#BFC5CE",
        text="#1E2329",
        muted="#5B6370",
        select="#D5DAE2",
        loot="#9A6508",
        loot_bar="#D9971F",
        twitch="#6A2BD8",
        twitch_bar="#8A43F5",
        twitch_tint="#EDE4FC",
        kick_text="#1D7F08",
        kick_bar="#3CC70E",
        ok="#2E7D32",
        warn="#B05A00",
        danger="#C62828",
        link="#1F5FBF",
    ),
}
# messages starting with this are shown in the Kick tab's activity log
KICK_PREFIX = "[Kick]"
DISPLAY_FAMILY = "Barlow Semi Condensed"
DISPLAY_FAMILY_SEMIBOLD = "Barlow Semi Condensed SemiBold"
_fonts_loaded: bool = False


def load_bundled_fonts() -> None:
    """
    Make the bundled display font available to Tk, without installing it system-wide.
    Every failure is silently ignored - Tk then falls back to the default UI font.
    """
    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    font_paths = sorted(Path(resource_path("fonts")).glob("*.ttf"))
    for font_path in font_paths:
        try:
            if sys.platform == "win32":
                FR_PRIVATE = 0x10
                ctypes.windll.gdi32.AddFontResourceExW(str(font_path), FR_PRIVATE, 0)
            elif sys.platform == "darwin":
                core_text = ctypes.cdll.LoadLibrary(
                    "/System/Library/Frameworks/CoreText.framework/CoreText"
                )
                core_foundation = ctypes.cdll.LoadLibrary(
                    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
                )
                core_foundation.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
                core_foundation.CFURLCreateFromFileSystemRepresentation.argtypes = [
                    ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool
                ]
                core_text.CTFontManagerRegisterFontsForURL.argtypes = [
                    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p
                ]
                raw_path = str(font_path).encode("utf8")
                url = core_foundation.CFURLCreateFromFileSystemRepresentation(
                    None, raw_path, len(raw_path), False
                )
                kCTFontManagerScopeProcess = 1
                core_text.CTFontManagerRegisterFontsForURL(url, kCTFontManagerScopeProcess, None)
            else:
                import ctypes.util
                library = ctypes.util.find_library("fontconfig") or "libfontconfig.so.1"
                fontconfig = ctypes.CDLL(library)
                fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                fontconfig.FcConfigAppFontAddFile(None, str(font_path).encode("utf8"))
        except Exception:
            logger.debug(f"Unable to load the bundled font: {font_path.name}", exc_info=True)


def create_fonts(root: tk.Misc) -> dict[str, Font]:
    """
    The type scale. The display face is used for headings and figures only,
    body text stays in the platform's UI font for legibility.
    """
    families = set(font_families(root))
    body = nametofont("TkDefaultFont", root)
    body_family: str = body.actual("family")
    body_size: int = max(abs(int(body.actual("size"))), 9)
    if DISPLAY_FAMILY_SEMIBOLD in families:
        # Windows exposes the semi-bold weight as its own family
        heading = (DISPLAY_FAMILY_SEMIBOLD, "normal")
    elif DISPLAY_FAMILY in families:
        # fontconfig matches the closest available weight, the semi-bold
        heading = (DISPLAY_FAMILY, "normal")
    else:
        heading = (body_family, "bold")
    figures = (DISPLAY_FAMILY, "bold") if DISPLAY_FAMILY in families else (body_family, "bold")

    def font(family_weight: tuple[str, str], size: int, **kwargs: Any) -> Font:
        family, weight = family_weight
        return Font(root=root, family=family, size=size, weight=weight, **kwargs)  # type: ignore

    return {
        "body": Font(root=root, family=body_family, size=body_size),
        "body_bold": Font(root=root, family=body_family, size=body_size, weight="bold"),
        "small": Font(root=root, family=body_family, size=body_size - 1),
        "underlined": Font(root=root, family=body_family, size=body_size, underline=True),
        "monospaced": Font(root=root, family="Courier New", size=body_size),
        "brand": font(figures, 18),
        "tab": font(heading, 12),
        "platform_tab": font(figures, 17),
        "section": font(heading, 12),
        "card_title": font(figures, 16),
        "card_heading": font(heading, 16),
        "readout": font(figures, 40),
        "percent": font(figures, 20),
        "large": Font(root=root, family=body_family, size=body_size + 1),
        "arrow": Font(root=root, family=body_family, size=16),
    }


######################
# GUI ELEMENTS START #
######################


class _TKOutputHandler(logging.Handler):
    def __init__(self, output: GUIManager):
        super().__init__()
        self._output = output

    def emit(self, record):
        self._output.print(self.format(record))


class PlaceholderEntry(ttk.Entry):
    def __init__(
        self,
        master: ttk.Widget,
        *args: Any,
        placeholder: str,
        prefill: str = '',
        placeholdercolor: str = "grey60",
        **kwargs: Any,
    ):
        super().__init__(master, *args, **kwargs)
        self._prefill: str = prefill
        self._show: str = kwargs.get("show", '')
        self._text_color: str = kwargs.get("foreground", '')
        self._ph_color: str = placeholdercolor
        self._ph_text: str = placeholder
        self.bind("<FocusIn>", self._focus_in)
        self.bind("<FocusOut>", self._focus_out)
        if isinstance(self, ttk.Combobox):
            # only bind this for comboboxes
            self.bind("<<ComboboxSelected>>", self._combobox_select)
        self._ph: bool = False
        self._insert_placeholder()

    def _insert_placeholder(self) -> None:
        """
        If we're empty, insert a placeholder, set placeholder text color and make sure it's shown.
        If we're not empty, leave the box as is.
        """
        if not super().get():
            self._ph = True
            super().config(foreground=self._ph_color, show='')
            super().insert("end", self._ph_text)

    def _remove_placeholder(self) -> None:
        """
        If we've had a placeholder, clear the box and set normal text colour and show.
        """
        if self._ph:
            self._ph = False
            super().delete(0, "end")
            super().config(foreground=self._text_color, show=self._show)
            if self._prefill:
                super().insert("end", self._prefill)

    def _focus_in(self, event: tk.Event[PlaceholderEntry]) -> None:
        self._remove_placeholder()

    def _focus_out(self, event: tk.Event[PlaceholderEntry]) -> None:
        self._insert_placeholder()

    def _combobox_select(self, event: tk.Event[PlaceholderEntry]):
        # combobox clears and inserts the selected value internally, bypassing the insert method.
        # disable the placeholder flag and set the color here, so _focus_in doesn't clear the entry
        self._ph = False
        super().config(foreground=self._text_color, show=self._show)

    def _store_option(
        self, options: dict[str, object], name: str, attr: str, *, remove: bool = False
    ) -> None:
        if name in options:
            if remove:
                value = options.pop(name)
            else:
                value = options[name]
            setattr(self, attr, value)

    def configure(self, *args: Any, **kwargs: Any) -> Any:
        options: dict[str, Any] = {}
        if args and args[0] is not None:
            options.update(args[0])
        if kwargs:
            options.update(kwargs)
        self._store_option(options, "show", "_show")
        self._store_option(options, "foreground", "_text_color")
        self._store_option(options, "placeholder", "_ph_text", remove=True)
        self._store_option(options, "prefill", "_prefill", remove=True)
        self._store_option(options, "placeholdercolor", "_ph_color", remove=True)
        return super().configure(**kwargs)

    def config(self, *args: Any, **kwargs: Any) -> Any:
        # because 'config = configure' makes mypy complain
        self.configure(*args, **kwargs)

    def get(self) -> str:
        if self._ph:
            return ''
        return super().get()

    def insert(self, index: str | int, content: str) -> None:
        # when inserting into the entry externally, disable the placeholder flag
        if not content:
            # if an empty string was passed in
            return
        self._remove_placeholder()
        super().insert(index, content)

    def delete(self, first: str | int, last: str | int | None = None) -> None:
        super().delete(first, last)
        self._insert_placeholder()

    def clear(self) -> None:
        self.delete(0, "end")

    def replace(self, content: str) -> None:
        super().delete(0, "end")
        self.insert("end", content)


class PlaceholderCombobox(PlaceholderEntry, ttk.Combobox):
    pass


class PaddedListbox(tk.Listbox):
    def __init__(self, master: ttk.Widget, *args, padding: TK_PADDING = (0, 0, 0, 0), **kwargs):
        # we place the listbox inside a frame with the same background
        # this means we need to forward the 'grid' method to the frame, not the listbox
        self._frame = tk.Frame(master)
        self._frame.rowconfigure(0, weight=1)
        self._frame.columnconfigure(0, weight=1)
        super().__init__(self._frame)
        # mimic default listbox style with sunken relief and borderwidth of 1
        if "relief" not in kwargs:
            kwargs["relief"] = "sunken"
        if "borderwidth" not in kwargs:
            kwargs["borderwidth"] = 1
        self.configure(*args, padding=padding, **kwargs)

    def grid(self, *args, **kwargs):
        return self._frame.grid(*args, **kwargs)

    def grid_remove(self) -> None:
        return self._frame.grid_remove()

    def grid_info(self) -> tk._GridInfo:
        return self._frame.grid_info()

    def grid_forget(self) -> None:
        return self._frame.grid_forget()

    def configure(self, *args: Any, **kwargs: Any) -> Any:
        options: dict[str, Any] = {}
        if args and args[0] is not None:
            options.update(args[0])
        if kwargs:
            options.update(kwargs)
        # NOTE on processed options:
        # • relief is applied to the frame only
        # • background is copied, so that both listbox and frame change color
        # • borderwidth is applied to the frame only
        # bg is folded into background for easier processing
        if "bg" in options:
            options["background"] = options.pop("bg")
        frame_options = {}
        if "relief" in options:
            frame_options["relief"] = options.pop("relief")
        if "background" in options:
            frame_options["background"] = options["background"]  # copy
        if "borderwidth" in options:
            frame_options["borderwidth"] = options.pop("borderwidth")
        self._frame.configure(frame_options)
        # update padding
        if "padding" in options:
            padding: TK_PADDING = options.pop("padding")
            padx1: tk._ScreenUnits
            padx2: tk._ScreenUnits
            pady1: tk._ScreenUnits
            pady2: tk._ScreenUnits
            if not isinstance(padding, tuple) or len(padding) == 1:
                if isinstance(padding, tuple):
                    padding = padding[0]
                padx1 = padx2 = pady1 = pady2 = padding
            elif len(padding) == 2:
                padx1 = padx2 = padding[0]
                pady1 = pady2 = padding[1]
            elif len(padding) == 3:
                padx1, padx2 = padding[0], padding[1]
                pady1 = pady2 = padding[2]
            else:
                padx1, padx2, pady1, pady2 = padding
            super().grid(column=0, row=0, padx=(padx1, padx2), pady=(pady1, pady2), sticky="nsew")
        else:
            super().grid(column=0, row=0, sticky="nsew")
        # listbox uses flat relief to blend in with the inside of the frame
        options["relief"] = "flat"
        return super().configure(options)

    def config(self, *args: Any, **kwargs: Any) -> Any:
        # because 'config = configure' makes mypy complain
        self.configure(*args, **kwargs)

    def configure_theme(
        self, *, bg: str, fg: str, sel_bg: str, sel_fg: str, border: str | None = None
    ):
        # Apply basic colors for dark/light mode
        super().config(bg=bg, fg=fg, selectbackground=sel_bg, selectforeground=sel_fg)
        if border is not None:
            # a flat 1px border in the given color, instead of the sunken bevel
            self._frame.configure(
                background=bg,
                relief="flat",
                borderwidth=0,
                highlightthickness=1,
                highlightbackground=border,
                highlightcolor=border,
            )


class MouseOverLabel(ttk.Label):
    def __init__(self, *args, alt_text: str = '', reverse: bool = False, **kwargs) -> None:
        self._org_text: str = ''
        self._alt_text: str = ''
        self._alt_reverse: bool = reverse
        self._bind_enter: str | None = None
        self._bind_leave: str | None = None
        super().__init__(*args, **kwargs)
        self.configure(text=kwargs.get("text", ''), alt_text=alt_text, reverse=reverse)

    def _set_org(self, event: tk.Event[MouseOverLabel]):
        super().config(text=self._org_text)

    def _set_alt(self, event: tk.Event[MouseOverLabel]):
        super().config(text=self._alt_text)

    def configure(self, *args: Any, **kwargs: Any) -> Any:
        options: dict[str, Any] = {}
        if args and args[0] is not None:
            options.update(args[0])
        if kwargs:
            options.update(kwargs)
        applicable_options: set[str] = set((
            "text",
            "reverse",
            "alt_text",
        ))
        if applicable_options.intersection(options.keys()):
            # we need to pop some options, because they can't be passed down to the label,
            # as that will result in an error later down the line
            events_change: bool = False
            if "text" in options:
                if bool(self._org_text) != bool(options["text"]):
                    events_change = True
                self._org_text = options["text"]
            if "alt_text" in options:
                if bool(self._alt_text) != bool(options["alt_text"]):
                    events_change = True
                self._alt_text = options.pop("alt_text")
            if "reverse" in options:
                if bool(self._alt_reverse) != bool(options["reverse"]):
                    events_change = True
                self._alt_reverse = options.pop("reverse")
            if self._org_text and not self._alt_text:
                options["text"] = self._org_text
            elif (not self._org_text or self._alt_reverse) and self._alt_text:
                options["text"] = self._alt_text
            if events_change:
                if self._bind_enter is not None:
                    self.unbind(self._bind_enter)
                    self._bind_enter = None
                if self._bind_leave is not None:
                    self.unbind(self._bind_leave)
                    self._bind_leave = None
                if self._org_text and self._alt_text:
                    if self._alt_reverse:
                        self._bind_enter = self.bind("<Enter>", self._set_org)
                        self._bind_leave = self.bind("<Leave>", self._set_alt)
                    else:
                        self._bind_enter = self.bind("<Enter>", self._set_alt)
                        self._bind_leave = self.bind("<Leave>", self._set_org)
        return super().configure(options)

    def config(self, *args: Any, **kwargs: Any) -> Any:
        # because 'config = configure' makes mypy complain
        self.configure(*args, **kwargs)


class LinkLabel(ttk.Label):
    def __init__(self, *args, link: str, **kwargs) -> None:
        self._link: str = link
        # style provides font and foreground color
        if "style" not in kwargs:
            kwargs["style"] = "Link.TLabel"
        elif not kwargs["style"]:
            super().__init__(*args, **kwargs)
            return
        if "cursor" not in kwargs:
            kwargs["cursor"] = "hand2"
        if "padding" not in kwargs:
            # W, N, E, S
            kwargs["padding"] = (0, 2, 0, 2)
        super().__init__(*args, **kwargs)
        self.bind("<ButtonRelease-1>", lambda e: webopen(self._link))


class SelectMenu(tk.Menubutton, Generic[_T]):
    def __init__(
        self,
        master: tk.Misc,
        *args: Any,
        tearoff: bool = False,
        options: dict[str, _T],
        command: abc.Callable[[_T], Any] | None = None,
        default: str | None = None,
        relief: tk._Relief = "solid",
        background: str = "white",
        **kwargs: Any,
    ):
        width = max((len(k) for k in options.keys()), default=20)
        super().__init__(
            master, *args, background=background, relief=relief, width=width, **kwargs
        )
        self._menu_options: dict[str, _T] = options
        self._command = command
        self.menu = tk.Menu(self, tearoff=tearoff)
        self.config(menu=self.menu)
        for name in options.keys():
            self.menu.add_command(label=name, command=partial(self._select, name))
        if default is not None and default in self._menu_options:
            self.config(text=default)

    def _select(self, option: str) -> None:
        self.config(text=option)
        if self._command is not None:
            self._command(self._menu_options[option])

    def get(self) -> _T:
        return self._menu_options[self.cget("text")]


class SelectCombobox(ttk.Combobox):
    def __init__(
        self,
        master: tk.Misc,
        *args,
        width_offset: int = 0,
        width: int | None = None,
        textvariable: tk.StringVar,
        values: list[str] | tuple[str, ...],
        command: abc.Callable[[tk.Event[SelectCombobox]], None] | None = None,
        **kwargs,
    ) -> None:
        if width is None:
            font = Font(master, ttk.Style().lookup("TCombobox", "font"))
            # font.measure returns width in pixels, using '0' as the average character,
            # which is 6 pixels wide. We can convert it to width in characters by dividing.
            width = max(font.measure(v) // 6 + 1 for v in values)
        width += width_offset
        super().__init__(
            master,
            *args,
            width=width,
            values=values,
            state="readonly",
            exportselection=False,
            textvariable=textvariable,
            **kwargs,
        )
        if command is not None:
            self.bind("<<ComboboxSelected>>", command)


###########################################
# GUI ELEMENTS END / GUI DEFINITION START #
###########################################


class StatusBar:
    """
    The Twitch status line, shown in the header of the Twitch "now mining" card.
    """
    def __init__(self, manager: GUIManager, card: PlatformCard):
        self._var = card.status_var

    def update(self, text: str):
        self._var.set(text)

    def clear(self):
        self._var.set('')


class _WSEntry(TypedDict):
    status: str
    topics: int


class WebsocketStatus:
    """
    Technical details about the Twitch websocket connections. Lives on the Help tab.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self.frame = frame = ttk.LabelFrame(
            master, text=_("gui", "websocket", "name"), padding=(8, 4, 8, 8)
        )
        self._status_var = StringVar(frame)
        self._topics_var = StringVar(frame)
        ttk.Label(
            frame,
            text='\n'.join(
                _("gui", "websocket", "websocket").format(id=i)
                for i in range(1, MAX_WEBSOCKETS + 1)
            ),
            style="MS.TLabel",
        ).grid(column=0, row=0)
        ttk.Label(
            frame,
            textvariable=self._status_var,
            width=16,
            justify="left",
            style="MS.TLabel",
        ).grid(column=1, row=0)
        ttk.Label(
            frame,
            textvariable=self._topics_var,
            width=(DIGITS * 2 + 1),
            justify="right",
            style="MS.TLabel",
        ).grid(column=2, row=0)
        self._items: dict[int, _WSEntry | None] = {i: None for i in range(MAX_WEBSOCKETS)}
        self._update()

    def update(self, idx: int, status: str | None = None, topics: int | None = None):
        if status is None and topics is None:
            raise TypeError("You need to provide at least one of: status, topics")
        entry = self._items.get(idx)
        if entry is None:
            entry = self._items[idx] = _WSEntry(
                status=_("gui", "websocket", "disconnected"), topics=0
            )
        if status is not None:
            entry["status"] = status
        if topics is not None:
            entry["topics"] = topics
        self._update()

    def remove(self, idx: int):
        if idx in self._items:
            del self._items[idx]
            self._update()

    def _update(self):
        status_lines: list[str] = []
        topic_lines: list[str] = []
        for idx in range(MAX_WEBSOCKETS):
            if (item := self._items.get(idx)) is None:
                status_lines.append('')
                topic_lines.append('')
            else:
                status_lines.append(item["status"])
                topic_lines.append(f"{item['topics']:>{DIGITS}}/{WS_TOPICS_LIMIT}")
        self._status_var.set('\n'.join(status_lines))
        self._topics_var.set('\n'.join(topic_lines))


@dataclass
class LoginData:
    username: str
    password: str
    token: str


class LoginForm:
    """
    The Twitch account line, at the bottom of the Twitch "now mining" card.
    """
    def __init__(self, manager: GUIManager, card: PlatformCard):
        self._manager = manager
        frame = card.footer
        self._var = StringVar(frame)
        ttk.Label(
            frame, textvariable=self._var, style="CardMuted.TLabel"
        ).grid(column=0, row=0, sticky="w")
        # NOTE: These are kept for the legacy login flows, but aren't displayed
        self._login_entry = PlaceholderEntry(frame, placeholder=_("gui", "login", "username"))
        self._pass_entry = PlaceholderEntry(
            frame, placeholder=_("gui", "login", "password"), show='•'
        )
        self._token_entry = PlaceholderEntry(frame, placeholder=_("gui", "login", "twofa_code"))

        self._confirm = asyncio.Event()
        self._button = ttk.Button(
            frame, text=_("gui", "login", "button"), command=self._confirm.set, state="disabled"
        )
        self._button.grid(column=1, row=0, sticky="e")
        self.update(_("gui", "login", "logged_out"), None)

    def clear(self, login: bool = False, password: bool = False, token: bool = False):
        clear_all = not login and not password and not token
        if login or clear_all:
            self._login_entry.clear()
        if password or clear_all:
            self._pass_entry.clear()
        if token or clear_all:
            self._token_entry.clear()

    async def wait_for_login_press(self) -> None:
        self._confirm.clear()
        try:
            self._button.config(state="normal")
            await self._manager.coro_unless_closed(self._confirm.wait())
        finally:
            self._button.config(state="disabled")

    async def ask_login(self) -> LoginData:
        self.update(_("gui", "login", "required"), None)
        # ensure the window isn't hidden into tray when this runs
        self._manager.grab_attention(sound=False)
        while True:
            self._manager.print(_("gui", "login", "request"))
            await self.wait_for_login_press()
            login_data = LoginData(
                self._login_entry.get().strip(),
                self._pass_entry.get(),
                self._token_entry.get().strip(),
            )
            # basic input data validation: 3-25 characters in length, only ascii and underscores
            if (
                not 3 <= len(login_data.username) <= 25
                and re.match(r'^[a-zA-Z0-9_]+$', login_data.username)
            ):
                self.clear(login=True)
                continue
            if len(login_data.password) < 8:
                self.clear(password=True)
                continue
            if login_data.token and len(login_data.token) < 6:
                self.clear(token=True)
                continue
            return login_data

    async def ask_enter_code(self, page_url: URL, user_code: str) -> None:
        self.update(_("gui", "login", "required"), None)
        # ensure the window isn't hidden into tray when this runs
        self._manager.grab_attention(sound=False)
        self._manager.print(_("gui", "login", "request"))
        await self.wait_for_login_press()
        self._manager.print(f"Enter this code on the Twitch's device activation page: {user_code}")
        await asyncio.sleep(4)
        webopen(page_url)

    def update(self, status: str, user_id: int | None):
        if user_id is not None:
            text = _("gui", "card", "account_id").format(status=status, user_id=user_id)
        else:
            text = _("gui", "card", "account").format(status=status)
        self._var.set(text)


def format_duration(minutes: int, seconds: int = 0) -> str:
    hours, minutes = divmod(max(minutes, 0), 60)
    return f"{hours}:{minutes:02}:{seconds:02}"


class PlatformCard:
    """
    A "now mining" card for a single platform, shown on the main tab.

    The hero of the card is the time left on the current drop: everything else is quieter.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget, *, platform: str, title: str):
        self._manager = manager
        self.platform: str = platform
        style_prefix = platform.capitalize()
        self.frame = outer = ttk.Frame(master, style="Card.TFrame")
        outer.columnconfigure(0, weight=1)
        # the platform's color, as a stripe across the top of the card
        ttk.Frame(
            outer, style=f"{style_prefix}.Stripe.TFrame", height=4
        ).grid(column=0, row=0, sticky="ew")
        body = ttk.Frame(outer, style="Card.TFrame", padding=(16, 10, 16, 12))
        body.grid(column=0, row=1, sticky="nsew")
        outer.rowconfigure(1, weight=1)
        body.columnconfigure(0, weight=1)
        self.status_var = StringVar(body)
        self.game_var = StringVar(body)
        self.campaign_var = StringVar(body)
        self.reward_var = StringVar(body)
        self.remaining_var = StringVar(body)
        self.percent_var = StringVar(body)
        self.progress_var = DoubleVar(body)
        self.campaign_line_var = StringVar(body)
        self.campaign_progress_var = DoubleVar(body)
        # header: platform name and status
        header = ttk.Frame(body, style="Card.TFrame")
        header.grid(column=0, row=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        ttk.Label(
            header, text=title, style=f"{style_prefix}.CardTitle.TLabel"
        ).grid(column=0, row=0, sticky="w")
        ttk.Label(
            header, textvariable=self.status_var, style="CardMuted.TLabel", anchor="e"
        ).grid(column=1, row=0, sticky="e", padx=(12, 0))
        # game and campaign
        ttk.Label(
            body, textvariable=self.game_var, style="CardHeading.TLabel"
        ).grid(column=0, row=1, sticky="w", pady=(10, 0))
        ttk.Label(
            body, textvariable=self.campaign_var, style="CardMuted.TLabel"
        ).grid(column=0, row=2, sticky="w")
        # the reward being mined - this is the loot, so it's shown in gold
        ttk.Label(
            body, textvariable=self.reward_var, style="CardLoot.TLabel"
        ).grid(column=0, row=3, sticky="w", pady=(6, 0))
        # time left readout and the drop progress
        readout = ttk.Frame(body, style="Card.TFrame")
        readout.grid(column=0, row=4, sticky="ew", pady=(6, 0))
        readout.columnconfigure(1, weight=1)
        ttk.Label(
            readout, textvariable=self.remaining_var, style="Readout.TLabel"
        ).grid(column=0, row=0, sticky="sw")
        ttk.Label(
            readout, text=_("gui", "card", "left"), style="CardMuted.TLabel"
        ).grid(column=1, row=0, sticky="sw", padx=(8, 0), pady=(0, 8))
        ttk.Label(
            readout, textvariable=self.percent_var, style=f"{style_prefix}.Percent.TLabel"
        ).grid(column=2, row=0, sticky="se", pady=(0, 4))
        ttk.Progressbar(
            body,
            mode="determinate",
            length=240,
            maximum=1,
            variable=self.progress_var,
            style=f"{style_prefix}.Horizontal.TProgressbar",
        ).grid(column=0, row=5, sticky="ew")
        # campaign progress, quieter
        ttk.Label(
            body, textvariable=self.campaign_line_var, style="CardMuted.TLabel"
        ).grid(column=0, row=6, sticky="w", pady=(10, 2))
        ttk.Progressbar(
            body,
            mode="determinate",
            length=240,
            maximum=1,
            variable=self.campaign_progress_var,
            style="Loot.Thin.Horizontal.TProgressbar",
        ).grid(column=0, row=7, sticky="ew")
        # account footer
        ttk.Separator(body, orient="horizontal").grid(column=0, row=8, sticky="ew", pady=(12, 8))
        self.footer = ttk.Frame(body, style="Card.TFrame")
        self.footer.grid(column=0, row=9, sticky="ew")
        self.footer.columnconfigure(0, weight=1)
        self.clear()

    def clear(self) -> None:
        self.game_var.set(_("gui", "card", "nothing"))
        self.campaign_var.set(_("gui", "card", "nothing_hint"))
        self.reward_var.set('')
        self.remaining_var.set(format_duration(0))
        self.percent_var.set('')
        self.progress_var.set(0.0)
        self.campaign_line_var.set('')
        self.campaign_progress_var.set(0.0)

    def show(
        self,
        *,
        game: str,
        campaign: str,
        reward: str,
        progress: float,
        claimed: int,
        total: int,
        campaign_progress: float,
    ) -> None:
        self.game_var.set(game)
        self.campaign_var.set(campaign)
        self.reward_var.set(reward)
        self.progress_var.set(progress)
        self.percent_var.set(f"{progress:.0%}")
        self.campaign_progress_var.set(campaign_progress)
        self._claimed_total = (claimed, total)

    def set_times(self, drop_remaining: str, campaign_remaining: str) -> None:
        self.remaining_var.set(drop_remaining)
        claimed, total = getattr(self, "_claimed_total", (0, 0))
        self.campaign_line_var.set(
            _("gui", "card", "campaign_line").format(
                claimed=claimed, total=total, time=campaign_remaining
            )
        )


class CampaignProgress:
    """
    Drives the Twitch "now mining" card, including the seconds countdown.
    """
    ALMOST_DONE_SECONDS = 10

    def __init__(self, manager: GUIManager, card: PlatformCard):
        self._manager = manager
        self._card = card
        self._drop: TimedDrop | None = None
        self._seconds: int = 0
        self._timer_task: asyncio.Task[None] | None = None
        self.display(None)

    def _divmod(self, minutes: int) -> int:
        if self._seconds < 60 and minutes > 0:
            minutes -= 1
        return minutes

    def _update_time(self, seconds: int | None = None):
        if seconds is not None:
            self._seconds = seconds
        drop = self._drop
        if drop is not None:
            drop_minutes = drop.remaining_minutes
            campaign_minutes = drop.campaign.remaining_minutes
        else:
            drop_minutes = 0
            campaign_minutes = 0
        dseconds = self._seconds % 60
        self._card.set_times(
            format_duration(self._divmod(drop_minutes), dseconds),
            format_duration(self._divmod(campaign_minutes), dseconds),
        )

    async def _timer_loop(self):
        self._update_time(60)
        while self._seconds > 0:
            await asyncio.sleep(1)
            self._seconds -= 1
            self._update_time()
        self._timer_task = None

    def start_timer(self):
        if self._timer_task is None:
            if self._drop is None or self._drop.remaining_minutes <= 0:
                # if we're starting the timer at 0 drop minutes,
                # all we need is a single instant time update setting seconds to 60,
                # to avoid substracting a minute from campaign minutes
                self._update_time(60)
            else:
                self._timer_task = asyncio.create_task(self._timer_loop())

    def stop_timer(self):
        if self._timer_task is not None:
            self._timer_task.cancel()
            self._timer_task = None

    def minute_almost_done(self) -> bool:
        # already or almost done
        return self._timer_task is None or self._seconds <= self.ALMOST_DONE_SECONDS

    def display(self, drop: TimedDrop | None, *, countdown: bool = True, subone: bool = False):
        self._drop = drop
        self.stop_timer()
        if drop is None:
            # clear the drop display
            self._card.clear()
            return
        campaign = drop.campaign
        self._card.show(
            game=campaign.game.name,
            campaign=campaign.name,
            reward=drop.rewards_text(),
            progress=drop.progress,
            claimed=campaign.claimed_drops,
            total=campaign.total_drops,
            campaign_progress=campaign.progress,
        )
        if countdown:
            # restart our seconds update timer
            self.start_timer()
        elif subone:
            # display the current remaining time at 0 seconds (after substracting the minute)
            # this is because the watch loop will substract this minute
            # right after the first watch payload returns with a time update
            self._update_time(0)
        else:
            # display full time with no substracting
            self._update_time(60)


class ConsoleOutput:
    """
    The activity log. Claimed drops are highlighted in gold, Kick messages get a green marker.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.frame = frame = ttk.Frame(master, style="Card.TFrame", padding=(12, 10, 12, 12))
        frame.rowconfigure(1, weight=1)  # let the text expand
        frame.columnconfigure(0, weight=1)
        ttk.Label(
            frame, text=_("gui", "output"), style="CardSection.TLabel"
        ).grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 8))
        xscroll = ttk.Scrollbar(frame, orient="horizontal")
        yscroll = ttk.Scrollbar(frame, orient="vertical")
        self._text = tk.Text(
            frame,
            width=40,
            height=10,
            wrap="none",
            state="disabled",
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=6,
            highlightthickness=0,
            exportselection=False,
            xscrollcommand=xscroll.set,
            yscrollcommand=yscroll.set,
        )
        xscroll.config(command=self._text.xview)
        yscroll.config(command=self._text.yview)
        self._text.grid(column=0, row=1, sticky="nsew")
        xscroll.grid(column=0, row=2, sticky="ew")
        yscroll.grid(column=1, row=1, sticky="ns")
        # message prefixes that get highlighted
        self._loot_marker: str = _("status", "claimed_drop").split("{", 1)[0].strip()
        self._kick_marker: str = "[Kick]"

    def print(self, message: str):
        stamp = datetime.now().strftime("%X")
        text = self._text
        text.config(state="normal")
        for i, line in enumerate(message.split('\n')):
            text.insert("end", f"{stamp}  ", "stamp")
            if line.startswith(self._kick_marker):
                text.insert("end", self._kick_marker, "kick")
                line = line[len(self._kick_marker):]
            tags = ("loot",) if self._loot_marker and self._loot_marker in line else ()
            text.insert("end", f"{line}\n", tags)
        text.see("end")  # scroll to the newly added line
        text.config(state="disabled")

    def configure_theme(self, palette: Palette, fonts: dict[str, Font]):
        self._text.config(
            bg=palette.well,
            fg=palette.text,
            insertbackground=palette.text,
            selectbackground=palette.select,
            selectforeground=palette.text,
            font=fonts["body"],
        )
        self._text.tag_configure("stamp", foreground=palette.muted)
        self._text.tag_configure("loot", foreground=palette.loot, font=fonts["body_bold"])
        self._text.tag_configure("kick", foreground=palette.kick_text, font=fonts["body_bold"])


class _Buttons(TypedDict):
    frame: ttk.Frame
    switch: ttk.Button


class ChannelList:
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.frame = frame = ttk.Frame(master, style="Card.TFrame", padding=(12, 10, 12, 12))
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        ttk.Label(
            frame, text=_("gui", "channels", "name"), style="CardSection.TLabel"
        ).grid(column=0, row=0, sticky="w", pady=(0, 8))
        buttons_frame = ttk.Frame(frame, style="Card.TFrame")
        self._buttons: _Buttons = {
            "frame": buttons_frame,
            "switch": ttk.Button(
                buttons_frame,
                text=_("gui", "channels", "switch"),
                state="disabled",
                command=manager._twitch.state_change(State.CHANNEL_SWITCH),
            ),
        }
        buttons_frame.grid(column=0, row=0, columnspan=2, sticky="e", pady=(0, 8))
        self._buttons["switch"].grid(column=0, row=0)
        scroll = ttk.Scrollbar(frame, orient="vertical")
        self._table = table = ttk.Treeview(
            frame,
            # columns definition is updated by _add_column
            yscrollcommand=scroll.set,
        )
        scroll.config(command=table.yview)
        table.grid(column=0, row=1, sticky="nsew")
        scroll.grid(column=1, row=1, sticky="ns")
        self._font = Font(frame, manager._style.lookup("Treeview", "font"))
        self._const_width: set[str] = set()
        table.bind("<Button-1>", self._disable_column_resize)
        table.bind("<<TreeviewSelect>>", self._selected)
        self._add_column("#0", '', width=0)
        self._add_column(
            "channel", _("gui", "channels", "headings", "channel"), width=100, anchor='w'
        )
        self._add_column(
            "status",
            _("gui", "channels", "headings", "status"),
            width_template=[
                _("gui", "channels", "online"),
                _("gui", "channels", "pending"),
                _("gui", "channels", "offline"),
            ],
        )
        self._add_column("game", _("gui", "channels", "headings", "game"), width=50)
        self._add_column("drops", "🎁", width_template="✔")
        self._add_column(
            "viewers", _("gui", "channels", "headings", "viewers"), width_template="1234567"
        )
        self._add_column("acl_base", "📋", width_template="✔")
        # let the game column take up the remaining space
        table.column("game", stretch=True)
        self._channel_map: dict[str, Channel] = {}

    def _add_column(
        self,
        cid: str,
        name: str,
        *,
        anchor: tk._Anchor = "center",
        width: int | None = None,
        width_template: str | list[str] | None = None,
    ):
        table = self._table
        # NOTE: we don't do this for the icon column
        if cid != "#0":
            # we need to save the column settings and headings before modifying the columns...
            columns: tuple[str, ...] = table.cget("columns") or ()
            column_settings: dict[str, tuple[str, tk._Anchor, int, int]] = {}
            for s_cid in columns:
                s_column = table.column(s_cid)
                assert s_column is not None
                s_heading = table.heading(s_cid)
                assert s_heading is not None
                column_settings[s_cid] = (
                    s_heading["text"], s_heading["anchor"], s_column["width"], s_column["minwidth"]
                )
            # ..., then add the column
            table.config(columns=columns + (cid,))
            # ..., and then restore column settings and headings afterwards
            for s_cid, (s_name, s_anchor, s_width, s_minwidth) in column_settings.items():
                table.heading(s_cid, text=s_name, anchor=s_anchor)
                table.column(s_cid, minwidth=s_minwidth, width=s_width, stretch=False)
        # set heading and column settings for the new column
        if width_template is not None:
            if isinstance(width_template, str):
                width = self._measure(width_template)
            else:
                width = max((self._measure(template) for template in width_template), default=20)
            self._const_width.add(cid)
        assert width is not None
        table.heading(cid, text=name, anchor=anchor)
        table.column(cid, minwidth=width, width=width, stretch=False)

    def _disable_column_resize(self, event):
        if self._table.identify_region(event.x, event.y) == "separator":
            return "break"

    def _selected(self, event):
        selection = self._table.selection()
        if selection:
            self._buttons["switch"].config(state="normal")
        else:
            self._buttons["switch"].config(state="disabled")

    def _measure(self, text: str) -> int:
        # we need this because columns have 9-10 pixels of padding that cuts text off
        return self._font.measure(text) + 10

    def _redraw(self):
        # this forces a redraw that recalculates widget width
        self._table.event_generate("<<ThemeChanged>>")

    def _adjust_width(self, column: str, value: str):
        # causes the column to expand if the value's width is greater than the current width
        if column in self._const_width:
            return
        value_width = self._measure(value)
        curr_width = self._table.column(column, "width")
        if value_width > curr_width:
            self._table.column(column, width=value_width)
            self._redraw()

    def shrink(self):
        # causes the columns to shrink back after long values have been removed from it
        columns = self._table.cget("columns")
        iids = self._table.get_children()
        for column in columns:
            if column in self._const_width:
                continue
            if iids:
                # table has at least one item
                width = max(self._measure(self._table.set(i, column)) for i in iids)
                self._table.column(column, width=width)
            else:
                # no items - use minwidth
                minwidth = self._table.column(column, "minwidth")
                self._table.column(column, width=minwidth)
        self._redraw()

    def _set(self, iid: str, column: str, value: str):
        self._table.set(iid, column, value)
        self._adjust_width(column, value)

    def _insert(self, iid: str, values: dict[str, str]):
        to_insert: list[str] = []
        for cid in self._table.cget("columns"):
            value = values[cid]
            to_insert.append(value)
            self._adjust_width(cid, value)
        self._table.insert(parent='', index="end", iid=iid, values=to_insert)

    def configure_theme(self, palette: Palette) -> None:
        self._table.tag_configure(
            "watching", background=palette.twitch_tint, foreground=palette.text
        )
        self.shrink()

    def clear_watching(self):
        for iid in self._table.tag_has("watching"):
            self._table.item(iid, tags='')

    def set_watching(self, channel: Channel):
        self.clear_watching()
        iid = channel.iid
        self._table.item(iid, tags="watching")
        self._table.see(iid)

    def get_selection(self) -> Channel | None:
        if not self._channel_map:
            return None
        selection = self._table.selection()
        if not selection:
            return None
        return self._channel_map[selection[0]]

    def clear_selection(self):
        self._table.selection_set('')

    def clear(self):
        iids = self._table.get_children()
        self._table.delete(*iids)
        self._channel_map.clear()
        self.shrink()

    def display(self, channel: Channel, *, add: bool = False):
        iid = channel.iid
        if not add and iid not in self._channel_map:
            # the channel isn't on the list and we're not supposed to add it
            return
        # ACL-based
        acl_based = "✔" if channel.acl_based else "❌"
        # status
        if channel.online:
            status = _("gui", "channels", "online")
        elif channel.pending_online:
            status = _("gui", "channels", "pending")
        else:
            status = _("gui", "channels", "offline")
        # game
        game = str(channel.game or '')
        # drops
        drops = "✔" if channel.drops_enabled else "❌"
        # viewers
        viewers = ''
        if channel.viewers is not None:
            viewers = str(channel.viewers)
        if iid in self._channel_map:
            self._set(iid, "game", game)
            self._set(iid, "drops", drops)
            self._set(iid, "status", status)
            self._set(iid, "viewers", viewers)
            self._set(iid, "acl_base", acl_based)
        elif add:
            self._channel_map[iid] = channel
            self._insert(
                iid,
                {
                    "game": game,
                    "drops": drops,
                    "status": status,
                    "viewers": viewers,
                    "acl_base": acl_based,
                    "channel": channel.name,
                },
            )

    def remove(self, channel: Channel):
        iid = channel.iid
        del self._channel_map[iid]
        self._table.delete(iid)


class TrayIcon:
    TITLE = "VibeDropsMiner"

    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.icon: pystray.Icon | None = None  # type: ignore[unused-ignore]
        self._icon_images: dict[str, Image_module.Image] = {
            "pickaxe": Image_module.open(resource_path("icons/pickaxe.ico")),
            "active": Image_module.open(resource_path("icons/active.ico")),
            "idle": Image_module.open(resource_path("icons/idle.ico")),
            "error": Image_module.open(resource_path("icons/error.ico")),
            "maint": Image_module.open(resource_path("icons/maint.ico")),
        }
        self._icon_state: str = "pickaxe"
        self._button = ttk.Button(master, command=self.minimize, text=_("gui", "tray", "minimize"))

        # Hides Tray button for macOS
        if sys.platform != "darwin":
            self._button.grid(column=3, row=0, sticky="e")

    def __del__(self) -> None:
        self.stop()
        for icon_image in self._icon_images.values():
            icon_image.close()

    def _shorten(self, text: str, by_len: int, min_len: int) -> str:
        if (text_len := len(text)) <= min_len + 3 or by_len <= 0:
            # cannot shorten
            return text
        return text[:-min(by_len + 3, text_len - min_len)] + "..."

    def get_title(self, drop: TimedDrop | None) -> str:
        if drop is None:
            return self.TITLE
        campaign = drop.campaign
        title_parts: list[str] = [
            f"{self.TITLE}\n",
            f"{campaign.game.name}\n",
            drop.rewards_text(),
            f" {drop.progress:.1%} ({campaign.claimed_drops}/{campaign.total_drops})"
        ]
        min_len: int = 30
        max_len: int = 127
        missing_len = len(''.join(title_parts)) - max_len
        if missing_len > 0:
            # try shortening the reward text
            title_parts[2] = self._shorten(title_parts[2], missing_len, min_len)
            missing_len = len(''.join(title_parts)) - max_len
        if missing_len > 0:
            # try shortening the game name
            title_parts[1] = self._shorten(title_parts[1], missing_len, min_len)
            missing_len = len(''.join(title_parts)) - max_len
        if missing_len > 0:
            raise MinerException(f"Title couldn't be shortened: {''.join(title_parts)}")
        return ''.join(title_parts)

    def _start(self):
        loop = asyncio.get_running_loop()
        drop = self._manager.progress._drop

        # we need this because tray icon lives in a separate thread
        def bridge(func):
            return lambda: loop.call_soon_threadsafe(func)

        menu = pystray.Menu(
            pystray.MenuItem(_("gui", "tray", "show"), bridge(self.restore), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(_("gui", "tray", "quit"), bridge(self.quit)),
        )
        self.icon = pystray.Icon(
            "twitch_miner", self._icon_images[self._icon_state], self.get_title(drop), menu
        )
        # self.icon.run_detached()
        loop.run_in_executor(None, self.icon.run)

    def stop(self):
        if self.icon is not None:
            self.icon.stop()
            self.icon = None

    def quit(self):
        self._manager.close()

    def minimize(self):
        if sys.platform == "darwin":
            return
        if self.icon is None:
            self._start()
        else:
            self.icon.visible = True
        self._manager._root.withdraw()

    def restore(self):
        if self.icon is not None:
            # self.stop()
            self.icon.visible = False
        self._manager._root.deiconify()

    def notify(
        self, message: str, title: str | None = None, duration: float = 10
    ) -> asyncio.Task[None] | None:
        # do nothing if the user disabled notifications
        if not self._manager._twitch.settings.tray_notifications:
            return None
        if self.icon is not None:
            icon = self.icon  # nonlocal scope bind

            async def notifier():
                icon.notify(message, title)
                await asyncio.sleep(duration)
                icon.remove_notification()

            return asyncio.create_task(notifier())
        return None

    def update_title(self, drop: TimedDrop | None):
        if self.icon is not None:
            self.icon.title = self.get_title(drop)

    def change_icon(self, state: str):
        if state not in self._icon_images:
            raise ValueError("Invalid icon state")
        self._icon_state = state
        if self.icon is not None:
            self.icon.icon = self._icon_images[state]


class Notebook:
    def __init__(
        self, manager: GUIManager, master: ttk.Widget, *, row: int = 1, style: str = "TNotebook"
    ):
        self._nb = ttk.Notebook(master, style=style)
        self._nb.grid(column=0, row=row, sticky="nsew")
        master.rowconfigure(row, weight=1)
        master.columnconfigure(0, weight=1)
        # prevent entries from being selected after switching tabs
        self._nb.bind("<<NotebookTabChanged>>", lambda event: manager._root.focus_set())

    def add_tab(self, widget: ttk.Widget, *, name: str, **kwargs):
        kwargs.pop("text", None)
        if "sticky" not in kwargs:
            kwargs["sticky"] = "nsew"
        self._nb.add(widget, text=name, **kwargs)

    def set_tab_image(self, index: int, image: PhotoImage) -> None:
        self._nb.tab(index, image=image, compound="left")  # type: ignore[arg-type]

    def select(self, index: int) -> None:
        self._nb.select(index)

    def current_tab(self) -> int:
        return self._nb.index("current")

    def add_view_event(self, callback: abc.Callable[[tk.Event[ttk.Notebook]], Any]):
        self._nb.bind("<<NotebookTabChanged>>", callback, True)


class CampaignDisplay(TypedDict):
    frame: ttk.Frame
    status: ttk.Label


class InventoryOverview:
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self._cache: ImageCache = manager._cache
        self._settings: Settings = manager._twitch.settings
        self._filters = {
            "not_linked": IntVar(
                master, self._settings.priority_mode is PriorityMode.PRIORITY_ONLY
            ),
            "upcoming": IntVar(master, 1),
            "expired": IntVar(master, 0),
            "excluded": IntVar(master, 0),
            "finished": IntVar(master, 0),
        }
        manager.tabs.add_view_event(self._on_tab_switched)
        manager.twitch_tabs.add_view_event(self._on_tab_switched)
        # Filtering options
        filter_frame = ttk.LabelFrame(
            master, text=_("gui", "inventory", "filter", "name"), padding=(4, 0, 4, 4)
        )
        LABEL_SPACING = 20
        filter_frame.grid(column=0, row=0, columnspan=2, sticky="nsew")
        ttk.Label(
            filter_frame, text=_("gui", "inventory", "filter", "show"), padding=(0, 0, 10, 0)
        ).grid(column=0, row=0)
        icolumn = 0
        ttk.Checkbutton(
            filter_frame, variable=self._filters["not_linked"]
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Label(
            filter_frame,
            text=_("gui", "inventory", "filter", "not_linked"),
            padding=(0, 0, LABEL_SPACING, 0),
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Checkbutton(
            filter_frame, variable=self._filters["upcoming"]
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Label(
            filter_frame,
            text=_("gui", "inventory", "filter", "upcoming"),
            padding=(0, 0, LABEL_SPACING, 0),
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Checkbutton(
            filter_frame, variable=self._filters["expired"]
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Label(
            filter_frame,
            text=_("gui", "inventory", "filter", "expired"),
            padding=(0, 0, LABEL_SPACING, 0),
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Checkbutton(
            filter_frame, variable=self._filters["excluded"]
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Label(
            filter_frame,
            text=_("gui", "inventory", "filter", "excluded"),
            padding=(0, 0, LABEL_SPACING, 0),
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Checkbutton(
            filter_frame, variable=self._filters["finished"]
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Label(
            filter_frame,
            text=_("gui", "inventory", "filter", "finished"),
            padding=(0, 0, LABEL_SPACING, 0),
        ).grid(column=(icolumn := icolumn + 1), row=0)
        ttk.Button(
            filter_frame, text=_("gui", "inventory", "filter", "refresh"), command=self.refresh
        ).grid(column=(icolumn := icolumn + 1), row=0)
        # Inventory view
        self._canvas = tk.Canvas(master, scrollregion=(0, 0, 0, 0))
        self._canvas.grid(column=0, row=1, sticky="nsew")
        master.rowconfigure(1, weight=1)
        master.columnconfigure(0, weight=1)
        xscroll = ttk.Scrollbar(master, orient="horizontal", command=self._canvas.xview)
        xscroll.grid(column=0, row=2, sticky="ew")
        yscroll = ttk.Scrollbar(master, orient="vertical", command=self._canvas.yview)
        yscroll.grid(column=1, row=1, sticky="ns")
        self._canvas.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        self._canvas.bind("<Configure>", self._canvas_update)
        self._main_frame = ttk.Frame(self._canvas)
        self._canvas.bind(
            "<Enter>", lambda e: self._canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        )
        self._canvas.bind("<Leave>", lambda e: self._canvas.unbind_all("<MouseWheel>"))
        self._canvas.create_window(0, 0, anchor="nw", window=self._main_frame)
        self._campaigns: dict[DropsCampaign, CampaignDisplay] = {}
        self._drops: dict[str, ttk.Label] = {}
        # Loading spinner and empty state message, placed over the campaigns view
        self._overlay = ttk.Frame(master)
        self._spinner = tk.Canvas(
            self._overlay,
            width=self.SPINNER_SIZE,
            height=self.SPINNER_SIZE,
            highlightthickness=0,
            borderwidth=0,
        )
        pad = 4
        size = self.SPINNER_SIZE - pad
        self._spinner_track = self._spinner.create_oval(pad, pad, size, size, width=5)
        self._spinner_arc = self._spinner.create_arc(
            pad, pad, size, size, start=90, extent=100, style="arc", width=5
        )
        self._overlay_text = StringVar(master)
        ttk.Label(
            self._overlay,
            textvariable=self._overlay_text,
            style="Muted.TLabel",
            justify="center",
            wraplength=420,
        ).grid(column=0, row=1, pady=(12, 0))
        self._spin_task: asyncio.Task[None] | None = None
        self._loading: bool = False
        self._update_empty_state()

    SPINNER_SIZE = 56

    def configure_theme(self, *, palette: Palette):
        # Canvas background needs manual control, and no focus highlight border
        self._canvas.configure(bg=palette.bg, highlightthickness=0)
        self._spinner.configure(background=palette.bg)
        self._spinner.itemconfigure(self._spinner_track, outline=palette.seam)
        self._spinner.itemconfigure(self._spinner_arc, outline=palette.twitch_bar)

    # Loading spinner
    def start_loading(self, text: str) -> None:
        self._loading = True
        self._overlay_text.set(text)
        self._spinner.grid(column=0, row=0)
        self._overlay.place(in_=self._canvas, relx=0.5, rely=0.4, anchor="center")
        self._overlay.lift()
        if self._spin_task is None or self._spin_task.done():
            self._spin_task = asyncio.create_task(self._spin())

    def set_loading_text(self, text: str) -> None:
        if self._loading:
            self._overlay_text.set(text)

    def stop_loading(self) -> None:
        self._loading = False
        if self._spin_task is not None:
            self._spin_task.cancel()
            self._spin_task = None
        self._spinner.grid_remove()
        self._update_empty_state()

    async def _spin(self) -> None:
        angle = 90
        with suppress(tk.TclError):
            while True:
                angle = (angle - 12) % 360
                self._spinner.itemconfigure(self._spinner_arc, start=angle)
                await asyncio.sleep(0.04)

    def _update_empty_state(self, visible: int | None = None) -> None:
        """
        Shows a message over the campaigns view when there's nothing in it.
        """
        if self._loading:
            return
        if visible is None:
            visible = sum(
                bool(display["frame"].winfo_manager()) for display in self._campaigns.values()
            )
        if visible:
            self._overlay.place_forget()
            return
        if not self._settings.twitch_enabled:
            text = _("gui", "inventory", "empty", "twitch_disabled")
        elif not self._campaigns:
            text = _("gui", "inventory", "empty", "not_loaded")
        else:
            text = _("gui", "inventory", "empty", "filtered")
        self._overlay_text.set(text)
        self._spinner.grid_remove()
        self._overlay.place(in_=self._canvas, relx=0.5, rely=0.4, anchor="center")
        self._overlay.lift()

    def _update_visibility(self, campaign: DropsCampaign) -> bool:
        # True if the campaign is supposed to show, False makes it hidden.
        frame = self._campaigns[campaign]["frame"]
        not_linked = bool(self._filters["not_linked"].get())
        expired = bool(self._filters["expired"].get())
        excluded = bool(self._filters["excluded"].get())
        upcoming = bool(self._filters["upcoming"].get())
        finished = bool(self._filters["finished"].get())
        priority_only = self._settings.priority_mode is PriorityMode.PRIORITY_ONLY
        if (
            campaign.required_minutes > 0  # don't show sub-only campaigns
            and (not_linked or campaign.eligible)
            and (campaign.active or upcoming and campaign.upcoming or expired and campaign.expired)
            and (
                excluded or (
                    campaign.game.name not in self._settings.exclude
                    and not priority_only or campaign.game.name in self._settings.priority
                )
            )
            and (finished or not campaign.finished)
        ):
            frame.grid()
            return True
        frame.grid_remove()
        return False

    def _is_shown(self) -> bool:
        manager = self._manager
        return (
            manager.tabs.current_tab() == manager.TWITCH_TAB
            and manager.twitch_tabs.current_tab() == manager.INVENTORY_TAB
        )

    def _on_tab_switched(self, event: tk.Event[ttk.Notebook]) -> None:
        if self._is_shown():
            # refresh only if we're switching to the tab
            self.refresh()

    def get_status(self, campaign: DropsCampaign) -> tuple[str, str]:
        """
        Returns the status text and the label style to show it with.
        """
        if campaign.active:
            status_text: str = _("gui", "inventory", "status", "active")
            status_style: str = "CardOk.TLabel"
        elif campaign.upcoming:
            status_text = _("gui", "inventory", "status", "upcoming")
            status_style = "CardWarn.TLabel"
        else:
            status_text = _("gui", "inventory", "status", "expired")
            status_style = "CardDanger.TLabel"
        return (status_text, status_style)

    def refresh(self):
        visible: int = 0
        for campaign in self._campaigns:
            # status
            status_label = self._campaigns[campaign]["status"]
            status_text, status_style = self.get_status(campaign)
            status_label.config(text=status_text, style=status_style)
            # visibility
            visible += self._update_visibility(campaign)
        self._canvas_update()
        self._update_empty_state(visible)

    def _canvas_update(self, event: tk.Event[tk.Canvas] | None = None):
        self._canvas.update_idletasks()
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_mousewheel(self, event: tk.Event[tk.Misc]):
        delta = -1 if event.delta > 0 else 1
        state: int = event.state if isinstance(event.state, int) else 0
        if state & 1:
            scroll = self._canvas.xview_scroll
        else:
            scroll = self._canvas.yview_scroll
        scroll(delta, "units")

    async def add_campaign(self, campaign: DropsCampaign) -> None:
        campaign_frame = ttk.Frame(self._main_frame, style="Card.TFrame", padding=10)
        campaign_frame.grid(column=0, row=len(self._campaigns), sticky="nsew", pady=(0, 8))
        campaign_frame.rowconfigure(4, weight=1)
        campaign_frame.columnconfigure(1, weight=1)
        campaign_frame.columnconfigure(3, weight=10000)
        # Name
        ttk.Label(
            campaign_frame,
            text=f"{campaign.game.name}: {campaign.name}",
            takefocus=False,
            width=45,
            style="CardHeading.TLabel",
        ).grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 6))
        # Status
        status_text, status_style = self.get_status(campaign)
        status_label = ttk.Label(
            campaign_frame, text=status_text, takefocus=False, style=status_style
        )
        status_label.grid(column=1, row=1, sticky="w", padx=4)
        # NOTE: We have to save the campaign's frame and status before any awaits happen,
        # otherwise the len(self._campaigns) call may overwrite an existing frame,
        # if the campaigns are added concurrently.
        self._campaigns[campaign] = {
            "frame": campaign_frame,
            "status": status_label,
        }
        # Starts / Ends
        MouseOverLabel(
            campaign_frame,
            text=_("gui", "inventory", "ends").format(
                time=campaign.ends_at.astimezone().replace(microsecond=0, tzinfo=None)
            ),
            alt_text=_("gui", "inventory", "starts").format(
                time=campaign.starts_at.astimezone().replace(microsecond=0, tzinfo=None)
            ),
            reverse=campaign.upcoming,
            takefocus=False,
            style="Card.TLabel",
        ).grid(column=1, row=2, sticky="w", padx=4)
        # Linking status
        if campaign.eligible:
            ttk.Label(
                campaign_frame,
                text=_("gui", "inventory", "status", "linked"),
                takefocus=False,
                style="CardOk.TLabel",
            ).grid(column=1, row=3, sticky="w", padx=4)
        else:
            LinkLabel(
                campaign_frame,
                link=campaign.link_url,
                text=_("gui", "inventory", "status", "not_linked"),
                takefocus=False,
                padding=0,
                style="CardDangerLink.TLabel",
            ).grid(column=1, row=3, sticky="w", padx=4)
        # ACL channels
        acl = campaign.allowed_channels
        if acl:
            if len(acl) <= 5:
                allowed_text: str = '\n'.join(ch.name for ch in acl)
            else:
                allowed_text = '\n'.join(ch.name for ch in acl[:4])
                allowed_text += (
                    f"\n{_('gui', 'inventory', 'and_more').format(amount=len(acl) - 4)}"
                )
        else:
            allowed_text = _("gui", "inventory", "all_channels")
        ttk.Label(
            campaign_frame,
            text=f"{_('gui', 'inventory', 'allowed_channels')}\n{allowed_text}",
            takefocus=False,
            style="CardMuted.TLabel",
        ).grid(column=1, row=4, sticky="nw", padx=4, pady=(6, 0))
        # Image
        campaign_image = await self._cache.get(campaign.image_url, size=(108, 144))
        ttk.Label(
            campaign_frame, image=campaign_image, style="Card.TLabel"
        ).grid(column=0, row=1, rowspan=4)
        # Drops separator
        ttk.Separator(
            campaign_frame, orient="vertical", takefocus=False
        ).grid(column=2, row=0, rowspan=5, sticky="ns")
        # Drops display
        drops_row = ttk.Frame(campaign_frame, style="Card.TFrame")
        drops_row.grid(column=3, row=0, rowspan=5, sticky="nsew", padx=(10, 0))
        drops_row.rowconfigure(0, weight=1)
        for i, drop in enumerate(campaign.drops):
            drop_frame = ttk.Frame(drops_row, style="Well.TFrame", padding=8)
            drop_frame.grid(column=i, row=0, padx=4)
            benefits_frame = ttk.Frame(drop_frame, style="Well.TFrame")
            benefits_frame.grid(column=0, row=0)
            benefit_images: list[PhotoImage] = await asyncio.gather(
                *(self._cache.get(benefit.image_url, (80, 80)) for benefit in drop.benefits)
            )
            for i, benefit, image in zip(range(len(drop.benefits)), drop.benefits, benefit_images):
                ttk.Label(
                    benefits_frame,
                    text=benefit.name,
                    image=image,
                    compound="bottom",
                    style="Well.TLabel",
                ).grid(column=i, row=0, padx=5)
            self._drops[drop.id] = label = ttk.Label(
                drop_frame, justify=tk.CENTER, style="Well.TLabel"
            )
            self.update_progress(drop, label)
            label.grid(column=0, row=1)
        if self._is_shown():
            self._update_visibility(campaign)
            self._canvas_update()

    def clear(self) -> None:
        for child in self._main_frame.winfo_children():
            child.destroy()
        self._drops.clear()
        self._campaigns.clear()
        self._update_empty_state(0)

    def update_progress(self, drop: TimedDrop, label: ttk.Label) -> None:
        progress_text: str
        progress_style: str = "Well.TLabel"
        if drop.is_claimed:
            # claimed drops are loot - gold
            progress_style = "WellLoot.TLabel"
            progress_text = _("gui", "inventory", "status", "claimed")
        elif drop.can_claim:
            progress_style = "WellWarn.TLabel"
            progress_text = _("gui", "inventory", "status", "ready_to_claim")
        elif drop.current_minutes or drop.can_earn():
            progress_text = _("gui", "inventory", "percent_progress").format(
                percent=f"{drop.progress:3.1%}",
                minutes=drop.required_minutes,
            )
            if drop.ends_at < drop.campaign.ends_at:
                # this drop becomes unavailable earlier than the campaign ends
                progress_text += '\n' + _("gui", "inventory", "ends").format(
                    time=drop.ends_at.astimezone().replace(microsecond=0, tzinfo=None)
                )
        else:
            if drop.required_minutes > 0:
                progress_text = _("gui", "inventory", "minutes_progress").format(
                    minutes=drop.required_minutes
                )
            else:
                # required_minutes is zero for subscription-based drops
                progress_text = ''
            if datetime.now(timezone.utc) < drop.starts_at > drop.campaign.starts_at:
                # this drop can only be earned later than the campaign start
                progress_text += '\n' + _("gui", "inventory", "starts").format(
                    time=drop.starts_at.astimezone().replace(microsecond=0, tzinfo=None)
                )
            elif drop.ends_at < drop.campaign.ends_at:
                # this drop becomes unavailable earlier than the campaign ends
                progress_text += '\n' + _("gui", "inventory", "ends").format(
                    time=drop.ends_at.astimezone().replace(microsecond=0, tzinfo=None)
                )
        label.config(text=progress_text, style=progress_style)

    def update_drop(self, drop: TimedDrop) -> None:
        label = self._drops.get(drop.id)
        if label is None:
            return
        self.update_progress(drop, label)


def proxy_validate(entry: PlaceholderEntry, settings: Settings) -> bool:
    raw_url = entry.get().strip()
    entry.replace(raw_url)
    url = URL(raw_url)
    valid = url.host is not None and url.port is not None
    if not valid:
        entry.clear()
        url = URL()
    settings.proxy = url
    return valid


class _SettingsVars(TypedDict):
    tray: IntVar
    twitch_enabled: IntVar
    proxy: StringVar
    autostart: IntVar
    dark_mode: IntVar
    language: StringVar
    priority_mode: StringVar
    tray_notifications: IntVar
    enable_badges_emotes: IntVar
    available_drops_check: IntVar


class SettingsPanel:
    AUTOSTART_NAME: str = "VibeDropsMiner"
    AUTOSTART_KEY: str = "HKCU/Software/Microsoft/Windows/CurrentVersion/Run"

    @cached_property
    def PRIORITY_MODES(self) -> dict[PriorityMode, str]:
        # NOTE: Translation calls have to be deferred here,
        # to allow changing the language before the settings panel is initialized.
        return {
            PriorityMode.PRIORITY_ONLY: _("gui", "settings", "priority_modes", "priority_only"),
            PriorityMode.ENDING_SOONEST: _("gui", "settings", "priority_modes", "ending_soonest"),
            PriorityMode.LOW_AVBL_FIRST: _(
                "gui", "settings", "priority_modes", "low_availability"
            ),
        }

    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self._settings: Settings = manager._twitch.settings
        priority_mode = self._settings.priority_mode
        if priority_mode not in self.PRIORITY_MODES:
            priority_mode = PriorityMode.PRIORITY_ONLY
            self._settings.priority_mode = priority_mode
        self._vars: _SettingsVars = {
            "autostart": IntVar(master, 0),
            "language": StringVar(master, _.current),
            "proxy": StringVar(master, str(self._settings.proxy)),
            "tray": IntVar(master, self._settings.autostart_tray),
            "dark_mode": IntVar(master, int(self._settings.dark_mode)),
            "priority_mode": StringVar(master, self.PRIORITY_MODES[priority_mode]),
            "tray_notifications": IntVar(master, self._settings.tray_notifications),
            "enable_badges_emotes": IntVar(
                master, int(self._settings.enable_badges_emotes)
            ),
            "available_drops_check": IntVar(
                master, int(self._settings.available_drops_check)
            ),
            "twitch_enabled": IntVar(master, int(self._settings.twitch_enabled)),
        }
        self._game_names: set[str] = set()
        master.rowconfigure(0, weight=1)
        master.columnconfigure(0, weight=1)
        # use a frame to center the content within the tab
        center_frame = ttk.Frame(master)
        center_frame.grid(column=0, row=0, sticky="n", pady=(8, 0))

        # General section
        general_frame = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "settings", "general", "name")
        )
        general_frame.grid(column=0, row=0, sticky="nsew")
        # use another frame to center the options within the section
        # NOTE: this can be adjusted or removed later on if more options were to be added
        general_frame.rowconfigure(0, weight=1)
        general_frame.columnconfigure(0, weight=1)
        general_center = ttk.Frame(general_frame)
        general_center.grid(column=0, row=0)

        # language frame
        language_frame = ttk.Frame(general_center)
        language_frame.grid(column=0, row=0)
        ttk.Label(language_frame, text="Language 🌐 (requires restart): ").grid(column=0, row=0)
        SelectCombobox(
            language_frame,
            values=list(_.languages),
            textvariable=self._vars["language"],
            command=lambda e: setattr(self._settings, "language", self._vars["language"].get()),
        ).grid(column=1, row=0)

        # checkboxes frame
        checkboxes_frame = ttk.Frame(general_center)
        checkboxes_frame.grid(column=0, row=1)
        ttk.Label(
            checkboxes_frame, text=_("gui", "settings", "general", "autostart")
        ).grid(column=0, row=(irow := 0), sticky="e")
        ttk.Checkbutton(
            checkboxes_frame, variable=self._vars["autostart"], command=self.update_autostart
        ).grid(column=1, row=irow, sticky="w")
        self._vars["autostart"].set(self._query_autostart())
        if sys.platform != "darwin":
            ttk.Label(
                checkboxes_frame, text=_("gui", "settings", "general", "tray")
            ).grid(column=0, row=(irow := irow + 1), sticky="e")
            ttk.Checkbutton(
                checkboxes_frame, variable=self._vars["tray"], command=self.update_autostart
            ).grid(column=1, row=irow, sticky="w")
            ttk.Label(
                checkboxes_frame, text=_("gui", "settings", "general", "tray_notifications")
            ).grid(column=0, row=(irow := irow + 1), sticky="e")
            ttk.Checkbutton(
                checkboxes_frame,
                variable=self._vars["tray_notifications"],
                command=lambda: setattr(
                    self._settings,
                    "tray_notifications",
                    bool(self._vars["tray_notifications"].get()),
                ),
            ).grid(column=1, row=irow, sticky="w")
        ttk.Label(
            checkboxes_frame, text=_("gui", "settings", "general", "dark_mode")
        ).grid(column=0, row=(irow := irow + 1), sticky="e")
        ttk.Checkbutton(
            checkboxes_frame,
            variable=self._vars["dark_mode"],
            command=self.update_dark_mode,
        ).grid(column=1, row=irow, sticky="w")
        ttk.Label(
            checkboxes_frame, text=_("gui", "settings", "general", "priority_mode")
        ).grid(column=0, row=(irow := irow + 1), sticky="e")
        SelectCombobox(
            checkboxes_frame,
            command=self.priority_mode,
            textvariable=self._vars["priority_mode"],
            values=list(self.PRIORITY_MODES.values()),
        ).grid(column=1, row=irow, sticky="w")
        ttk.Label(
            checkboxes_frame, text=_("gui", "settings", "general", "twitch_enabled")
        ).grid(column=0, row=(irow := irow + 1), sticky="e")
        ttk.Checkbutton(
            checkboxes_frame,
            variable=self._vars["twitch_enabled"],
            command=self.update_twitch_enabled,
        ).grid(column=1, row=irow, sticky="w")

        # proxy frame
        proxy_frame = ttk.Frame(general_center)
        proxy_frame.grid(column=0, row=2)
        ttk.Label(proxy_frame, text=_("gui", "settings", "general", "proxy")).grid(column=0, row=0)
        self._proxy = PlaceholderEntry(
            proxy_frame,
            width=37,
            validate="focusout",
            prefill="http://",
            textvariable=self._vars["proxy"],
            placeholder="http://username:password@address:port",
        )
        self._proxy.config(validatecommand=partial(proxy_validate, self._proxy, self._settings))
        self._proxy.grid(column=0, row=1)

        # Advanced section
        advanced_frame = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "settings", "advanced", "name")
        )
        advanced_frame.grid(column=0, row=1, sticky="nsew")
        advanced_frame.columnconfigure(0, weight=1)
        advanced_frame.rowconfigure(0, weight=1)
        advanced_center = ttk.Frame(advanced_frame)
        advanced_center.grid(column=0, row=0)

        # Warning message
        ttk.Label(
            advanced_center, text=_("gui", "settings", "advanced", "warning"), style="Danger.TLabel"
        ).grid(column=0, row=(irow := 0), columnspan=2)
        ttk.Label(
            advanced_center,
            text=_("gui", "settings", "advanced", "warning_text"),
            style="Warn.TLabel",
        ).grid(column=0, row=(irow := irow + 1), columnspan=2)
        # Toggles for badges and emotes, and available drops check
        ttk.Label(
            advanced_center, text=_("gui", "settings", "advanced", "enable_badges_emotes")
        ).grid(column=0, row=(irow := irow + 1), sticky="e")
        ttk.Checkbutton(
            advanced_center,
            variable=self._vars["enable_badges_emotes"],
            command=lambda: setattr(
                self._settings,
                "enable_badges_emotes",
                bool(self._vars["enable_badges_emotes"].get()),
            ),
        ).grid(column=1, row=irow, sticky="w")
        ttk.Label(
            advanced_center, text=_("gui", "settings", "advanced", "available_drops_check")
        ).grid(column=0, row=(irow := irow + 1), sticky="e")
        ttk.Checkbutton(
            advanced_center,
            variable=self._vars["available_drops_check"],
            command=lambda: setattr(
                self._settings,
                "available_drops_check",
                bool(self._vars["available_drops_check"].get()),
            ),
        ).grid(column=1, row=irow, sticky="w")

        # Priority section
        priority_frame = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "settings", "priority")
        )
        priority_frame.grid(column=1, row=0, rowspan=2, sticky="nsew")
        self._priority_entry = PlaceholderCombobox(
            priority_frame, placeholder=_("gui", "settings", "game_name"), width=30
        )
        self._priority_entry.grid(column=0, row=0, sticky="ew")
        priority_frame.columnconfigure(0, weight=1)
        ttk.Button(
            priority_frame, text="➕", command=self.priority_add, width=3, style="Large.TButton"
        ).grid(column=1, row=0, sticky="nsew")
        self._priority_list = PaddedListbox(
            priority_frame,
            height=12,
            padding=(1, 0),
            activestyle="none",
            selectmode="single",
            highlightthickness=0,
            exportselection=False,
        )
        self._priority_list.grid(column=0, row=1, rowspan=5, sticky="nsew")
        self._priority_list.insert("end", *self._settings.priority)
        weight_scale: int = 5
        ttk.Button(  # Move to top
            priority_frame,
            width=2,
            text="⇈",
            style="Arrow.TButton",
            command=partial(self.priority_move, MAX_INT),
        ).grid(column=1, row=1, sticky="nsew")
        priority_frame.rowconfigure(1, weight=1)
        ttk.Button(  # Move up
            priority_frame,
            width=2,
            text="↑",
            style="Arrow.TButton",
            command=partial(self.priority_move, 1),
        ).grid(column=1, row=2, sticky="nsew")
        priority_frame.rowconfigure(2, weight=weight_scale)
        ttk.Button(  # Move down
            priority_frame,
            width=2,
            text="↓",
            style="Arrow.TButton",
            command=partial(self.priority_move, -1),
        ).grid(column=1, row=3, sticky="nsew")
        priority_frame.rowconfigure(3, weight=weight_scale)
        ttk.Button(  # Move to bottom
            priority_frame,
            width=2,
            text="⇊",
            style="Arrow.TButton",
            command=partial(self.priority_move, -MAX_INT),
        ).grid(column=1, row=4, sticky="nsew")
        priority_frame.rowconfigure(4, weight=1)
        ttk.Button(
            priority_frame, text="❌", command=self.priority_delete, width=3, style="Large.TButton"
        ).grid(column=1, row=5, sticky="nsew")
        priority_frame.rowconfigure(5, weight=1)

        # Exclude section
        exclude_frame = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "settings", "exclude")
        )
        exclude_frame.grid(column=2, row=0, rowspan=2, sticky="nsew")
        self._exclude_entry = PlaceholderCombobox(
            exclude_frame, placeholder=_("gui", "settings", "game_name"), width=26
        )
        self._exclude_entry.grid(column=0, row=0, sticky="ew")
        ttk.Button(
            exclude_frame, text="➕", command=self.exclude_add, width=3, style="Large.TButton"
        ).grid(column=1, row=0)
        self._exclude_list = PaddedListbox(
            exclude_frame,
            height=12,
            padding=(1, 0),
            activestyle="none",
            selectmode="single",
            highlightthickness=0,
            exportselection=False,
        )
        self._exclude_list.grid(column=0, row=1, columnspan=2, sticky="nsew")
        exclude_frame.rowconfigure(1, weight=1)
        # insert them alphabetically
        self._exclude_list.insert("end", *sorted(self._settings.exclude))
        ttk.Button(
            exclude_frame, text="❌", command=self.exclude_delete, width=3, style="Large.TButton"
        ).grid(column=0, row=2, columnspan=2, sticky="nsew")

        # Reload button
        reload_frame = ttk.Frame(center_frame)
        reload_frame.grid(column=0, row=2, columnspan=3, pady=4)
        ttk.Label(reload_frame, text=_("gui", "settings", "reload_text")).grid(column=0, row=0)
        ttk.Button(
            reload_frame,
            text=_("gui", "settings", "reload"),
            command=self._manager._twitch.state_change(State.INVENTORY_FETCH),
        ).grid(column=1, row=0)

    def clear_selection(self) -> None:
        self._priority_list.selection_clear(0, "end")
        self._exclude_list.selection_clear(0, "end")

    def update_dark_mode(self) -> None:
        self._settings.dark_mode = bool(self._vars["dark_mode"].get())
        self._manager.apply_theme(self._settings.dark_mode)

    def _get_self_path(self) -> str:
        # NOTE: we need double quotes in case the path contains spaces
        return f'"{SELF_PATH.resolve()!s}"'

    def _get_autostart_path(self) -> str:
        flags: list[str] = []
        # if applicable, include the current logging level as well
        for lvl_idx, lvl_value in LOGGING_LEVELS.items():
            if lvl_value == self._settings.logging_level:
                if lvl_idx > 0:
                    flags.append(f"-{'v' * lvl_idx}")
                break
        if self._vars["tray"].get():
            flags.append("--tray")
        if not IS_PACKAGED:
            # non-packaged autostart has to be done through the venv path pythonw
            return f"\"{SCRIPTS_PATH / 'pythonw'!s}\" {self._get_self_path()} {' '.join(flags)}"
        return f"{self._get_self_path()} {' '.join(flags)}"

    def _get_linux_autostart_filepath(self) -> Path:
        autostart_folder: Path = Path("~/.config/autostart").expanduser()
        if (config_home := os.environ.get("XDG_CONFIG_HOME")) is not None:
            config_autostart: Path = Path(config_home, "autostart").expanduser()
            if config_autostart.exists():
                autostart_folder = config_autostart
        return autostart_folder / f"{self.AUTOSTART_NAME}.desktop"

    def _get_mac_autostart_filepath(self) -> Path:
        return Path(
            Path.home(), f"Library/LaunchAgents/com.devilxd.{self.AUTOSTART_NAME.lower()}.plist"
        )

    def _query_autostart(self) -> bool:
        if sys.platform == "win32":
            with RegistryKey(self.AUTOSTART_KEY, read_only=True) as key:
                try:
                    value_type, value = key.get(self.AUTOSTART_NAME)
                except ValueNotFound:
                    return False
                # TODO: Consider deleting the old value to avoid autostart errors
                return (
                    value_type is ValueType.REG_SZ
                    and self._get_self_path() in value
                )
        elif sys.platform == "linux":
            autostart_file: Path = self._get_linux_autostart_filepath()
            if not autostart_file.exists():
                return False
            with autostart_file.open('r', encoding="utf8") as file:
                # TODO: Consider deleting the old file to avoid autostart errors
                return self._get_self_path() in file.read()
        elif sys.platform == "darwin":
            plist_file = self._get_mac_autostart_filepath()
            if not plist_file.exists():
                return False
            with plist_file.open('r', encoding="utf8") as file:
                return str(SELF_PATH.resolve()) in file.read()

    def update_autostart(self) -> None:
        enabled = bool(self._vars["autostart"].get())
        self._settings.autostart_tray = bool(self._vars["tray"].get())
        if sys.platform == "win32":
            if enabled:
                with RegistryKey(self.AUTOSTART_KEY) as key:
                    key.set(
                        self.AUTOSTART_NAME,
                        ValueType.REG_SZ,
                        self._get_autostart_path(),
                    )
            else:
                with RegistryKey(self.AUTOSTART_KEY) as key:
                    key.delete(self.AUTOSTART_NAME, silent=True)
        elif sys.platform == "linux":
            autostart_file: Path = self._get_linux_autostart_filepath()
            if enabled:
                file_contents: str = dedent(
                    f"""
                    [Desktop Entry]
                    Type=Application
                    Name=VibeDropsMiner
                    Description=Mine timed drops on Twitch and Kick
                    Exec=sh -c '{self._get_autostart_path()}'
                    """
                )
                with autostart_file.open('w', encoding="utf8") as file:
                    file.write(file_contents)
            else:
                autostart_file.unlink(missing_ok=True)
        elif sys.platform == "darwin":
            plist_file = self._get_mac_autostart_filepath()

            if enabled:
                command_parts = shlex.split(self._get_autostart_path())
                plist_data = {
                    "Label": f"com.devilxd.{self.AUTOSTART_NAME.lower()}",
                    "ProgramArguments": command_parts,
                    "RunAtLoad": True,
                }
                plist_file.parent.mkdir(parents=True, exist_ok=True)
                with plist_file.open("wb") as file:
                    plistlib.dump(plist_data, file)
            else:
                plist_file.unlink(missing_ok=True)

    def update_excluded_choices(self) -> None:
        self._exclude_entry.config(
            values=sorted(self._game_names.difference(self._settings.exclude))
        )

    def update_priority_choices(self) -> None:
        self._priority_entry.config(
            values=sorted(self._game_names.difference(self._settings.priority))
        )

    def set_games(self, games: set[Game]) -> None:
        self._game_names.update(game.name for game in games)
        self.update_excluded_choices()
        self.update_priority_choices()

    def priority_add(self) -> None:
        game_name: str = self._priority_entry.get()
        if not game_name:
            # prevent adding empty strings
            return
        self._priority_entry.clear()
        # add it preventing duplicates
        try:
            existing_idx: int = self._settings.priority.index(game_name)
        except ValueError:
            # not there, add it
            self._priority_list.insert("end", game_name)
            self._priority_list.see("end")
            self._settings.priority.append(game_name)
            self._settings.alter()
            self.update_priority_choices()
        else:
            # already there, set the selection on it
            self._priority_list.selection_set(existing_idx)
            self._priority_list.see(existing_idx)

    def _priority_idx(self) -> int | None:
        selection: tuple[int, ...] = self._priority_list.curselection()
        if not selection:
            return None
        return selection[0]

    def priority_move(self, amount: int) -> None:
        # amount > 0 = up, amount < 0 = down
        idx: int | None = self._priority_idx()
        max_idx: int = self._priority_list.size() - 1
        if (
            idx is None
            or amount == 0
            or amount > 0 and idx == 0
            or amount < 0 and idx == max_idx
        ):
            return
        insert_idx: int = idx - amount
        if insert_idx <= 0:
            insert_idx = 0
        elif insert_idx >= max_idx:
            insert_idx = max_idx

        item: str = self._priority_list.get(idx)
        self._priority_list.delete(idx)
        self._priority_list.insert(insert_idx, item)
        # reselect the item and scroll the list if needed
        self._priority_list.selection_set(insert_idx)
        self._priority_list.see(insert_idx)
        # update the underlying settings list too
        self._settings.priority.pop(idx)
        self._settings.priority.insert(insert_idx, item)
        self._settings.alter()

    def priority_delete(self) -> None:
        idx: int | None = self._priority_idx()
        if idx is None:
            return
        self._priority_list.delete(idx)
        del self._settings.priority[idx]
        self._settings.alter()
        self.update_priority_choices()

    def update_twitch_enabled(self) -> None:
        self._settings.twitch_enabled = bool(self._vars["twitch_enabled"].get())
        # restart the Twitch side of the miner, so it can start or stop
        self._manager._twitch.change_state(State.RESTART)

    def priority_mode(self, event: tk.Event[ttk.Combobox]) -> None:
        mode_name: str = self._vars["priority_mode"].get()
        for value, name in self.PRIORITY_MODES.items():
            if mode_name == name:
                self._settings.priority_mode = value
                break

    def exclude_add(self) -> None:
        game_name: str = self._exclude_entry.get()
        if not game_name:
            # prevent adding empty strings
            return
        self._exclude_entry.clear()
        if game_name not in self._settings.exclude:
            self._settings.exclude.add(game_name)
            self._settings.alter()
            self.update_excluded_choices()
            # insert it alphabetically
            for i, item in enumerate(self._exclude_list.get(0, "end")):
                if game_name < item:
                    self._exclude_list.insert(i, game_name)
                    self._exclude_list.see(i)
                    break
            else:
                self._exclude_list.insert("end", game_name)
                self._exclude_list.see("end")
        else:
            # it was already there, select it
            for i, item in enumerate(self._exclude_list.get(0, "end")):
                if item == game_name:
                    existing_idx = i
                    break
            else:
                # something went horribly wrong and it's not there after all - just return
                return
            self._exclude_list.selection_set(existing_idx)
            self._exclude_list.see(existing_idx)

    def exclude_delete(self) -> None:
        selection: tuple[int, ...] = self._exclude_list.curselection()
        if not selection:
            return None
        idx: int = selection[0]
        item: str = self._exclude_list.get(idx)
        if item in self._settings.exclude:
            self._exclude_list.delete(idx)
            self._settings.exclude.discard(item)
            self._settings.alter()
            self.update_excluded_choices()


class _KickVars(TypedDict):
    enabled: IntVar
    login: StringVar
    token: StringVar


class KickTab:
    """
    Everything Kick, spread over the Kick platform tab's own tabs:
    • Main: what's being mined, and the Kick activity log
    • Inventory: the Kick drop campaigns
    • Settings: the account, and the Kick priority/exclude lists
    """
    def __init__(
        self,
        manager: GUIManager,
        main: ttk.Widget,
        inventory: ttk.Widget,
        settings: ttk.Widget,
    ):
        self._manager = manager
        self._settings: Settings = manager._twitch.settings
        master = main
        # Main: the "now mining" card and the Kick activity log, side by side
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)
        self.card = self._card = PlatformCard(manager, main, platform="kick", title="Kick")
        self._card.frame.grid(column=0, row=0, sticky="new", padx=(0, 6))
        self.output = ConsoleOutput(manager, main)
        self.output.frame.grid(column=1, row=0, sticky="nsew", padx=(6, 0))
        # Settings: account and lists, top-aligned like the Twitch settings
        settings.columnconfigure(0, weight=1)
        right = ttk.Frame(settings)
        right.grid(column=0, row=0, sticky="n", pady=(8, 0))
        self._game_names: set[str] = set()
        self._campaign: KickCampaign | None = None
        self._vars: _KickVars = {
            "enabled": IntVar(master, int(self._settings.kick_enabled)),
            "login": StringVar(master, _("gui", "kick", "logged_out")),
            "token": StringVar(master),
        }

        # Account section
        account_frame = ttk.LabelFrame(
            right, padding=(10, 6, 10, 10), text=_("gui", "kick", "account")
        )
        account_frame.grid(column=0, row=0, sticky="nsew", padx=(0, 8))
        account_frame.columnconfigure(0, weight=1)
        # NOTE: checkbuttons have their text element removed from the layout, use a label
        enable_frame = ttk.Frame(account_frame)
        enable_frame.grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 6))
        ttk.Checkbutton(
            enable_frame, variable=self._vars["enabled"], command=self._toggle_enabled
        ).grid(column=0, row=0, sticky="w")
        ttk.Label(
            enable_frame, text=_("gui", "kick", "enable"), style="Strong.TLabel"
        ).grid(column=1, row=0, sticky="w", padx=(6, 0))
        ttk.Label(
            account_frame, textvariable=self._vars["login"]
        ).grid(column=0, row=1, columnspan=2, sticky="w", pady=(0, 6))
        self._login_button = ttk.Button(
            account_frame, text=_("gui", "kick", "login_browser"), command=self._browser_login
        )
        self._login_button.grid(column=0, row=2, sticky="ew", padx=(0, 4))
        self._logout_button = ttk.Button(
            account_frame, text=_("gui", "kick", "logout"), command=self._logout, state="disabled"
        )
        self._logout_button.grid(column=1, row=2, sticky="ew")
        ttk.Label(
            account_frame, text=_("gui", "kick", "token_label"), style="Muted.TLabel"
        ).grid(column=0, row=3, columnspan=2, sticky="w", pady=(10, 2))
        self._token_entry = ttk.Entry(
            account_frame, textvariable=self._vars["token"], show="•", width=30
        )
        self._token_entry.grid(column=0, row=4, sticky="ew", padx=(0, 4))
        self._token_entry.bind("<Return>", lambda e: self._use_token())
        ttk.Button(
            account_frame, text=_("gui", "kick", "token_use"), command=self._use_token
        ).grid(column=1, row=4, sticky="ew")
        LinkLabel(
            account_frame,
            link="https://kick.com/drops",
            text=_("gui", "kick", "drops_link"),
        ).grid(column=0, row=5, columnspan=2, sticky="w", pady=(10, 0))

        # Priority and exclude lists
        priority_frame = ttk.LabelFrame(
            right, padding=(10, 6, 10, 10), text=_("gui", "kick", "priority")
        )
        priority_frame.grid(column=1, row=0, rowspan=2, sticky="nsew", padx=(0, 8))
        priority_frame.columnconfigure(0, weight=1)
        priority_frame.rowconfigure(1, weight=1)
        self._priority_entry = PlaceholderCombobox(
            priority_frame, placeholder=_("gui", "kick", "game_name"), width=26
        )
        self._priority_entry.grid(column=0, row=0, sticky="ew", pady=(0, 4))
        ttk.Button(
            priority_frame, text="➕", command=self.priority_add, width=3, style="Large.TButton"
        ).grid(column=1, row=0, sticky="nsew", padx=(4, 0), pady=(0, 4))
        self._priority_list = PaddedListbox(
            priority_frame,
            height=10,
            padding=(4, 2),
            activestyle="none",
            selectmode="single",
            highlightthickness=0,
            exportselection=False,
        )
        self._priority_list.grid(column=0, row=1, rowspan=3, sticky="nsew")
        self._priority_list.insert("end", *self._settings.kick_priority)
        ttk.Button(
            priority_frame,
            width=2,
            text="↑",
            style="Arrow.TButton",
            command=partial(self.priority_move, 1),
        ).grid(column=1, row=1, sticky="nsew", padx=(4, 0))
        ttk.Button(
            priority_frame,
            width=2,
            text="↓",
            style="Arrow.TButton",
            command=partial(self.priority_move, -1),
        ).grid(column=1, row=2, sticky="nsew", padx=(4, 0))
        ttk.Button(
            priority_frame, text="❌", command=self.priority_delete, width=3, style="Large.TButton"
        ).grid(column=1, row=3, sticky="nsew", padx=(4, 0))
        exclude_frame = ttk.LabelFrame(
            right, padding=(10, 6, 10, 10), text=_("gui", "kick", "exclude")
        )
        exclude_frame.grid(column=2, row=0, rowspan=2, sticky="nsew")
        exclude_frame.columnconfigure(0, weight=1)
        exclude_frame.rowconfigure(1, weight=1)
        self._exclude_entry = PlaceholderCombobox(
            exclude_frame, placeholder=_("gui", "kick", "game_name"), width=26
        )
        self._exclude_entry.grid(column=0, row=0, sticky="ew", pady=(0, 4))
        ttk.Button(
            exclude_frame, text="➕", command=self.exclude_add, width=3, style="Large.TButton"
        ).grid(column=1, row=0, sticky="nsew", padx=(4, 0), pady=(0, 4))
        self._exclude_list = PaddedListbox(
            exclude_frame,
            height=10,
            padding=(4, 2),
            activestyle="none",
            selectmode="single",
            highlightthickness=0,
            exportselection=False,
        )
        self._exclude_list.grid(column=0, row=1, sticky="nsew")
        self._exclude_list.insert("end", *sorted(self._settings.kick_exclude))
        ttk.Button(
            exclude_frame, text="❌", command=self.exclude_delete, width=3, style="Large.TButton"
        ).grid(column=1, row=1, sticky="nsew", padx=(4, 0))

        # Campaigns list
        # App-wide settings live in Twitch > Settings - point there
        app_settings = ttk.Frame(right)
        app_settings.grid(column=0, row=1, sticky="nsew", pady=(12, 0))
        app_settings.columnconfigure(0, weight=1)
        ttk.Label(
            app_settings,
            text=_("gui", "kick", "app_settings_note"),
            style="Muted.TLabel",
            wraplength=380,
        ).grid(column=0, row=0, sticky="w")
        ttk.Button(
            app_settings,
            text=_("gui", "kick", "app_settings_button"),
            command=manager.show_app_settings,
        ).grid(column=0, row=1, sticky="w", pady=(6, 0))

        # Inventory: the campaigns list
        inventory.columnconfigure(0, weight=1)
        inventory.rowconfigure(0, weight=1)
        campaigns_frame = ttk.LabelFrame(
            inventory, padding=(10, 6, 10, 10), text=_("gui", "kick", "campaigns")
        )
        campaigns_frame.grid(column=0, row=0, sticky="nsew")
        campaigns_frame.columnconfigure(0, weight=1)
        campaigns_frame.rowconfigure(1, weight=1)
        ttk.Button(
            campaigns_frame, text=_("gui", "kick", "reload"), command=self._reload
        ).grid(column=0, row=0, columnspan=2, sticky="e", pady=(0, 6))
        columns = ("game", "campaign", "rewards", "progress", "ends", "status")
        self._table = ttk.Treeview(
            campaigns_frame, columns=columns, show="headings", height=7, selectmode="none"
        )
        self._table.grid(column=0, row=1, sticky="nsew")
        scroll = ttk.Scrollbar(campaigns_frame, orient="vertical", command=self._table.yview)
        scroll.grid(column=1, row=1, sticky="ns")
        self._table.configure(yscrollcommand=scroll.set)
        widths = {
            "game": 160, "campaign": 240, "rewards": 80, "progress": 280, "ends": 140, "status": 130
        }
        for column in columns:
            self._table.heading(column, text=_("gui", "kick", "headings", column), anchor="w")
            self._table.column(
                column,
                width=widths[column],
                minwidth=50,
                anchor="w",
                stretch=column in ("campaign", "progress"),
            )

        # Kick card footer: account status
        self._card_account = StringVar(master)
        ttk.Label(
            self._card.footer, textvariable=self._card_account, style="CardMuted.TLabel"
        ).grid(column=0, row=0, sticky="w")
        self._card.status_var.set(_("gui", "kick", "disabled"))
        self.set_login(None)

    # GUI callbacks
    def _toggle_enabled(self) -> None:
        self._manager._twitch.kick.set_enabled(bool(self._vars["enabled"].get()))

    def _browser_login(self) -> None:
        self._manager._twitch.kick.request_browser_login()

    def _use_token(self) -> None:
        token = self._vars["token"].get()
        self._vars["token"].set('')
        if token.strip():
            self._manager._twitch.kick.submit_token(token)

    def _logout(self) -> None:
        self._manager._twitch.kick.logout()

    def _reload(self) -> None:
        self._manager._twitch.kick.wake()

    # Display methods, called by the Kick miner
    def set_login(self, username: str | None, status: str | None = None) -> None:
        if username is not None:
            text = _("gui", "kick", "logged_in").format(user=username)
            self._logout_button.config(state="normal")
        else:
            text = status or _("gui", "kick", "logged_out")
            self._logout_button.config(state="disabled")
        self._vars["login"].set(text)
        self._card_account.set(_("gui", "card", "account").format(status=text))

    def set_status(self, text: str) -> None:
        self._card.status_var.set(text)

    def set_watching(self, channel: KickChannel | None, campaign: KickCampaign | None) -> None:
        self._campaign = campaign
        if campaign is None:
            self._card.clear()

    def _progress_text(self, reward: KickReward) -> str:
        return _("gui", "kick", "minutes_progress").format(
            current=reward.current_minutes,
            required=reward.required_minutes,
            percent=f"{reward.progress:.0%}",
        )

    def display_reward(self, reward: KickReward | None) -> None:
        campaign = self._campaign
        if reward is None or campaign is None:
            if campaign is None:
                self._card.clear()
            return
        campaign_progress = (
            sum(r.progress for r in campaign.rewards) / campaign.total_rewards
            if campaign.total_rewards else 0.0
        )
        self._card.show(
            game=campaign.game.name,
            campaign=campaign.name,
            reward=reward.name,
            progress=reward.progress,
            claimed=campaign.claimed_rewards,
            total=campaign.total_rewards,
            campaign_progress=campaign_progress,
        )
        self._card.set_times(
            format_duration(reward.remaining_minutes),
            format_duration(campaign.remaining_minutes),
        )

    def set_campaigns(self, campaigns: abc.Iterable[KickCampaign]) -> None:
        self._table.delete(*self._table.get_children())
        for campaign in campaigns:
            if campaign.needs_link:
                status = _("gui", "kick", "campaign_status", "needs_link")
            elif campaign.finished:
                status = _("gui", "kick", "campaign_status", "finished")
            elif campaign.upcoming:
                status = _("gui", "kick", "campaign_status", "upcoming")
            else:
                status = _("gui", "kick", "campaign_status", "active")
            reward = campaign.next_reward
            progress = f"{reward.name}: {self._progress_text(reward)}" if reward else "-"
            self._table.insert(
                '',
                "end",
                values=(
                    campaign.game.name,
                    campaign.name,
                    f"{campaign.claimed_rewards}/{campaign.total_rewards}",
                    progress,
                    campaign.ends_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                    status,
                ),
            )
        self._game_names.update(campaign.game.name for campaign in campaigns)
        self.update_choices()

    def configure_theme(self, palette: Palette) -> None:
        for listbox in (self._priority_list, self._exclude_list):
            listbox.configure_theme(
                bg=palette.well,
                fg=palette.text,
                sel_bg=palette.select,
                sel_fg=palette.text,
                border=palette.seam,
            )

    def clear_selection(self) -> None:
        self._priority_list.selection_clear(0, "end")
        self._exclude_list.selection_clear(0, "end")

    # Priority and exclude list handling
    def update_choices(self) -> None:
        self._priority_entry.config(
            values=sorted(self._game_names.difference(self._settings.kick_priority))
        )
        self._exclude_entry.config(
            values=sorted(self._game_names.difference(self._settings.kick_exclude))
        )

    def priority_add(self) -> None:
        game_name: str = self._priority_entry.get().strip()
        if not game_name:
            return
        self._priority_entry.clear()
        priority: list[str] = self._settings.kick_priority
        if game_name in priority:
            idx = priority.index(game_name)
            self._priority_list.selection_set(idx)
            self._priority_list.see(idx)
            return
        priority.append(game_name)
        self._settings.alter()
        self._priority_list.insert("end", game_name)
        self._priority_list.see("end")
        self.update_choices()

    def priority_move(self, amount: int) -> None:
        # amount > 0 = up, amount < 0 = down
        selection: tuple[int, ...] = self._priority_list.curselection()
        if not selection:
            return
        idx: int = selection[0]
        new_idx: int = max(0, min(idx - amount, self._priority_list.size() - 1))
        if new_idx == idx:
            return
        priority: list[str] = self._settings.kick_priority
        item: str = self._priority_list.get(idx)
        self._priority_list.delete(idx)
        self._priority_list.insert(new_idx, item)
        self._priority_list.selection_set(new_idx)
        self._priority_list.see(new_idx)
        priority.insert(new_idx, priority.pop(idx))
        self._settings.alter()

    def priority_delete(self) -> None:
        selection: tuple[int, ...] = self._priority_list.curselection()
        if not selection:
            return
        idx: int = selection[0]
        self._priority_list.delete(idx)
        del self._settings.kick_priority[idx]
        self._settings.alter()
        self.update_choices()

    def exclude_add(self) -> None:
        game_name: str = self._exclude_entry.get().strip()
        if not game_name:
            return
        self._exclude_entry.clear()
        exclude: set[str] = self._settings.kick_exclude
        if game_name in exclude:
            return
        exclude.add(game_name)
        self._settings.alter()
        self._exclude_list.delete(0, "end")
        self._exclude_list.insert("end", *sorted(exclude))
        self.update_choices()

    def exclude_delete(self) -> None:
        selection: tuple[int, ...] = self._exclude_list.curselection()
        if not selection:
            return
        item: str = self._exclude_list.get(selection[0])
        self._exclude_list.delete(selection[0])
        self._settings.kick_exclude.discard(item)
        self._settings.alter()
        self.update_choices()


class HelpTab:
    WIDTH = 640

    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._twitch = manager._twitch
        master.rowconfigure(0, weight=1)
        master.columnconfigure(0, weight=1)
        # use a frame to center the content within the tab
        center_frame = ttk.Frame(master)
        center_frame.grid(column=0, row=0)
        # use a frame for the bottom row specifically
        bottom_frame = ttk.Frame(master)
        bottom_frame.grid(column=0, row=1, sticky="nsew")
        irow = 0
        # About
        about = ttk.LabelFrame(center_frame, padding=(4, 0, 4, 4), text="About")
        about.grid(column=0, row=(irow := irow + 1), sticky="nsew", padx=2)
        about.columnconfigure(2, weight=1)
        # About - repo link
        ttk.Label(about, text="Repository: ", anchor="e").grid(column=0, row=0, sticky="nsew")
        LinkLabel(
            about, link="https://github.com/Ra1dk1ll/VibeDropsMiner", text="https://github.com/Ra1dk1ll/VibeDropsMiner"
        ).grid(column=1, row=0, sticky="nsew")
        # About - original application credits
        ttk.Label(about, text="Based on: ", anchor="e").grid(column=0, row=1, sticky="nsew")
        LinkLabel(
            about,
            link="https://github.com/DevilXD/TwitchDropsMiner",
            text="Twitch Drops Miner by DevilXD (https://github.com/DevilXD/TwitchDropsMiner)",
        ).grid(column=1, row=1, sticky="nsew")
        # About - donate to the original author
        ttk.Separator(
            about, orient="horizontal"
        ).grid(column=0, row=2, columnspan=3, sticky="nsew")
        ttk.Label(about, text="Donate: ", anchor="e").grid(column=0, row=3, sticky="nsew")
        LinkLabel(
            about,
            link="https://www.buymeacoffee.com/DevilXD",
            text=(
                "If you found this application useful, please consider supporting DevilXD, "
                "the author of the original Twitch Drops Miner. Thank you!"
            ),
            wraplength=self.WIDTH,
        ).grid(column=1, row=3, sticky="nsew")
        # Useful links
        links = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "help", "links", "name")
        )
        links.grid(column=0, row=(irow := irow + 1), sticky="nsew", padx=2)
        LinkLabel(
            links,
            link="https://www.twitch.tv/drops/inventory",
            text=_("gui", "help", "links", "inventory"),
        ).grid(column=0, row=0, sticky="nsew")
        LinkLabel(
            links,
            link="https://www.twitch.tv/drops/campaigns",
            text=_("gui", "help", "links", "campaigns"),
        ).grid(column=0, row=1, sticky="nsew")
        LinkLabel(
            links,
            link="https://kick.com/drops",
            text=_("gui", "kick", "drops_link"),
        ).grid(column=0, row=2, sticky="nsew")
        # Twitch connection details (websockets)
        self.websockets = WebsocketStatus(manager, center_frame)
        self.websockets.frame.grid(column=1, row=1, rowspan=4, sticky="nsew", padx=2)
        # How It Works
        howitworks = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "help", "how_it_works")
        )
        howitworks.grid(column=0, row=(irow := irow + 1), sticky="nsew", padx=2)
        ttk.Label(
            howitworks, text=_("gui", "help", "how_it_works_text"), wraplength=self.WIDTH
        ).grid(sticky="nsew")
        getstarted = ttk.LabelFrame(
            center_frame, padding=(4, 0, 4, 4), text=_("gui", "help", "getting_started")
        )
        getstarted.grid(column=0, row=(irow := irow + 1), sticky="nsew", padx=2)
        ttk.Label(
            getstarted, text=_("gui", "help", "getting_started_text"), wraplength=self.WIDTH
        ).grid(sticky="nsew")

        # Invalidate button
        invalidate_frame = ttk.Frame(bottom_frame)
        bottom_frame.columnconfigure(0, weight=1)  # center within the column
        invalidate_frame.grid(column=0, row=0, sticky="nse")
        ttk.Label(
            invalidate_frame, text=_("gui", "help", "invalidate", "text")
        ).grid(column=0, row=0)
        self._invalidate_button: ttk.Button = ttk.Button(
            invalidate_frame,
            text=_("gui", "help", "invalidate", "button"),
            command=self.invalidate_token,
            state="disabled",
        )
        self._invalidate_button.grid(column=1, row=0)

    def invalidate_token(self) -> None:
        # sync to async bridge
        asyncio.create_task(task_wrapper(self._invalidate_token)())

    async def _invalidate_token(self) -> None:
        auth_state = await self._twitch.get_auth()
        async with self._twitch.request(
            "POST",
            "https://id.twitch.tv/oauth2/revoke",
            data={
                "client_id": self._twitch._client_type.CLIENT_ID,
                "token": auth_state.access_token,
            }
        ) as response:
            if response.status == 200:
                auth_state.invalidate(delete_cookies=True)
            else:
                logger.error(f"Failed to invalidate the auth token: {response.status}")
        self._twitch.change_state(State.RESTART)


##########################################
# GUI DEFINITION END / GUI MANAGER START #
##########################################


class GUIManager:
    # indexes of the platform tabs, and of the tabs inside each of them
    TWITCH_TAB = 0
    KICK_TAB = 1
    INVENTORY_TAB = 1
    SETTINGS_TAB = 2

    def __init__(self, twitch: Twitch):
        self._twitch: Twitch = twitch
        self._poll_task: asyncio.Task[NoReturn] | None = None
        self._close_requested = asyncio.Event()
        load_bundled_fonts()
        self._root = root = Tk(className=WINDOW_TITLE)
        # withdraw immediately to prevent the window from flashing
        self._root.withdraw()
        # root.resizable(False, True)
        set_root_icon(root, resource_path("icons/pickaxe.ico"))
        root.title(WINDOW_TITLE)  # window title
        root.bind_all("<KeyPress-Escape>", self.unfocus)  # pressing ESC unfocuses selection
        # Image cache for displaying images
        self._cache = ImageCache(self)

        # style adjustements
        self._style = style = ttk.Style(root)
        # theme: "clam" is the only built-in ttk theme that allows full control over colors,
        # which the light and dark palettes both need
        theme = "clam"
        style.theme_use(theme)
        self.palette: Palette = PALETTES[bool(self._twitch.settings.dark_mode)]
        # fonts storage
        self._fonts: dict[str, Font] = create_fonts(root)
        # fix treeview's background color from tags not working (also see '_fixed_map')
        style.map(
            "Treeview",
            foreground=self._fixed_map("foreground"),
            background=self._fixed_map("background"),
        )
        # Skip these for classic theme
        if theme != "classic":
            # remove Notebook.focus from the Notebook.Tab layout tree to avoid an ugly dotted line
            # on tab selection. We fold the Notebook.focus children into Notebook.padding children.
            original = style.layout("TNotebook.Tab")
            sublayout = original[0][1]["children"][0][1]
            sublayout["children"] = sublayout["children"][0][1]["children"]
            style.layout("TNotebook.Tab", original)
            # remove Checkbutton.focus dotted line from checkbuttons
            style.configure("TCheckbutton", padding=0)
            original = style.layout("TCheckbutton")
            sublayout = original[0][1]["children"]
            sublayout[1] = sublayout[1][1]["children"][0]
            del original[0][1]["children"][1]
            style.layout("TCheckbutton", original)
        # end of style changes

        root_frame = ttk.Frame(root, padding=(14, 10, 14, 14))
        root_frame.grid(column=0, row=0, sticky="nsew")
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        root_frame.columnconfigure(0, weight=1)
        # Header: the app's name, and the tray button
        header = ttk.Frame(root_frame)
        header.grid(column=0, row=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(1, weight=1)
        with Image_module.open(resource_path("icons/pickaxe.ico")) as image:
            self._brand_image = PhotoImage(
                master=root, image=image.convert("RGBA").resize((26, 26), Image_module.Resampling.LANCZOS)
            )
        ttk.Label(
            header,
            text="VibeDropsMiner",
            image=self._brand_image,  # type: ignore[arg-type]
            compound="left",
            style="Brand.TLabel",
        ).grid(column=0, row=0, sticky="w")
        # Help window, opened from the header
        self._help_window = tk.Toplevel(root)
        self._help_window.withdraw()
        self._help_window.title(f"{WINDOW_TITLE} - {_('gui', 'tabs', 'help')}")
        self._help_window.protocol("WM_DELETE_WINDOW", self._help_window.withdraw)
        help_frame = ttk.Frame(self._help_window, padding=14)
        help_frame.grid(column=0, row=0, sticky="nsew")
        self._help_window.rowconfigure(0, weight=1)
        self._help_window.columnconfigure(0, weight=1)
        self.help = HelpTab(self, help_frame)
        self.websockets = self.help.websockets
        ttk.Button(
            header, text=_("gui", "tabs", "help"), command=self.show_help
        ).grid(column=2, row=0, sticky="e", padx=(0, 8))
        # Tray icon
        self.tray = TrayIcon(self, header)
        # Platform tabs, each with its own Main, Inventory and Settings tabs
        self.tabs = Notebook(self, root_frame, style="Platform.TNotebook")
        twitch_frame = ttk.Frame(root_frame, padding=(0, 10, 0, 0))
        self.tabs.add_tab(twitch_frame, name=_("gui", "tabs", "twitch"))
        self.twitch_tabs = Notebook(self, twitch_frame, row=0)
        kick_frame = ttk.Frame(root_frame, padding=(0, 10, 0, 0))
        self.tabs.add_tab(kick_frame, name=_("gui", "tabs", "kick"))
        self.kick_tabs = Notebook(self, kick_frame, row=0)
        # Twitch > Main: what's being mined, the activity log and the tracked channels
        twitch_main = ttk.Frame(twitch_frame, padding=(0, 12, 0, 0))
        self.twitch_tabs.add_tab(twitch_main, name=_("gui", "tabs", "main"))
        twitch_main.columnconfigure(0, weight=1)
        twitch_main.columnconfigure(1, weight=1)
        twitch_main.rowconfigure(1, weight=1)
        self.twitch_card = PlatformCard(self, twitch_main, platform="twitch", title="Twitch")
        self.twitch_card.frame.grid(column=0, row=0, sticky="nsew", padx=(0, 6))
        self.status = StatusBar(self, self.twitch_card)
        self.login = LoginForm(self, self.twitch_card)
        self.progress = CampaignProgress(self, self.twitch_card)
        self.output = ConsoleOutput(self, twitch_main)
        self.output.frame.grid(column=0, row=1, sticky="nsew", padx=(0, 6), pady=(12, 0))
        self.channels = ChannelList(self, twitch_main)
        self.channels.frame.grid(column=1, row=0, rowspan=2, sticky="nsew", padx=(6, 0))
        # Twitch > Inventory
        inv_frame = ttk.Frame(twitch_frame, padding=(0, 12, 0, 0))
        self.inv = InventoryOverview(self, inv_frame)
        self.twitch_tabs.add_tab(inv_frame, name=_("gui", "tabs", "inventory"))
        # Twitch > Settings (also holds the app-wide settings)
        settings_frame = ttk.Frame(twitch_frame, padding=(0, 12, 0, 0))
        self.settings = SettingsPanel(self, settings_frame)
        self.twitch_tabs.add_tab(settings_frame, name=_("gui", "tabs", "settings"))
        # Kick > Main, Inventory and Settings
        kick_main = ttk.Frame(kick_frame, padding=(0, 12, 0, 0))
        self.kick_tabs.add_tab(kick_main, name=_("gui", "tabs", "main"))
        kick_inventory = ttk.Frame(kick_frame, padding=(0, 12, 0, 0))
        self.kick_tabs.add_tab(kick_inventory, name=_("gui", "tabs", "inventory"))
        kick_settings = ttk.Frame(kick_frame, padding=(0, 12, 0, 0))
        self.kick_tabs.add_tab(kick_settings, name=_("gui", "tabs", "settings"))
        self.kick = KickTab(self, kick_main, kick_inventory, kick_settings)
        # clamp minimum window size (update geometry first)
        root.update_idletasks()
        root.minsize(width=root.winfo_reqwidth(), height=root.winfo_reqheight())
        # register logging handler
        self._handler = _TKOutputHandler(self)
        self._handler.setFormatter(OUTPUT_FORMATTER)
        logger = logging.getLogger("TwitchDrops")
        logger.addHandler(self._handler)
        if (logging_level := logger.getEffectiveLevel()) < logging.ERROR:
            self.print(f"Logging level: {logging.getLevelName(logging_level)}")
        # gracefully handle Windows shutdown closing the application
        if sys.platform == "win32":
            # NOTE: this root.update() is required for the below to work - don't remove
            root.update()
            self._message_map = {
                # window close request
                win32con.WM_CLOSE: self.close,
                # shutdown request
                win32con.WM_QUERYENDSESSION: self.close,
            }
            # This hooks up the wnd_proc function as the message processor for the root window.
            self.old_wnd_proc = win32gui.SetWindowLong(
                self._handle, win32con.GWL_WNDPROC, self.wnd_proc
            )
            # This ensures all of this works when the application is withdrawn or iconified
            ctypes.windll.user32.ShutdownBlockReasonCreate(
                self._handle, ctypes.c_wchar_p(_("gui", "status", "exiting"))
            )
            # DEV NOTE: use this to remove the reason in the future
            # ctypes.windll.user32.ShutdownBlockReasonDestroy(self._handle)
        else:
            # use old-style window closing protocol for non-windows platforms
            root.protocol("WM_DELETE_WINDOW", self.close)
            root.protocol("WM_DESTROY_WINDOW", self.close)
        # Save current theme and apply palette after widgets are created
        try:
            self._orig_theme_name = self._style.theme_use()
        except Exception:
            self._orig_theme_name = ''
        self.apply_theme(self._twitch.settings.dark_mode)
        # stay hidden in tray if needed, otherwise show the window when everything's ready
        if self._twitch.settings.tray and sys.platform != "darwin":
            # NOTE: this starts the tray icon thread
            self._root.after_idle(self.tray.minimize)
        else:
            self._root.after_idle(self._root.deiconify)

    # https://stackoverflow.com/questions/56329342/tkinter-treeview-background-tag-not-working
    def _fixed_map(self, option):
        # Fix for setting text colour for Tkinter 8.6.9
        # From: https://core.tcl.tk/tk/info/509cafafae
        #
        # Returns the style map for 'option' with any styles starting with
        # ('!disabled', '!selected', ...) filtered out.

        # style.map() returns an empty list for missing options, so this
        # should be future-safe.
        return [
            elm for elm in self._style.map("Treeview", query_opt=option)
            if elm[:2] != ("!disabled", "!selected")
        ]

    def wnd_proc(self, hwnd, msg, w_param, l_param):
        """
        This function serves as a message processor for all messages sent
        to the application by Windows.
        """
        if msg == win32con.WM_DESTROY:
            win32api.SetWindowLong(self._handle, win32con.GWL_WNDPROC, self.old_wnd_proc)
        if msg in self._message_map:
            return self._message_map[msg](w_param, l_param)
        return win32gui.CallWindowProc(self.old_wnd_proc, hwnd, msg, w_param, l_param)

    @cached_property
    def _handle(self) -> int:
        return int(self._root.wm_frame(), 16)

    @property
    def running(self) -> bool:
        return self._poll_task is not None

    @property
    def close_requested(self) -> bool:
        return self._close_requested.is_set()

    async def wait_until_closed(self):
        # wait until the user closes the window
        await self._close_requested.wait()

    async def coro_unless_closed(self, coro: abc.Awaitable[_T]) -> _T:
        # In Python 3.11, we need to explicitly wrap awaitables
        tasks = [asyncio.ensure_future(coro), asyncio.ensure_future(self._close_requested.wait())]
        done: set[asyncio.Task[Any]]
        pending: set[asyncio.Task[Any]]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        if self._close_requested.is_set():
            raise ExitRequest()
        return await next(iter(done))

    def prevent_close(self):
        self._close_requested.clear()

    def start(self):
        if self._poll_task is None:
            self._poll_task = asyncio.create_task(self._poll())
        # self.progress.start_timer()

    def stop(self):
        self.progress.stop_timer()
        if self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None

    async def _poll(self):
        """
        This runs the Tkinter event loop via asyncio instead of calling mainloop.
        0.05s gives similar performance and CPU usage.
        Not ideal, but the simplest way to avoid threads, thread safety,
        loop.call_soon_threadsafe, futures and all of that.

        Uses TKINTER_DONT_WAIT to prevent Tcl/Tk from hanging inside native
        system calls (e.g. X11/Wayland input contexts) during heavy UI redraws.
        """
        do_one_event = self._root.dooneevent
        # TKINTER_DONT_WAIT (1 << 1) tells Tcl to return immediately
        # if no events are ready in the queue.
        DONT_WAIT = 1 << 1

        while True:
            try:
                # Drain pending Tk events non-blockingly
                while do_one_event(DONT_WAIT):
                    pass
            except tk.TclError:
                # Root window was destroyed
                break
            await asyncio.sleep(0.05)

        self._poll_task = None

    def close(self, *args) -> int:
        """
        Requests the GUI application to close.
        The window itself will be closed in the closing sequence later.
        """
        self._close_requested.set()
        # notify client we're supposed to close
        self._twitch.close()
        return 0

    def close_window(self):
        """
        Closes the window. Invalidates the logger.
        """
        self.tray.stop()
        logging.getLogger("TwitchDrops").removeHandler(self._handler)
        self._root.destroy()

    def unfocus(self, event):
        # support pressing ESC to unfocus
        self._root.focus_set()
        self.channels.clear_selection()
        self.settings.clear_selection()
        self.kick.clear_selection()

    # these are here to interface with underlaying GUI components
    def save(self, *, force: bool = False) -> None:
        self._cache.save(force=force)

    def grab_attention(self, *, sound: bool = True):
        self.tray.restore()
        self._root.focus_set()
        if sound:
            self._root.bell()

    def set_games(self, games: set[Game]) -> None:
        self.settings.set_games(games)

    def display_drop(
        self, drop: TimedDrop, *, countdown: bool = True, subone: bool = False
    ) -> None:
        self.progress.display(drop, countdown=countdown, subone=subone)  # main tab
        # inventory overview is updated from within drops themselves via change events
        self.tray.update_title(drop)  # tray

    def clear_drop(self):
        self.progress.display(None)
        self.tray.update_title(None)

    def _make_dot(self, color: str) -> PhotoImage:
        """
        A small round marker in the given color, drawn at 4x and scaled down for smooth edges.
        """
        size, width, height = 12, 18, 20
        scale = 4
        image = Image_module.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
        # sit the dot slightly low, so it lines up with the middle of the capital letters
        top = (height - size) // 2 + 2
        ImageDraw.Draw(image).ellipse(
            (0, top * scale, size * scale - 1, (top + size) * scale - 1), fill=color
        )
        image = image.resize((width, height), Image_module.Resampling.LANCZOS)
        return PhotoImage(master=self._root, image=image)

    def show_help(self) -> None:
        self._help_window.deiconify()
        self._help_window.lift()
        self._help_window.focus_set()

    def show_app_settings(self) -> None:
        """
        App-wide settings live in the Twitch > Settings tab.
        """
        self.tabs.select(self.TWITCH_TAB)
        self.twitch_tabs.select(self.SETTINGS_TAB)

    def print(self, message: str):
        # Kick messages go to the Kick tab's activity log, everything else to the Twitch one
        if message.startswith(KICK_PREFIX):
            self.kick.output.print(message[len(KICK_PREFIX):].lstrip())
        else:
            self.output.print(message)

    def _set_title_bar_color(self, color: int) -> None:
        """
        Set the Windows title bar color to match the theme.
        Only works on Windows with DWM enabled.

        Args:
            color: ARGB color value (e.g., 0x001E1E1E for dark gray).
        """
        if sys.platform != "win32":
            return
        # DWMWA_CAPTION_COLOR = 35
        DWMWA_CAPTION_COLOR = 35
        hwnd = self._root.winfo_id()
        frame_hwnd = ctypes.windll.user32.GetParent(hwnd)
        color_value = ctypes.c_int(color)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            frame_hwnd,
            DWMWA_CAPTION_COLOR,
            ctypes.byref(color_value),
            ctypes.sizeof(ctypes.c_int),
        )

    def apply_theme(self, dark: bool) -> None:
        """
        Apply the "Ore & graphite" palette (dark or light) to every ttk style and Tk widget.
        """
        self.palette = p = PALETTES[bool(dark)]
        fonts = self._fonts
        s = self._style
        if s.theme_use() != "clam":
            s.theme_use("clam")

        # Setting theme for macOS
        if sys.platform == "darwin":
            app = AppKit.NSApplication.sharedApplication()
            if dark:
                appearance = AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameDarkAqua)
            else:
                appearance = AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameAqua)
            app.setAppearance_(appearance)

        # Base
        s.configure(
            '.',
            background=p.bg,
            foreground=p.text,
            bordercolor=p.seam,
            lightcolor=p.bg,
            darkcolor=p.bg,
            troughcolor=p.well,
            focuscolor=p.seam,
            selectbackground=p.select,
            selectforeground=p.text,
            insertcolor=p.text,
            fieldbackground=p.well,
            font=fonts["body"],
        )
        s.map('.', foreground=[("disabled", p.muted)])
        s.configure("TFrame", background=p.bg)
        s.configure("TLabel", background=p.bg, foreground=p.text)
        s.configure("Muted.TLabel", foreground=p.muted)
        s.configure("Strong.TLabel", font=fonts["body_bold"])
        s.configure("Brand.TLabel", font=fonts["brand"], foreground=p.text)
        s.configure("Warn.TLabel", foreground=p.warn)
        s.configure("Danger.TLabel", foreground=p.danger)
        s.configure("MS.TLabel", font=fonts["monospaced"], background=p.bg)
        s.configure("Link.TLabel", font=fonts["underlined"], foreground=p.link)
        # Cards and the labels on them
        s.configure("Card.TFrame", background=p.card)
        s.configure("Twitch.Stripe.TFrame", background=p.twitch_bar)
        s.configure("Kick.Stripe.TFrame", background=p.kick_bar)
        s.configure("Card.TLabel", background=p.card, foreground=p.text)
        s.configure("CardMuted.TLabel", background=p.card, foreground=p.muted)
        s.configure("CardOk.TLabel", background=p.card, foreground=p.ok)
        s.configure("CardWarn.TLabel", background=p.card, foreground=p.warn)
        s.configure("CardDanger.TLabel", background=p.card, foreground=p.danger)
        s.configure(
            "CardDangerLink.TLabel",
            background=p.card,
            foreground=p.danger,
            font=fonts["underlined"],
        )
        s.configure(
            "CardLoot.TLabel", background=p.card, foreground=p.loot, font=fonts["body_bold"]
        )
        s.configure(
            "CardSection.TLabel", background=p.card, foreground=p.text, font=fonts["section"]
        )
        s.configure(
            "CardHeading.TLabel", background=p.card, foreground=p.text, font=fonts["card_heading"]
        )
        s.configure(
            "Readout.TLabel", background=p.card, foreground=p.text, font=fonts["readout"]
        )
        for platform, color in (("Twitch", p.twitch), ("Kick", p.kick_text)):
            s.configure(
                f"{platform}.CardTitle.TLabel",
                background=p.card,
                foreground=color,
                font=fonts["card_title"],
            )
            s.configure(
                f"{platform}.Percent.TLabel",
                background=p.card,
                foreground=color,
                font=fonts["percent"],
            )
        s.configure("Well.TFrame", background=p.well)
        s.configure("Well.TLabel", background=p.well, foreground=p.text)
        s.configure(
            "WellLoot.TLabel", background=p.well, foreground=p.loot, font=fonts["body_bold"]
        )
        s.configure("WellWarn.TLabel", background=p.well, foreground=p.warn)
        # Sections (labelled frames) on the Settings, Kick and Help tabs
        s.configure(
            "TLabelframe",
            background=p.bg,
            bordercolor=p.seam,
            lightcolor=p.bg,
            darkcolor=p.bg,
            relief="solid",
        )
        s.configure(
            "TLabelframe.Label", background=p.bg, foreground=p.text, font=fonts["section"]
        )
        # Buttons
        s.configure(
            "TButton",
            background=p.raised,
            foreground=p.text,
            bordercolor=p.seam,
            lightcolor=p.raised,
            darkcolor=p.raised,
            focuscolor=p.raised,
            padding=(12, 5),
            relief="flat",
        )
        s.map(
            "TButton",
            background=[("pressed", p.seam), ("active", p.select)],
            lightcolor=[("pressed", p.seam), ("active", p.select)],
            darkcolor=[("pressed", p.seam), ("active", p.select)],
            bordercolor=[("focus", p.muted)],
            foreground=[("disabled", p.muted)],
        )
        s.configure("Large.TButton", font=fonts["large"], padding=(6, 2))
        s.configure("Arrow.TButton", font=fonts["arrow"], padding=(4, -2))
        # Checkbuttons
        s.configure(
            "TCheckbutton",
            background=p.bg,
            foreground=p.text,
            indicatorbackground=p.well,
            indicatorforeground=p.text,
            indicatorsize=14,
            indicatormargin=(0, 0, 4, 0),
            upperbordercolor=p.seam,
            lowerbordercolor=p.seam,
        )
        s.map(
            "TCheckbutton",
            background=[("active", p.bg), ("pressed", p.bg)],
            indicatorbackground=[("selected", p.text), ("pressed", p.select)],
            indicatorforeground=[("selected", p.well)],
            foreground=[("disabled", p.muted)],
        )
        # Notebook tabs
        s.configure(
            "TNotebook",
            background=p.bg,
            bordercolor=p.seam,
            lightcolor=p.bg,
            darkcolor=p.bg,
            tabmargins=(0, 0, 0, 0),
        )
        s.configure(
            "TNotebook.Tab",
            background=p.bg,
            foreground=p.muted,
            bordercolor=p.bg,
            lightcolor=p.bg,
            darkcolor=p.bg,
            padding=(16, 6),
            font=fonts["tab"],
        )
        s.map(
            "TNotebook.Tab",
            background=[("selected", p.card), ("active", p.raised)],
            lightcolor=[("selected", p.card), ("active", p.raised)],
            darkcolor=[("selected", p.card), ("active", p.raised)],
            bordercolor=[("selected", p.seam)],
            foreground=[("selected", p.text), ("active", p.text)],
            # clam pads and expands the selected tab differently, which makes the labels jump
            padding=[("selected", (16, 6))],
            expand=[("selected", (0, 0, 0, 0))],
        )
        # The big platform tabs at the top, each marked with its platform's color
        s.configure("Platform.TNotebook", background=p.bg, bordercolor=p.bg)
        s.configure(
            "Platform.TNotebook.Tab",
            font=fonts["platform_tab"],
            padding=(26, 9),
            background=p.bg,
            foreground=p.muted,
        )
        s.map(
            "Platform.TNotebook.Tab",
            background=[("selected", p.raised), ("active", p.card)],
            lightcolor=[("selected", p.raised), ("active", p.card)],
            darkcolor=[("selected", p.raised), ("active", p.card)],
            bordercolor=[("selected", p.seam)],
            foreground=[("selected", p.text), ("active", p.text)],
            padding=[("selected", (26, 9))],
            expand=[("selected", (0, 0, 0, 0))],
        )
        self._platform_dots = {
            index: self._make_dot(color)
            for index, color in ((self.TWITCH_TAB, p.twitch_bar), (self.KICK_TAB, p.kick_bar))
        }
        for index, dot in self._platform_dots.items():
            self.tabs.set_tab_image(index, dot)
        # Entries and comboboxes
        s.configure(
            "TEntry",
            fieldbackground=p.well,
            foreground=p.text,
            bordercolor=p.seam,
            lightcolor=p.well,
            darkcolor=p.well,
            insertcolor=p.text,
            padding=(6, 4),
        )
        s.map(
            "TEntry",
            bordercolor=[("focus", p.muted)],
            lightcolor=[("focus", p.well)],
            foreground=[("disabled", p.muted)],
        )
        s.configure(
            "TCombobox",
            fieldbackground=p.well,
            background=p.raised,
            foreground=p.text,
            bordercolor=p.seam,
            lightcolor=p.well,
            darkcolor=p.well,
            arrowcolor=p.text,
            insertcolor=p.text,
            padding=(6, 4),
        )
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", p.well)],
            background=[("readonly", p.raised), ("active", p.select)],
            foreground=[("readonly", p.text), ("disabled", p.muted)],
            bordercolor=[("focus", p.muted)],
            arrowcolor=[("disabled", p.muted)],
        )
        # Tables
        row_height = fonts["body"].metrics("linespace") + 10
        s.configure(
            "Treeview",
            background=p.well,
            fieldbackground=p.well,
            foreground=p.text,
            bordercolor=p.seam,
            lightcolor=p.well,
            darkcolor=p.well,
            rowheight=row_height,
            font=fonts["body"],
        )
        s.map("Treeview", background=[("selected", p.select)], foreground=[("selected", p.text)])
        s.configure(
            "Treeview.Heading",
            background=p.raised,
            foreground=p.muted,
            bordercolor=p.seam,
            lightcolor=p.raised,
            darkcolor=p.raised,
            relief="flat",
            padding=(6, 4),
            font=fonts["body_bold"],
        )
        s.map("Treeview.Heading", background=[("active", p.select)])
        # Progress bars: the platform's color for drops, gold (loot) for campaign drops claimed
        for name, color, thickness in (
            ("Twitch.Horizontal.TProgressbar", p.twitch_bar, 10),
            ("Kick.Horizontal.TProgressbar", p.kick_bar, 10),
            ("Loot.Thin.Horizontal.TProgressbar", p.loot_bar, 6),
            ("Horizontal.TProgressbar", p.loot_bar, 8),
        ):
            # NOTE: clam draws progress bars with scrollbar elements,
            # so the bar's thickness is controlled by the arrow size
            s.configure(
                name,
                background=color,
                troughcolor=p.well,
                bordercolor=p.well,
                lightcolor=color,
                darkcolor=color,
                arrowsize=thickness,
            )
        # Separators and scrollbars
        s.configure("TSeparator", background=p.seam)
        for orient in ("Vertical", "Horizontal"):
            s.configure(
                f"{orient}.TScrollbar",
                background=p.raised,
                troughcolor=p.well,
                bordercolor=p.well,
                lightcolor=p.raised,
                darkcolor=p.raised,
                arrowcolor=p.muted,
                gripcount=0,
                arrowsize=12,
            )
            s.map(f"{orient}.TScrollbar", background=[("active", p.select)])

        # Pure Tk widgets
        self._root.configure(background=p.bg)
        self._help_window.configure(background=p.bg)
        self.output.configure_theme(p, fonts)
        self.kick.output.configure_theme(p, fonts)
        self.channels.configure_theme(p)
        for listbox in (self.settings._priority_list, self.settings._exclude_list):
            listbox.configure_theme(
                bg=p.well, fg=p.text, sel_bg=p.select, sel_fg=p.text, border=p.seam
            )
        self.kick.configure_theme(p)
        self.inv.configure_theme(palette=p)
        self.inv.refresh()

        # Tk option database for popups (combobox dropdowns)
        for key, value in (
            ("*TCombobox*Listbox.background", p.well),
            ("*TCombobox*Listbox.foreground", p.text),
            ("*TCombobox*Listbox.selectBackground", p.select),
            ("*TCombobox*Listbox.selectForeground", p.text),
            ("*TCombobox*Listbox.font", fonts["body"]),
            ("*Listbox.background", p.well),
            ("*Listbox.foreground", p.text),
            ("*Listbox.selectBackground", p.select),
            ("*Listbox.selectForeground", p.text),
            ("*selectBackground", p.select),
            ("*selectForeground", p.text),
        ):
            self._root.option_add(key, value)

        # Match the Windows title bar to the window, in dark mode
        if dark:
            red, green, blue = (int(p.bg[i:i + 2], 16) for i in (1, 3, 5))
            self._set_title_bar_color((blue << 16) | (green << 8) | red)
        else:
            # Reset to system default title bar color
            self._set_title_bar_color(0xFFFFFFFF)


###################
# GUI MANAGER END #
###################


if __name__ == "__main__":
    # Everything below is for debug purposes only
    import aiohttp
    from types import SimpleNamespace

    class StrNamespace(SimpleNamespace):
        __hash__ = object.__hash__  # type: ignore

        def __str__(self):
            if hasattr(self, "_str__"):
                return self._str__(self)
            return super().__str__()

    class HashNamespace(SimpleNamespace):
        __hash__ = object.__hash__  # type: ignore

    def create_game(id: int, name: str):
        return StrNamespace(name=name, id=id, _str__=lambda s: s.name)

    iid = 0

    def create_channel(
        name: str,
        status: int,
        game: str | None,
        drops: bool,
        viewers: int,
        acl_based: bool,
    ):
        # status: 0 -> OFFLINE, 1 -> PENDING_ONLINE, 2 -> ONLINE
        if status == 1:
            status = False
            pending = True
        else:
            pending = False
        if game is not None:
            game_obj: StrNamespace | None = create_game(0, game)
        else:
            game_obj = None
        global iid
        return SimpleNamespace(
            name=name,
            iid=(iid := iid + 1),
            online=bool(status),
            pending_online=pending,
            game=game_obj,
            drops_enabled=drops,
            viewers=viewers,
            acl_based=acl_based,
        )

    def create_drop(
        campaign_name: str,
        game_name: str,
        rewards: list[str],
        claimed_drops: int,
        total_drops: int,
        current_minutes: int,
        total_minutes: int,
    ):
        cd = claimed_drops
        td = total_drops
        cm = current_minutes
        tm = total_minutes
        ref_stamp = datetime.now(timezone.utc)
        drop_image_url = (
            "https://static-cdn.jtvnw.net/twitch-quests-assets/"
            "REWARD/e0ede26e-b071-47f0-af5f-b80b26fa9fb4.png"
        )
        campaign_image_url = "https://static-cdn.jtvnw.net/ttv-boxart/515025-120x160.jpg"
        benefits = [SimpleNamespace(name=name, image_url=drop_image_url) for name in rewards]
        mock = SimpleNamespace(
            id="0",
            campaign=HashNamespace(
                name=campaign_name,
                id="campaign",
                game=create_game(0, game_name),
                expired=False,
                active=False,
                upcoming=True,
                eligible=False,
                finished=False,
                link_url="https://google.com",
                image_url=campaign_image_url,
                allowed_channels=[],
                starts_at=ref_stamp,
                ends_at=ref_stamp + timedelta(days=7),
                timed_drops={},
                claimed_drops=cd,
                total_drops=td,
                required_minutes=tm,
                remaining_drops=td - cd,
                progress=(cd * tm + cm) / (td * tm),
                remaining_minutes=(td - cd) * tm - cm,
            ),
            image_url=drop_image_url,
            can_claim=False,
            can_earn=lambda: False,
            is_claimed=False,
            preconditions=True,
            benefits=benefits,
            rewards_text=lambda: ', '.join(b.name for b in benefits),
            starts_at=ref_stamp + timedelta(seconds=2),
            ends_at=ref_stamp + timedelta(days=7) - timedelta(seconds=2),
            progress=cm/tm,
            current_minutes=cm,
            required_minutes=tm,
            remaining_minutes=tm-cm,
        )
        mock.campaign.timed_drops["0"] = mock
        mock.campaign.drops = mock.campaign.timed_drops.values()
        return mock

    async def main(exit_event: asyncio.Event):
        # Initialize GUI debug
        mock = SimpleNamespace(
            settings=SimpleNamespace(
                tray=False,
                priority=[],
                proxy=URL(),
                dark_mode=False,
                alter=lambda: None,
                language="English",
                autostart_tray=False,
                exclude={"Lit Game"},
                tray_notifications=True,
                enable_badges_emotes=False,
                available_drops_check=False,
                twitch_enabled=True,
                kick_enabled=False,
                kick_priority=[],
                kick_exclude=set(),
                logging_level=LOGGING_LEVELS[0],
                priority_mode=PriorityMode.PRIORITY_ONLY,
            )
        )
        mock.change_state = lambda state: mock.gui.print(f"State change: {state.value}")
        mock.state_change = lambda state: partial(mock.change_state, state)
        mock.request = aiohttp.request
        # _.set_language("Русский")
        gui = GUIManager(mock)  # type: ignore
        mock.gui = gui
        mock.close = gui.stop
        gui.start()
        assert gui._poll_task is not None
        gui._poll_task.add_done_callback(lambda t: exit_event.set())
        # Login form
        gui.login.update("Login required", None)
        # Game selector and settings panel games
        gui.set_games(set([
            create_game(420690, "Lit Game"),
            create_game(123456, "Best Game"),
            create_game(654321, "My Game Very Long Name"),
        ]))
        # Channel list
        gui.channels.display(
            create_channel(
                name="Thomus",
                status=0,
                game=None,
                drops=False,
                viewers=0,
                acl_based=True,
            ),
            add=True,
        )
        channel = create_channel(
            name="Traitus", status=1, game=None, drops=False, viewers=0, acl_based=True
        )
        gui.channels.display(channel, add=True)
        gui.channels.set_watching(channel)
        gui.channels.display(
            create_channel(
                name="Testus",
                status=2,
                game="Best Game",
                drops=True,
                viewers=42,
                acl_based=False,
            ),
            add=True,
        )
        gui.channels.display(
            create_channel(
                name="Livus",
                status=2,
                game="Best Game",
                drops=True,
                viewers=69,
                acl_based=False,
            ),
            add=True,
        )
        gui._root.update()
        gui.channels.get_selection()
        # Inventory overview
        drop = create_drop(
            "Wardrobe Cleaning", "Cleaning Masters", ["Fancy Pants"], 2, 7, 0, 240
        )
        campaign = drop.campaign
        await gui.inv.add_campaign(campaign)

        gui.print("Single-line test message")
        await asyncio.sleep(1)
        gui.print("Multi-line\ntest\nmessage")

        # Tray
        # gui.tray.minimize()
        await asyncio.sleep(2)
        claim_text = (
            f"{campaign.game.name}\n"
            f"{drop.rewards_text()} ({campaign.claimed_drops}/{campaign.total_drops})"
        )
        gui.tray.notify(claim_text, "Mined Drop")

        # Drop progress
        gui.display_drop(drop, countdown=False)
        await asyncio.sleep(3)

        gui.progress.start_timer()
        await asyncio.sleep(5)

        gui.clear_drop()
        await asyncio.sleep(5)

        campaign.can_earn = lambda: True
        gui.inv.update_drop(drop)
        gui.display_drop(drop)
        await asyncio.sleep(10)

        drop.current_minutes = 239
        drop.remaining_minutes = 1
        drop.progress = 239/240
        campaign.remaining_minutes -= 1
        gui.inv.update_drop(drop)
        gui.display_drop(drop)
        await asyncio.sleep(63)

        drop.current_minutes = 240
        drop.remaining_minutes = 0
        drop.progress = 1.0
        campaign.remaining_minutes -= 1
        campaign.progress = 3/7
        campaign.claimed_drops = 3
        campaign.remaining_drops = 4
        gui.inv.update_drop(drop)
        gui.display_drop(drop)

    def main_exit(task: asyncio.Task[None]) -> None:
        if task.exception() is not None:
            exit_event.set()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    exit_event = asyncio.Event()
    main_task = loop.create_task(main(exit_event))
    main_task.add_done_callback(main_exit)
    loop.run_until_complete(exit_event.wait())
    if main_task.done():
        loop.run_until_complete(main_task)
