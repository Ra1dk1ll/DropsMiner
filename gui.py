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
from time import monotonic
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
    "Scorebug": the window reads like a match broadcast's score graphic.
    Twitch and Kick are the two teams, each with its own colour plate; the clocks sit
    on near-black broadcast plates; amber is only ever loot (claimed drops, the score),
    and red only ever a problem that needs the user.
    """
    ground: str  # the window, the studio
    panel: str  # raised surfaces
    raised: str  # buttons, table headings, one step above panels
    well: str  # sunken areas: lists, logs, inputs
    rule: str  # borders and dividers
    ink: str  # text
    muted: str  # secondary text
    faint: str  # tertiary text and inactive markers
    select: str  # selected rows and hovered controls
    plate: str  # the broadcast black behind clocks and scores
    plate_ink: str  # text on the plate
    plate_muted: str  # secondary text on the plate
    plate_rule: str  # tracks and dividers on the plate
    twitch_on_plate: str  # Twitch, on the plate
    kick_on_plate: str  # Kick, on the plate
    twitch: str  # the Twitch plate
    twitch_ink: str  # text on the Twitch plate
    twitch_text: str  # Twitch, as text on the ground or a panel
    twitch_tint: str  # the watched channel's row
    kick: str  # the Kick plate
    kick_ink: str  # text on the Kick plate
    kick_text: str  # Kick, as text on the ground or a panel
    loot: str  # claimed drops and the score, as fills and on the plate
    loot_text: str  # loot, as text on a panel
    ok: str
    warn: str
    danger: str
    danger_tint: str  # the problem strip
    link: str


PALETTES: dict[bool, Palette] = {
    # dark: the default use scene is a dim room lit by monitors
    True: Palette(
        ground="#0E1220",
        panel="#161B2B",
        raised="#222A3E",
        well="#0B0E19",
        rule="#2A3350",
        ink="#EEF1F7",
        muted="#A0A9BE",
        faint="#828BA3",
        select="#2C3655",
        plate="#05070D",
        plate_ink="#FFFFFF",
        plate_muted="#8E97AD",
        plate_rule="#232A3D",
        twitch_on_plate="#B794FF",
        kick_on_plate="#6DFF3E",
        twitch="#772CE8",
        twitch_ink="#FFFFFF",
        twitch_text="#B794FF",
        twitch_tint="#2C2452",
        kick="#53FC18",
        kick_ink="#06120A",
        kick_text="#6DFF3E",
        loot="#FFB020",
        loot_text="#FFB838",
        ok="#5ED6A0",
        warn="#FF9A4D",
        danger="#FF5F5F",
        danger_tint="#3B1622",
        link="#8DB6FF",
    ),
    # light
    False: Palette(
        ground="#ECEEF3",
        panel="#FFFFFF",
        raised="#E2E6EE",
        well="#F6F7FA",
        rule="#D2D7E2",
        ink="#121726",
        muted="#525B72",
        faint="#646D82",
        select="#DAE0EE",
        plate="#121726",
        plate_ink="#FFFFFF",
        plate_muted="#9AA3B8",
        plate_rule="#2E3650",
        twitch_on_plate="#B794FF",
        kick_on_plate="#6DFF3E",
        twitch="#772CE8",
        twitch_ink="#FFFFFF",
        twitch_text="#6420CF",
        twitch_tint="#EDE5FD",
        kick="#53FC18",
        kick_ink="#06120A",
        kick_text="#1D7406",
        loot="#FFB020",
        loot_text="#9A5B00",
        ok="#12804F",
        warn="#B85000",
        danger="#C9282D",
        danger_tint="#FCE6E7",
        link="#1D5CCB",
    ),
}
# messages starting with this are marked as Kick messages in the activity log
KICK_PREFIX = "[Kick]"
DISPLAY_FAMILY = "Saira Condensed"
DISPLAY_FAMILY_SEMIBOLD = "Saira Condensed SemiBold"
DISPLAY_FAMILY_EXTRABOLD = "Saira Condensed ExtraBold"
# status glyphs that older translations still carry at the end of their strings
_TRAILING_GLYPHS = re.compile(r"[\s:✔✓❌✗×⏳⌛]+$")
_fonts_loaded: bool = False


def blend(color_a: str, color_b: str, amount: float) -> str:
    """
    Mix two #RRGGBB colours: amount 0.0 gives color_a, 1.0 gives color_b.
    """
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + ''.join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(a, b))


def unprefixed(text: str, prefix: str = "Kick ") -> str:
    """
    Labels already under a platform's plate don't need to repeat its name.
    """
    return plain(text[len(prefix):] if text.startswith(prefix) else text)


# spare pixels left when text wraps to its container's width: how wide a wrapped line
# measures can differ by a pixel or two from the wrap width (display scaling on Windows),
# and a label asking for more than its container has would make the layout grow forever
WRAP_SLACK = 12


def wrap_to(label: ttk.Label, width: int) -> None:
    """
    Set the label's wrap width, ignoring the tiny sizes a minimized or not yet shown window
    reports, and changes too small to matter, so the layout settles instead of looping.
    """
    if width < 120:
        return
    try:
        current = int(float(str(label.cget("wraplength") or 0)))
    except ValueError:
        current = 0
    if abs(current - width) >= 4:
        label.configure(wraplength=width)


def rechecks_suggestions(method: abc.Callable[..., _T]) -> abc.Callable[..., _T]:
    """
    After the method changes a priority or exclude list, check the cross-platform
    suggestions again.
    """
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> _T:
        result = method(self, *args, **kwargs)
        self._manager.check_suggestions()
        return result

    wrapper.__name__ = method.__name__
    wrapper.__doc__ = method.__doc__
    return wrapper


def plain(text: str) -> str:
    """
    Strip the trailing status glyphs and colons some translated strings carry,
    so that they can be used as labels, pills and checkbox text.
    """
    return _TRAILING_GLYPHS.sub('', text)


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
    The type scale. The condensed display face is the broadcast voice: plates, scores,
    clocks and headings. Everything people read or operate stays in the platform's UI font.
    """
    families = set(font_families(root))
    body = nametofont("TkDefaultFont", root)
    body_family: str = body.actual("family")
    body_size: int = max(abs(int(body.actual("size"))), 9)
    has_display = DISPLAY_FAMILY in families

    def display(weight: str, size: int) -> Font:
        if not has_display:
            return Font(root=root, family=body_family, size=size, weight="bold")
        # Windows (and fontconfig) expose the extra weights as families of their own
        if weight == "semibold" and DISPLAY_FAMILY_SEMIBOLD in families:
            return Font(root=root, family=DISPLAY_FAMILY_SEMIBOLD, size=size)
        if weight == "extrabold" and DISPLAY_FAMILY_EXTRABOLD in families:
            return Font(root=root, family=DISPLAY_FAMILY_EXTRABOLD, size=size)
        return Font(root=root, family=DISPLAY_FAMILY, size=size, weight="bold")

    return {
        "body": Font(root=root, family=body_family, size=body_size),
        "body_bold": Font(root=root, family=body_family, size=body_size, weight="bold"),
        "small": Font(root=root, family=body_family, size=body_size - 1),
        "small_bold": Font(root=root, family=body_family, size=body_size - 1, weight="bold"),
        "underlined": Font(root=root, family=body_family, size=body_size, underline=True),
        "monospaced": Font(root=root, family="Courier New", size=body_size),
        "nav": Font(root=root, family=body_family, size=body_size + 1, weight="bold"),
        "brand": display("extrabold", 19),
        "heading": display("semibold", 17),
        "section": display("semibold", 14),
        "plate": display("extrabold", 22),
        "plate_small": display("bold", 11),
        "score": display("bold", 28),
        "clock": display("bold", 38),
        "chip": display("bold", 11),
    }


class IconSet:
    """
    A small set of line icons, drawn here at 4x and scaled down for smooth edges,
    in one stroke weight. Every icon is cached per colour; the images are updated in place
    when the theme changes, so widgets using them never need to be touched.
    """
    SIZE = 16
    SCALE = 4

    def __init__(self, root: tk.Misc):
        self._root = root
        self._images: dict[tuple[str, str], PhotoImage] = {}
        self._colors: dict[str, str] = {}

    @staticmethod
    def _draw(name: str, color: str, size: int, scale: int) -> Image_module.Image:
        s = size * scale
        image = Image_module.new("RGBA", (s, s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        w = round(1.75 * scale)

        def p(x: float, y: float) -> tuple[float, float]:
            return (x * scale, y * scale)

        def line(*points: tuple[float, float]) -> None:
            pts = [p(*pt) for pt in points]
            draw.line(pts, fill=color, width=w, joint="curve")
            r = w / 2
            for x, y in (pts[0], pts[-1]):
                draw.ellipse((x - r, y - r, x + r, y + r), fill=color)

        if name == "plus":
            line((8, 3), (8, 13))
            line((3, 8), (13, 8))
        elif name == "close":
            line((4, 4), (12, 12))
            line((12, 4), (4, 12))
        elif name == "up":
            line((8, 13), (8, 3.5))
            line((4, 7.5), (8, 3.5), (12, 7.5))
        elif name == "down":
            line((8, 3), (8, 12.5))
            line((4, 8.5), (8, 12.5), (12, 8.5))
        elif name == "top":
            line((3.5, 3), (12.5, 3))
            line((8, 13.5), (8, 6.5))
            line((4.5, 10), (8, 6.5), (11.5, 10))
        elif name == "bottom":
            line((3.5, 13), (12.5, 13))
            line((8, 2.5), (8, 9.5))
            line((4.5, 6), (8, 9.5), (11.5, 6))
        elif name == "check":
            line((3.5, 8.5), (6.5, 11.5), (12.5, 4.5))
        elif name == "play":
            draw.polygon([p(5, 3.5), p(12.5, 8), p(5, 12.5)], fill=color)
        elif name == "disc":
            draw.ellipse((*p(4, 4), *p(12, 12)), fill=color)
        elif name == "dot":
            draw.ellipse((*p(5.5, 5.5), *p(10.5, 10.5)), outline=color, width=w)
        elif name == "alert":
            draw.ellipse((*p(1.5, 1.5), *p(14.5, 14.5)), fill=color)
            hole = (0, 0, 0, 0)
            draw.line([p(8, 4.5), p(8, 9)], fill=hole, width=round(2 * scale))
            r = 1.2 * scale
            cx, cy = p(8, 11.5)
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=hole)
        elif name == "link":
            line((6.5, 3.5), (3.5, 3.5), (3.5, 12.5), (12.5, 12.5), (12.5, 9.5))
            line((9, 3), (13, 3), (13, 7))
            line((13, 3), (7.5, 8.5))
        elif name == "refresh":
            draw.arc((*p(3, 3), *p(13, 13)), start=200, end=470, fill=color, width=w)
            draw.polygon([p(3.2, 2.2), p(3.2, 7.2), p(8, 6.2)], fill=color)
        else:
            raise ValueError(f"Unknown icon: {name}")
        return image.resize((size, size), Image_module.Resampling.LANCZOS)

    def get(self, name: str, color_key: str = "ink") -> PhotoImage:
        """
        color_key names a Palette attribute; the image follows it across theme changes.
        """
        key = (name, color_key)
        if key not in self._images:
            color = self._colors.get(color_key, "#808080")
            self._images[key] = PhotoImage(
                master=self._root, image=self._draw(name, color, self.SIZE, self.SCALE)
            )
        return self._images[key]

    def apply(self, palette: Palette) -> None:
        self._colors = {
            field: getattr(palette, field) for field in palette.__dataclass_fields__
        }
        for (name, color_key), image in self._images.items():
            image.paste(self._draw(name, self._colors[color_key], self.SIZE, self.SCALE))


def checkbox_image(palette: Palette, *, checked: bool, hover: bool = False) -> Image_module.Image:
    """
    The checkbox indicator, drawn at 4x: a rounded square, filled with ink when checked.
    """
    size, gap, scale = 18, 8, 4
    s = size * scale
    image = Image_module.new("RGBA", ((size + gap) * scale, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    box = (1 * scale, 1 * scale, (size - 1) * scale - 1, (size - 1) * scale - 1)
    if checked:
        draw.rounded_rectangle(box, radius=4 * scale, fill=palette.ink)
        w = round(2 * scale)
        points = [(5 * scale, 9.5 * scale), (8 * scale, 12.5 * scale), (13 * scale, 6 * scale)]
        draw.line(points, fill=palette.panel, width=w, joint="curve")
        r = w / 2
        for x, y in (points[0], points[-1]):
            draw.ellipse((x - r, y - r, x + r, y + r), fill=palette.panel)
    else:
        draw.rounded_rectangle(
            box,
            radius=4 * scale,
            fill=palette.well,
            outline=palette.muted if hover else palette.faint,
            width=round(1.5 * scale),
        )
    return image.resize((size + gap, size), Image_module.Resampling.LANCZOS)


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


class NavBar:
    """
    A flat row of tabs, each switching the page shown in a shared content area.
    Ctrl+Tab / Ctrl+Shift+Tab and Ctrl+1..9 switch pages from the keyboard.
    """
    def __init__(
        self,
        manager: GUIManager,
        master: ttk.Widget,
        content: ttk.Widget,
        *,
        style: str = "Nav",
        marker: bool = True,
    ):
        self._manager = manager
        self._content = content
        self._style = style
        self._marker = marker
        self.frame = ttk.Frame(master, style=f"{style}Bar.TFrame")
        self._var = IntVar(self.frame, 0)
        self._pages: list[ttk.Widget] = []
        self._marks: list[ttk.Frame] = []
        self._callbacks: list[abc.Callable[[], Any]] = []
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=1)

    def add(self, page: ttk.Widget, *, name: str, image: PhotoImage | None = None) -> int:
        index = len(self._pages)
        self._pages.append(page)
        page.grid(in_=self._content, column=0, row=0, sticky="nsew")
        item = ttk.Frame(self.frame, style=f"{self._style}Bar.TFrame")
        item.grid(column=index, row=0, sticky="nsew", padx=(0, 4))
        button = ttk.Radiobutton(
            item,
            text=name,
            value=index,
            variable=self._var,
            command=self._changed,
            style=f"{self._style}.TRadiobutton",
            takefocus=True,
        )
        if image is not None:
            button.configure(image=image, compound="left")  # type: ignore[arg-type]
        button.grid(column=0, row=0, sticky="nsew")
        if self._marker:
            mark = ttk.Frame(item, height=3, style="NavMark.TFrame")
            mark.grid(column=0, row=1, sticky="ew")
            self._marks.append(mark)
        self._show(self._var.get())
        return index

    def _show(self, index: int) -> None:
        if 0 <= index < len(self._pages):
            self._pages[index].tkraise()
        for i, mark in enumerate(self._marks):
            mark.configure(style="NavMarkOn.TFrame" if i == index else "NavMark.TFrame")

    def _changed(self) -> None:
        self._show(self._var.get())
        # don't leave the focus on a widget of a page that's now hidden
        self._manager._root.focus_set()
        for callback in self._callbacks:
            callback()

    def select(self, index: int) -> None:
        if self._var.get() != index:
            self._var.set(index)
            self._changed()

    def step(self, amount: int) -> None:
        if self._pages:
            self.select((self.current_tab() + amount) % len(self._pages))

    def current_tab(self) -> int:
        return self._var.get()

    def add_view_event(self, callback: abc.Callable[[], Any]) -> None:
        self._callbacks.append(callback)


class StatusBar:
    """
    The Twitch status line, shown on the Twitch team panel and the scorebug.
    """
    def __init__(self, manager: GUIManager, card: PlatformCard):
        self._manager = manager
        self._card = card

    def update(self, text: str):
        alerts = self._manager.alerts
        alerts.hide("twitch_connection")
        if self._card._chip_override == "error":
            self._card.set_chip(None)
        if text != _("gui", "status", "idle"):
            alerts.hide("twitch_idle")
        enabled = text != _("gui", "status", "twitch_disabled")
        self._card.set_enabled(enabled)
        self._card.set_status(text)
        button = getattr(self._manager, "_twitch_turn_on", None)
        if button is not None:
            if enabled:
                button.grid_remove()
            else:
                button.grid()

    def clear(self):
        self._card.set_status('')


class _WSEntry(TypedDict):
    status: str
    topics: int


class WebsocketStatus:
    """
    Technical details about the Twitch websocket connections. Lives on the Help page.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self.frame = frame = ttk.Frame(master, style="Panel.TFrame", padding=(18, 14, 18, 16))
        ttk.Label(
            frame, text=_("gui", "websocket", "name"), style="PanelSection.TLabel"
        ).grid(column=0, row=0, columnspan=3, sticky="w", pady=(0, 8))
        self._status_var = StringVar(frame)
        self._topics_var = StringVar(frame)
        ttk.Label(
            frame,
            text='\n'.join(
                _("gui", "websocket", "websocket").format(id=i)
                for i in range(1, MAX_WEBSOCKETS + 1)
            ),
            style="MS.TLabel",
        ).grid(column=0, row=1, sticky="nw")
        ttk.Label(
            frame,
            textvariable=self._status_var,
            width=16,
            justify="left",
            style="MS.TLabel",
        ).grid(column=1, row=1, sticky="nw", padx=(8, 0))
        ttk.Label(
            frame,
            textvariable=self._topics_var,
            width=(DIGITS * 2 + 1),
            justify="right",
            style="MS.TLabel",
        ).grid(column=2, row=1, sticky="ne")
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
    The Twitch account line, at the bottom of the Twitch team panel.
    The login button only shows up when Twitch is actually waiting for it,
    together with a note on the problem strip.
    """
    def __init__(self, manager: GUIManager, card: PlatformCard):
        self._manager = manager
        self._card = card
        frame = card.footer
        self._var = StringVar(frame)
        ttk.Label(
            frame, textvariable=self._var, style="PanelMuted.TLabel"
        ).grid(column=0, row=0, sticky="w")
        # NOTE: These are kept for the legacy login flows, but aren't displayed
        self._login_entry = PlaceholderEntry(frame, placeholder=_("gui", "login", "username"))
        self._pass_entry = PlaceholderEntry(
            frame, placeholder=_("gui", "login", "password"), show='•'
        )
        self._token_entry = PlaceholderEntry(frame, placeholder=_("gui", "login", "twofa_code"))

        self._confirm = asyncio.Event()
        self._button = ttk.Button(
            frame,
            text=_("gui", "login", "button"),
            command=self._confirm.set,
            state="disabled",
            style="Accent.TButton",
        )
        self._button.grid(column=1, row=0, sticky="e", padx=(12, 0))
        self._button.grid_remove()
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
        alerts = self._manager.alerts
        try:
            self._button.config(state="normal")
            self._button.grid()
            self._card.set_chip("login")
            alerts.show(
                "twitch_login",
                _("gui", "alerts", "twitch_login"),
                action=_("gui", "alerts", "login"),
                command=self._confirm.set,
                platform="twitch",
            )
            await self._manager.coro_unless_closed(self._confirm.wait())
        finally:
            alerts.hide("twitch_login")
            self._button.config(state="disabled")
            self._button.grid_remove()
            self._card.set_chip(None)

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
        self._manager.scorebug.update("twitch", sub=status)


def format_duration(minutes: int, seconds: int = 0) -> str:
    hours, minutes = divmod(max(minutes, 0), 60)
    return f"{hours}:{minutes:02}:{seconds:02}"


class _Side(TypedDict):
    name: str
    sub: str
    score: str
    clock: str
    progress: float
    percent: str
    chip: str
    enabled: bool


class Scorebug:
    """
    The signature of the window: a broadcast score graphic with Twitch and Kick as the
    two teams. Each side is its platform's plate, the score (drops claimed in the campaign
    being mined) and the clock (time left on the current drop), facing the other side.

    Drawn on a canvas, so the plates can have their slanted broadcast edges.
    """
    HEIGHT = 96
    GAP = 14  # between the two sides
    SLANT = 16  # horizontal run of each slanted edge
    SEAM = 4  # between the segments of one side

    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.canvas = tk.Canvas(
            master, height=self.HEIGHT, highlightthickness=0, borderwidth=0, takefocus=False
        )
        dash = "0:00:00"
        self._sides: dict[str, _Side] = {
            platform: _Side(
                name=name,
                sub='',
                score="–",
                clock=dash,
                progress=0.0,
                percent='',
                chip="idle",
                enabled=True,
            )
            for platform, name in (("twitch", "Twitch"), ("kick", "Kick"))
        }
        self._pending: str | None = None
        self._flash: dict[str, int] = {}
        self.stacked: bool = False
        self.canvas.bind("<Configure>", lambda event: self.redraw())

    FLASH_STEPS = 12

    @staticmethod
    def _claimed(score: str) -> int | None:
        claimed, _, total = score.partition("/")
        return int(claimed) if claimed.isdigit() and total.isdigit() else None

    def _animate(self, platform: str) -> None:
        # the one authored motion: a claim lights the score plate, then it fades back
        steps = self._flash.get(platform, 0) - 1
        if steps <= 0:
            self._flash.pop(platform, None)
        else:
            self._flash[platform] = steps
            self.canvas.after(50, self._animate, platform)
        self.redraw()

    def update(self, platform: str, **fields: Any) -> None:
        side = self._sides[platform]
        changed = False
        if "score" in fields:
            before, after = self._claimed(side["score"]), self._claimed(fields["score"])
            if before is not None and after is not None and after > before:
                if platform not in self._flash:
                    self.canvas.after(50, self._animate, platform)
                self._flash[platform] = self.FLASH_STEPS
        for key, value in fields.items():
            if side.get(key) != value:
                side[key] = value  # type: ignore[literal-required]
                changed = True
        if changed and self._pending is None:
            # coalesce several updates into a single redraw
            self._pending = self.canvas.after_idle(self.redraw)

    def _clock_width(self, text: str, font: Font) -> int:
        digit = max(font.measure(d) for d in "0123456789")
        return sum(digit if c.isdigit() else font.measure(c) for c in text)

    def _draw_clock(
        self, text: str, x: float, y: float, *, font: Font, fill: str, anchor: str
    ) -> None:
        """
        The display face has proportional digits, so a ticking clock would jitter.
        Every digit gets a cell of the same width instead.
        """
        digit = max(font.measure(d) for d in "0123456789")
        width = self._clock_width(text, font)
        left = x - width if anchor == "e" else x
        for char in text:
            w = digit if char.isdigit() else font.measure(char)
            self.canvas.create_text(
                left + w / 2, y, text=char, font=font, fill=fill, anchor="center"
            )
            left += w

    def redraw(self) -> None:
        self._pending = None
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        if width <= 1:
            return
        p = self._manager.palette
        canvas.configure(background=p.ground)
        if self.stacked:
            # narrow window: Twitch's row above Kick's, each the full width
            for row, (platform, mirrored) in enumerate((("twitch", False), ("kick", True))):
                start = len(canvas.find_all())
                self._draw_side(platform, width, width, mirrored, p)
                for item in canvas.find_all()[start:]:
                    canvas.move(item, 0, row * (self.STACKED_HEIGHT + self.ROW_GAP))
            return
        half = (width - self.GAP) / 2
        for platform, mirrored in (("twitch", False), ("kick", True)):
            self._draw_side(platform, half, width, mirrored, p)

    ROW_GAP = 8
    STACKED_HEIGHT = 84  # each row, when the two sides are stacked

    def set_stacked(self, stacked: bool) -> None:
        if stacked != self.stacked:
            self.stacked = stacked
            height = self.STACKED_HEIGHT * 2 + self.ROW_GAP if stacked else self.HEIGHT
            self.canvas.configure(height=height)
            self.redraw()

    def _draw_side(
        self, platform: str, half: float, width: float, mirrored: bool, p: Palette
    ) -> None:
        canvas = self.canvas
        fonts = self._manager._fonts
        side = self._sides[platform]
        H = self.STACKED_HEIGHT if self.stacked else self.HEIGHT
        K = self.SLANT
        S = self.SEAM
        plate_fill = p.twitch if platform == "twitch" else p.kick
        plate_ink = p.twitch_ink if platform == "twitch" else p.kick_ink
        bar = p.twitch_on_plate if platform == "twitch" else p.kick_on_plate

        def X(x: float) -> float:
            # mirror the Kick side, so the two clocks face each other
            return width - x if mirrored else x

        def poly(points: list[tuple[float, float]], fill: str) -> None:
            canvas.create_polygon(
                *(coord for x, y in points for coord in (X(x), y)), fill=fill, outline=''
            )

        compact = half < 470
        plate_w = 150 if compact else 196
        score_w = 0 if half < 360 else (84 if compact else 104)
        # the platform's plate
        poly([(0, 0), (plate_w, 0), (plate_w - K, H), (0, H)], plate_fill)
        text_x = 18
        canvas.create_text(
            X(text_x), 14, text=side["name"].upper(), font=fonts["plate"],
            fill=plate_ink, anchor="ne" if mirrored else "nw",
        )
        sub = side["sub"]
        if sub:
            max_sub = plate_w - K - text_x - 8
            font = fonts["small"]
            while sub and font.measure(sub) > max_sub:
                sub = sub[:-2] + "…" if len(sub) > 2 else ''
            canvas.create_text(
                X(text_x), H - 16, text=sub, font=font, fill=plate_ink,
                anchor="se" if mirrored else "sw",
            )
        # the score: drops claimed in the campaign being mined
        x0 = plate_w + S
        if score_w:
            # a claim flashes the score plate in amber, fading back to the plate
            flash = self._flash.get(platform, 0) / self.FLASH_STEPS
            score_fill = blend(p.plate, p.loot, flash) if flash else p.plate
            poly([(x0, 0), (x0 + score_w, 0), (x0 + score_w - K, H), (x0 - K, H)], score_fill)
            centre = x0 + (score_w - K) / 2
            has_score = side["enabled"] and "/" in side["score"]
            canvas.create_text(
                X(centre), H / 2 - 8, text=side["score"], font=fonts["score"],
                fill=(
                    blend(p.loot, p.plate, flash) if flash
                    else p.loot if has_score else p.plate_muted
                ),
                anchor="center",
            )
            canvas.create_text(
                X(centre), H - 15, text=_("gui", "card", "score").upper(),
                font=fonts["plate_small"],
                fill=blend(p.plate_muted, p.plate, flash) if flash else p.plate_muted,
                anchor="center",
            )
            x0 += score_w + S
        # the clock: time left on the current drop
        x1 = half
        poly([(x0, 0), (x1, 0), (x1, H), (x0 - K, H)], p.plate)
        enabled = side["enabled"]
        clock_font = fonts["clock"]
        clock_x = x0 + 12
        self._draw_clock(
            side["clock"],
            X(clock_x),
            H / 2 - 6,
            font=clock_font,
            fill=p.plate_ink if enabled and side["chip"] == "mining" else p.plate_muted,
            anchor="e" if mirrored else "w",
        )
        clock_end = clock_x + self._clock_width(side["clock"], clock_font)
        # the state chip and the drop's percentage, on the far side of the clock
        chip_text = _("gui", "chip", side["chip"]).upper() if side["chip"] else ''
        chip_font = fonts["chip"]
        chip_w = chip_font.measure(chip_text) + 16
        right = x1 - 14
        if chip_text and right - chip_w > clock_end + 12:
            chip_fill, chip_ink = {
                "mining": (bar, p.plate),
                "login": (p.danger, p.plate),
                "error": (p.danger, p.plate),
            }.get(side["chip"], (p.plate_rule, p.plate_muted))
            top = 14
            a, b = X(right - chip_w), X(right)
            canvas.create_rectangle(
                min(a, b), top, max(a, b), top + 20, fill=chip_fill, outline=''
            )
            canvas.create_text(
                (a + b) / 2, top + 10, text=chip_text, font=chip_font, fill=chip_ink,
                anchor="center",
            )
            if side["percent"] and enabled:
                canvas.create_text(
                    X(right), top + 42, text=side["percent"], font=fonts["section"],
                    fill=bar, anchor="w" if mirrored else "e",
                )
        # the drop's progress, along the bottom of the clock
        bar_y = H - 9
        bx0, bx1 = x0 + 4, x1 - 14
        a, b = X(bx0), X(bx1)
        canvas.create_rectangle(
            min(a, b), bar_y, max(a, b), bar_y + 4, fill=p.plate_rule, outline=''
        )
        progress = max(0.0, min(side["progress"], 1.0)) if enabled else 0.0
        if progress > 0:
            end = X(bx0 + (bx1 - bx0) * progress)
            canvas.create_rectangle(
                min(a, end), bar_y, max(a, end), bar_y + 4, fill=bar, outline=''
            )


class AlertStrip:
    """
    What needs the user, above the scorebug. Problems (logged out, blocked, unlinked)
    sit on a red tint; notes (nothing to mine) on a quiet panel. Hidden while all's well.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.frame = ttk.Frame(master)
        self.frame.columnconfigure(0, weight=1)
        self._alerts: dict[
            str, tuple[str, str | None, abc.Callable[[], Any] | None, bool]
        ] = {}
        self._expanded: bool = False
        self._dismiss: dict[str, abc.Callable[[], Any]] = {}
        # in a narrow window only the first alert shows, the rest behind "+N more"
        self.narrow: bool = False

    def set_narrow(self, narrow: bool) -> None:
        if narrow != self.narrow:
            self.narrow = narrow
            self._rebuild()

    MAX_ROWS = 2

    def _expand(self) -> None:
        self._expanded = True
        self._rebuild()

    def show(
        self,
        key: str,
        text: str,
        *,
        action: str | None = None,
        command: abc.Callable[[], Any] | None = None,
        platform: str = '',
        note: bool = False,
        dismiss: abc.Callable[[], Any] | None = None,
    ) -> None:
        alert = (text, action, command, note)
        previous = self._alerts.get(key)
        self._alerts[key] = alert
        had_dismiss = key in self._dismiss
        if dismiss is not None:
            self._dismiss[key] = dismiss
        else:
            self._dismiss.pop(key, None)
        if had_dismiss != (dismiss is not None):
            previous = None
        # a new command alone (like a fresh link to open) doesn't need the strip rebuilt:
        # the buttons look their command up when pressed
        if previous is None or previous[:2] + previous[3:] != alert[:2] + alert[3:]:
            self._rebuild()

    def _run(self, key: str) -> None:
        alert = self._alerts.get(key)
        if alert is not None and alert[2] is not None:
            alert[2]()

    def hide(self, key: str) -> None:
        self._dismiss.pop(key, None)
        if self._alerts.pop(key, None) is not None:
            self._rebuild()

    def _dismissed(self, key: str) -> None:
        dismiss = self._dismiss.pop(key, None)
        self.hide(key)
        if dismiss is not None:
            dismiss()

    def _rebuild(self) -> None:
        frame = self.frame
        for child in frame.winfo_children():
            child.destroy()
        if not self._alerts:
            self._expanded = False
            frame.grid_remove()
            return
        icons = self._manager.icons
        # problems first, then notes; only the first few, so the overview keeps its shape
        alerts = sorted(self._alerts.items(), key=lambda item: item[1][3])
        hidden = 0
        max_rows = 1 if self.narrow else self.MAX_ROWS
        if not self._expanded and len(alerts) > max_rows:
            hidden = len(alerts) - max_rows
            alerts = alerts[:max_rows]
        for row, (key, (text, action, command, note)) in enumerate(alerts):
            kind = "Note" if note else "Alert"
            line = ttk.Frame(frame, style=f"{kind}.TFrame", padding=(14, 8))
            line.grid(column=0, row=row, sticky="ew", pady=(0 if row == 0 else 2, 0))
            line.columnconfigure(1, weight=1)
            ttk.Label(
                line, image=icons.get("alert", "muted" if note else "danger"),
                style=f"{kind}.TLabel",
            ).grid(column=0, row=0, sticky="w", padx=(0, 10))
            label = ttk.Label(line, text=text, style=f"{kind}.TLabel", wraplength=760)
            label.grid(column=1, row=0, sticky="w")
            line.bind(
                "<Configure>",
                lambda e, label=label: wrap_to(label, e.width - 260 - WRAP_SLACK),
            )
            if action and command is not None:
                ttk.Button(
                    line, text=action, command=partial(self._run, key),
                    style="TButton" if note else "Accent.TButton",
                ).grid(column=2, row=0, sticky="e", padx=(12, 0))
            if key in self._dismiss:
                ttk.Button(
                    line,
                    image=icons.get("close"),  # type: ignore[arg-type]
                    command=partial(self._dismissed, key),
                    style="Icon.TButton",
                ).grid(column=3, row=0, sticky="e", padx=(6, 0))
        if hidden:
            # the "+N more" row takes the tint of the row above it
            last_note = alerts[-1][1][3]
            more = ttk.Frame(
                frame, style="Note.TFrame" if last_note else "Alert.TFrame",
                padding=(40, 0, 14, 8),
            )
            more.grid(column=0, row=len(alerts), sticky="ew")
            ttk.Button(
                more, text=_("gui", "card", "more").format(amount=hidden), command=self._expand
            ).grid(column=0, row=0, sticky="w")
        frame.grid()


def channel_label(name: str, game: Any, viewers: int | None) -> str:
    """
    How a channel reads in the channel picker: "name · game · N viewers".
    """
    parts = [name]
    if game:
        parts.append(str(game))
    if viewers is not None:
        parts.append(_("gui", "kick", "viewers").format(viewers=f"{viewers:,}"))
    return "  ·  ".join(parts)


class PlatformCard:
    """
    A team panel: what one platform is mining, under its side of the scorebug.
    Game and campaign up top, the campaign's drops as a list (claimed ones in amber,
    the one being mined lit in the platform's colour, the rest waiting), and the
    status and account line at the bottom.
    """
    MAX_CLAIMED = 1
    MAX_NEXT = 2
    PICKER_WIDTH = 26

    def __init__(self, manager: GUIManager, master: ttk.Widget, *, platform: str, title: str):
        self._manager = manager
        self.platform: str = platform
        self._title = title
        self._scorebug = manager.scorebug
        self.frame = body = ttk.Frame(master, style="Panel.TFrame", padding=(18, 14, 18, 14))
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
        self._showing: bool = False
        self._enabled: bool = True
        self._chip_override: str | None = None
        self._chip_map: dict[str, str] = {}
        self._claimed_total = (0, 0)
        # game and campaign
        self._game_label = ttk.Label(
            body, textvariable=self.game_var, style="PanelHeading.TLabel", wraplength=380
        )
        self._game_label.grid(column=0, row=0, sticky="w")
        self._campaign_label = ttk.Label(
            body, textvariable=self.campaign_var, style="PanelMuted.TLabel", wraplength=380
        )
        self._campaign_label.grid(column=0, row=1, sticky="w", pady=(2, 0))
        # the drops in the campaign
        self._drops = ttk.Frame(body, style="Well.TFrame", padding=(10, 6))
        self._drops.grid(column=0, row=2, sticky="ew", pady=(12, 0))
        self._drops.columnconfigure(1, weight=1)
        self._campaign_line = ttk.Label(
            body, textvariable=self.campaign_line_var, style="PanelFaint.TLabel", wraplength=380
        )
        self._campaign_line.grid(column=0, row=3, sticky="w", pady=(6, 0))
        body.rowconfigure(4, weight=1)
        # status and account
        ttk.Frame(body, style="Rule.TFrame", height=1).grid(
            column=0, row=5, sticky="ew", pady=(12, 10)
        )
        status_row = ttk.Frame(body, style="Panel.TFrame")
        status_row.grid(column=0, row=6, sticky="ew")
        status_row.columnconfigure(0, weight=1)
        self._status_label = ttk.Label(
            status_row, textvariable=self.status_var, style="Panel.TLabel", wraplength=240
        )
        self._status_label.grid(column=0, row=0, sticky="w")
        # the channel being watched, and the others it could switch to
        self._picker = ttk.Frame(status_row, style="Panel.TFrame")
        self._picker.grid(column=1, row=0, sticky="e", padx=(12, 0))
        self._picker_var = StringVar(body)
        self._picker_style = f"{platform.capitalize()}Picker.TCombobox"
        self._popdown_extra: int = 0
        self._compact: bool = False
        self._rows: list[tuple[str, str, str]] = []
        self._picker_box = SelectCombobox(
            self._picker,
            width=self.PICKER_WIDTH,
            style=self._picker_style,
            postcommand=self._widen_popdown,
            textvariable=self._picker_var,
            values=[],
            command=lambda event: self._picker_changed(),
        )
        self._picker_box.grid(column=0, row=0, sticky="ew")
        self._picker_button = ttk.Button(
            self._picker,
            text=_("gui", "channels", "switch"),
            command=self._picker_switch,
            state="disabled",
        )
        self._picker_button.grid(column=1, row=0, sticky="e", padx=(6, 0))
        self._picker_box.grid(column=0, row=0, sticky="e")
        self._picker.grid_remove()
        self._picker_labels: list[str] = []
        self._picker_current: int | None = None
        self._on_switch: abc.Callable[[int], Any] | None = None
        self.footer = ttk.Frame(body, style="Panel.TFrame")
        self.footer.grid(column=0, row=7, sticky="ew", pady=(6, 0))
        self.footer.columnconfigure(0, weight=1)
        body.bind("<Configure>", self._wrap)
        self.clear()

    # channel picker
    def set_channels(
        self,
        labels: list[str],
        current: int | None,
        on_switch: abc.Callable[[int], Any],
    ) -> None:
        """
        The channels this platform could watch (labels), the one being watched (current),
        and what to do when the user switches to another (on_switch gets its index).
        """
        self._on_switch = on_switch
        if not labels:
            self._picker_labels = []
            self._picker_current = None
            self._picker.grid_remove()
            return
        picked = self._picker_var.get()
        keep = (
            picked in labels and picked in self._picker_labels
            and self._picker_labels.index(picked) != self._picker_current
        )
        self._picker_labels = labels
        self._picker_current = current
        self._picker_box.configure(values=labels)
        if not keep:
            # show the channel being watched, unless the user is picking another one
            self._picker_var.set(labels[current] if current is not None else '')
        self._picker_changed()
        self._picker.grid()

    def _widen_popdown(self) -> None:
        """
        Open the list as wide as its longest entry, not just as wide as the box. ttk sizes
        the list to the box, plus the style's postoffset: the extra width goes to the left,
        as the box sits at the right of the panel. Changing a style re-lays out the window,
        so it only happens here, when the list opens and needs a different width.
        """
        box = self._picker_box
        font = self._manager._fonts["body"]
        needed = max((font.measure(label) for label in self._picker_labels), default=0) + 36
        extra = max(needed - box.winfo_width(), 0)
        if extra != self._popdown_extra:
            self._popdown_extra = extra
            self._manager._style.configure(
                self._picker_style, postoffset=(-extra, 0, extra, 0)
            )

    def _picker_changed(self) -> None:
        picked = self._picker_var.get()
        other = (
            picked in self._picker_labels
            and self._picker_labels.index(picked) != self._picker_current
        )
        self._picker_button.configure(state="normal" if other else "disabled")
        self._picker_button.configure(style="Accent.TButton" if other else "TButton")

    def _picker_switch(self) -> None:
        picked = self._picker_var.get()
        if picked in self._picker_labels and self._on_switch is not None:
            self._picker_button.configure(state="disabled", style="TButton")
            self._on_switch(self._picker_labels.index(picked))

    def _wrap(self, event: tk.Event[ttk.Frame]) -> None:
        width = event.width - 36 - WRAP_SLACK
        for label in (self._game_label, self._campaign_label, self._campaign_line):
            wrap_to(label, width)
        # the status shares its row with the channel picker, when it's shown
        picker = self._picker.winfo_reqwidth() + 12 if self._picker.winfo_manager() else 0
        wrap_to(self._status_label, width - picker)

    # chip and status
    def set_chip_map(self, mapping: dict[str, str]) -> None:
        """
        Maps status texts to the scorebug chip they show: off, idle, login, error, busy.
        Any other status shows "mining" while a drop is displayed, and "busy" otherwise.
        """
        self._chip_map = mapping
        self._update_chip()

    def set_chip(self, chip: str | None) -> None:
        self._chip_override = chip
        self._update_chip()

    def _update_chip(self) -> None:
        status = self.status_var.get()
        chip = self._chip_override or self._chip_map.get(status)
        if chip is None:
            chip = "mining" if self._showing else ("busy" if status else "idle")
        self._scorebug.update(self.platform, chip=chip, enabled=self._enabled)

    def set_status(self, text: str) -> None:
        self.status_var.set(text)
        self._update_chip()

    def set_enabled(self, enabled: bool) -> None:
        if enabled != self._enabled:
            self._enabled = enabled
            if not self._showing:
                self.clear()
            self._update_chip()

    # drop display
    def clear(self) -> None:
        self._showing = False
        if self._enabled:
            self.game_var.set(_("gui", "card", "nothing"))
            self.campaign_var.set(_("gui", "card", "nothing_hint"))
        else:
            self.game_var.set(_("gui", "card", f"{self.platform}_off"))
            self.campaign_var.set('')
        self.reward_var.set('')
        self.remaining_var.set(format_duration(0))
        self.percent_var.set('')
        self.progress_var.set(0.0)
        self.campaign_line_var.set('')
        self.campaign_progress_var.set(0.0)
        self._claimed_total = (0, 0)
        self._drops.grid_remove()
        self._campaign_line.grid_remove()
        self._scorebug.update(
            self.platform, score="–", clock="0:00:00", progress=0.0, percent=''
        )
        self._update_chip()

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
        self._showing = True
        self.game_var.set(game)
        self.campaign_var.set(campaign)
        self.reward_var.set(reward)
        self.progress_var.set(progress)
        self.percent_var.set(f"{progress:.0%}")
        self.campaign_progress_var.set(campaign_progress)
        self._claimed_total = (claimed, total)
        self._campaign_line.grid()
        self._scorebug.update(
            self.platform, score=f"{claimed}/{total}", progress=progress, percent=f"{progress:.0%}"
        )
        self._update_chip()

    def set_times(self, drop_remaining: str, campaign_remaining: str) -> None:
        self.remaining_var.set(drop_remaining)
        claimed, total = self._claimed_total
        if self._showing:
            self.campaign_line_var.set(
                _("gui", "card", "campaign_line").format(
                    claimed=claimed, total=total, time=campaign_remaining
                )
            )
            self._scorebug.update(self.platform, clock=drop_remaining)

    def set_compact(self, compact: bool) -> None:
        if compact != self._compact:
            self._compact = compact
            self._picker_box.configure(width=self.PICKER_WIDTH - (6 if compact else 0))
            self.set_drops(self._rows)

    def set_drops(self, rows: list[tuple[str, str, str]]) -> None:
        """
        rows: (reward name, state, detail), state being "claimed", "current" or "next",
        in the order they're earned. Shows the last claimed ones, the current one,
        and the next few.
        """
        self._rows = rows
        frame = self._drops
        for child in frame.winfo_children():
            child.destroy()
        if not rows:
            frame.grid_remove()
            return
        current = next((i for i, row in enumerate(rows) if row[1] == "current"), None)
        if current is None:
            current = next((i for i, row in enumerate(rows) if row[1] != "claimed"), len(rows))
        start = max(0, current - self.MAX_CLAIMED)
        # a narrow window shows one drop less, to keep room for the activity log
        end = min(len(rows), current + 1 + self.MAX_NEXT - self._compact)
        hidden = len(rows) - (end - start)
        icons = self._manager.icons
        team = "twitch_text" if self.platform == "twitch" else "kick_text"
        team_style = "WellTwitch.TLabel" if self.platform == "twitch" else "WellKick.TLabel"
        for row, (name, state, detail) in enumerate(rows[start:end]):
            if state == "claimed":
                icon, name_style, detail_style = icons.get("check", "loot_text"), \
                    "Well.TLabel", "WellLoot.TLabel"
            elif state == "current":
                icon, name_style, detail_style = icons.get("play", team), \
                    "WellStrong.TLabel", team_style
            else:
                icon, name_style, detail_style = icons.get("dot", "faint"), \
                    "WellMuted.TLabel", "WellFaint.TLabel"
            pady = (4, 4)
            ttk.Label(frame, image=icon, style="Well.TLabel").grid(
                column=0, row=row, sticky="w", padx=(0, 8), pady=pady
            )
            ttk.Label(frame, text=name, style=name_style).grid(
                column=1, row=row, sticky="w", pady=pady
            )
            ttk.Label(frame, text=detail, style=detail_style).grid(
                column=2, row=row, sticky="e", padx=(12, 0), pady=pady
            )
        if hidden > 0:
            ttk.Label(
                frame, text=_("gui", "card", "more").format(amount=hidden), style="WellFaint.TLabel"
            ).grid(column=1, row=end - start, columnspan=2, sticky="w", pady=(2, 4))
        frame.grid()


class CampaignProgress:
    """
    Drives the Twitch team panel and the Twitch side of the scorebug,
    including the seconds countdown.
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

    @staticmethod
    def drop_rows(current: TimedDrop) -> list[tuple[str, str, str]]:
        campaign = current.campaign
        drops = [
            drop for drop in campaign.drops
            if drop.required_minutes > 0 or drop.is_claimed
        ]
        drops.sort(key=lambda d: getattr(d, "total_required_minutes", d.required_minutes))
        rows: list[tuple[str, str, str]] = []
        for drop in drops:
            if drop.is_claimed:
                rows.append((drop.rewards_text(), "claimed", _("gui", "card", "claimed")))
            elif drop.id == current.id:
                rows.append((
                    drop.rewards_text(),
                    "current",
                    _("gui", "card", "minutes_of").format(
                        current=drop.current_minutes, required=drop.required_minutes
                    ),
                ))
            else:
                rows.append((
                    drop.rewards_text(),
                    "next",
                    _("gui", "card", "minutes").format(minutes=drop.required_minutes),
                ))
        return rows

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
        self._card.set_drops(self.drop_rows(drop))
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
    A platform's activity log, under its team panel. Claimed drops are highlighted in amber.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._manager = manager
        self.frame = frame = ttk.Frame(master, style="Panel.TFrame")
        frame.rowconfigure(0, weight=1)  # let the text expand
        frame.columnconfigure(0, weight=1)
        yscroll = ttk.Scrollbar(frame, orient="vertical")
        # half the window wide: long messages wrap, indented under the message
        self._text = tk.Text(
            frame,
            width=40,
            height=6,
            wrap="word",
            state="disabled",
            relief="flat",
            borderwidth=0,
            padx=10,
            pady=8,
            spacing1=2,
            spacing3=2,
            highlightthickness=0,
            exportselection=False,
            yscrollcommand=yscroll.set,
        )
        yscroll.config(command=self._text.yview)
        self._text.grid(column=0, row=0, sticky="nsew")
        yscroll.grid(column=1, row=0, sticky="ns")
        # message prefixes that get highlighted
        self._loot_markers: list[str] = [
            marker for marker in (
                _("status", "claimed_drop").split("{", 1)[0].strip(),
                _("kick", "claimed").split("{", 1)[0].strip(),
            ) if marker
        ]

    def print(self, message: str):
        stamp = datetime.now().strftime("%X")
        text = self._text
        text.config(state="normal")
        for line in message.split('\n'):
            text.insert("end", stamp, ("stamp", "line"))
            text.insert("end", "\t", "line")
            tags = ("loot",) if any(marker in line for marker in self._loot_markers) else ()
            text.insert("end", f"{line}\n", ("line", *tags))
        text.see("end")  # scroll to the newly added line
        text.config(state="disabled")

    def configure_theme(self, palette: Palette, fonts: dict[str, Font]):
        self._text.config(
            bg=palette.well,
            fg=palette.ink,
            insertbackground=palette.ink,
            selectbackground=palette.select,
            selectforeground=palette.ink,
            font=fonts["body"],
        )
        self._text.tag_configure("stamp", foreground=palette.faint)
        self._text.tag_configure("loot", foreground=palette.loot_text, font=fonts["body_bold"])
        # the messages line up after the timestamps, wrapped lines too
        sample = datetime(2000, 1, 1, 22, 22, 22).strftime("%X")
        indent = fonts["body"].measure(sample) + 16
        self._text.configure(tabs=(indent,))
        self._text.tag_configure("line", lmargin2=indent)


class _Buttons(TypedDict):
    frame: ttk.Frame
    switch: ttk.Button


class ChannelList:
    """
    The Twitch channels being tracked. Shares the bottom of the overview with the activity
    log; its Switch button lives in that pane's header, given as buttons_master.
    """
    def __init__(self, manager: GUIManager, master: ttk.Widget, buttons_master: ttk.Widget):
        self._manager = manager
        self.frame = frame = ttk.Frame(master, style="Panel.TFrame")
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        buttons_frame = ttk.Frame(buttons_master, style="Panel.TFrame")
        self._buttons: _Buttons = {
            "frame": buttons_frame,
            "switch": ttk.Button(
                buttons_frame,
                text=_("gui", "channels", "switch"),
                state="disabled",
                command=manager._twitch.state_change(State.CHANNEL_SWITCH),
            ),
        }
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
        self._picker_pending: str | None = None
        self._add_column("#0", '', width=0)
        self._add_column(
            "channel", _("gui", "channels", "headings", "channel"), width=100, anchor='w'
        )
        self._add_column(
            "status",
            _("gui", "channels", "headings", "status"),
            width_template=[
                plain(_("gui", "channels", "online")),
                plain(_("gui", "channels", "pending")),
                plain(_("gui", "channels", "offline")),
            ],
            anchor="w",
        )
        self._add_column("game", _("gui", "channels", "headings", "game"), width=50, anchor="w")
        yes_no = [plain(_("gui", "channels", "yes")), plain(_("gui", "channels", "no"))]
        self._add_column(
            "drops",
            _("gui", "channels", "headings", "drops"),
            width_template=[_("gui", "channels", "headings", "drops"), *yes_no],
        )
        self._add_column(
            "viewers",
            _("gui", "channels", "headings", "viewers"),
            width_template=[_("gui", "channels", "headings", "viewers"), "1234567"],
            anchor="e",
        )
        self._add_column(
            "acl_base",
            _("gui", "channels", "headings", "acl_base"),
            width_template=[_("gui", "channels", "headings", "acl_base"), *yes_no],
        )
        # let the game column take up the remaining space
        table.column("game", stretch=True)
        self._channel_map: dict[str, Channel] = {}
        self._watching: str | None = None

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
        table.column(cid, minwidth=width, width=width, stretch=False, anchor=anchor)

    def _disable_column_resize(self, event):
        if self._table.identify_region(event.x, event.y) == "separator":
            return "break"

    def switch_to(self, iid: str) -> None:
        """
        Switch to the channel: the Twitch miner switches to the selected channel,
        if it can earn drops there.
        """
        if iid in self._channel_map:
            self._table.selection_set(iid)
            self._manager._twitch.change_state(State.CHANNEL_SWITCH)
            # The table isn't shown, so the selection can't be seen or cleared by the user.
            # Left in place, it would keep steering later automatic switches back to this
            # channel - clear it once the switch has been handled.
            self._table.after(5000, self._clear_switch, iid)

    def _clear_switch(self, iid: str) -> None:
        if self._table.selection() == (iid,):
            self.clear_selection()

    def _update_picker(self) -> None:
        # coalesce: channels are often added and updated many at a time
        if self._picker_pending is None:
            self._picker_pending = self._table.after_idle(self._refresh_picker)

    def _refresh_picker(self) -> None:
        self._picker_pending = None
        channels = [
            channel for iid, channel in self._channel_map.items()
            if channel.online and channel.drops_enabled or iid == self._watching
        ]
        channels.sort(key=lambda ch: (ch.iid != self._watching, -(ch.viewers or 0)))
        iids = [channel.iid for channel in channels]
        labels = [
            channel_label(channel.name, channel.game, channel.viewers) for channel in channels
        ]
        current = iids.index(self._watching) if self._watching in iids else None
        self._manager.twitch_card.set_channels(
            labels, current, lambda index: self.switch_to(iids[index])
        )

    def _selected(self, event):
        selection = self._table.selection()
        if selection:
            self._buttons["switch"].config(state="normal")
        else:
            self._buttons["switch"].config(state="disabled")

    def _measure(self, text: str) -> int:
        # we need this because columns have 9-10 pixels of padding that cuts text off
        return self._font.measure(text) + 24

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

    def configure_theme(self, palette: Palette, fonts: dict[str, Font]) -> None:
        self._font = fonts["body"]
        self._table.tag_configure(
            "watching", background=palette.twitch_tint, foreground=palette.ink
        )
        self._table.tag_configure("offline", foreground=palette.faint)
        self._table.tag_configure("pending", foreground=palette.muted)
        self.shrink()

    def _tags(self, iid: str) -> tuple[str, ...]:
        channel = self._channel_map.get(iid)
        if iid == self._watching:
            return ("watching",)
        if channel is not None and not channel.online:
            return ("pending",) if channel.pending_online else ("offline",)
        return ()

    def clear_watching(self):
        watching, self._watching = self._watching, None
        if watching is not None and self._table.exists(watching):
            self._table.item(watching, tags=self._tags(watching))
        self._update_picker()

    def set_watching(self, channel: Channel):
        self.clear_watching()
        iid = channel.iid
        self._watching = iid
        self._table.item(iid, tags=self._tags(iid))
        # the switch this selection asked for is done
        if self._table.selection() == (iid,):
            self.clear_selection()
        self._update_picker()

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
        self._watching = None
        self._update_picker()
        self.shrink()

    def display(self, channel: Channel, *, add: bool = False):
        iid = channel.iid
        if not add and iid not in self._channel_map:
            # the channel isn't on the list and we're not supposed to add it
            return
        yes, no = plain(_("gui", "channels", "yes")), plain(_("gui", "channels", "no"))
        # ACL-based
        acl_based = yes if channel.acl_based else no
        # status
        if channel.online:
            status = plain(_("gui", "channels", "online"))
        elif channel.pending_online:
            status = plain(_("gui", "channels", "pending"))
        else:
            status = plain(_("gui", "channels", "offline"))
        # game
        game = str(channel.game or '')
        # drops
        drops = yes if channel.drops_enabled else no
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
            self._table.item(iid, tags=self._tags(iid))
            self._update_picker()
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
            self._table.item(iid, tags=self._tags(iid))
            self._update_picker()

    def remove(self, channel: Channel):
        iid = channel.iid
        if iid == self._watching:
            self._watching = None
        del self._channel_map[iid]
        self._update_picker()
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
            self._button.grid(column=0, row=0, sticky="e")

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
        manager.nav.add_view_event(self._on_tab_switched)
        # Filtering options: a toolbar over the campaigns
        filter_frame = ttk.Frame(master)
        filter_frame.grid(column=0, row=0, columnspan=2, sticky="ew", pady=(0, 12))
        self._filter_show = ttk.Label(
            filter_frame, text=plain(_("gui", "inventory", "filter", "show")), style="Muted.TLabel"
        )
        self._filter_show.grid(column=0, row=0, padx=(0, 14))
        self._filter_checks: list[ttk.Checkbutton] = []
        for icolumn, name in enumerate(
            ("not_linked", "upcoming", "expired", "excluded", "finished"), start=1
        ):
            check = ttk.Checkbutton(
                filter_frame,
                text=plain(_("gui", "inventory", "filter", name)),
                variable=self._filters[name],
                command=self.refresh,
            )
            check.grid(column=icolumn, row=0, padx=(0, 18))
            self._filter_checks.append(check)
        filter_frame.columnconfigure(icolumn + 1, weight=1)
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
        self._main_window = self._canvas.create_window(
            0, 0, anchor="nw", window=self._main_frame
        )
        self._main_frame.columnconfigure(0, weight=1)
        self._campaigns: dict[DropsCampaign, CampaignDisplay] = {}
        self._drops: dict[str, ttk.Label] = {}
        self._tiles: dict[ttk.Frame, list[ttk.Frame]] = {}
        self._layouts: dict[ttk.Frame, list[tuple[int, int]]] = {}
        self._min_width: int = 0
        # per card: the width of its info, and of its tray holding its widest drop
        self._card_sizes: dict[ttk.Frame, tuple[int, int]] = {}
        self._compact: bool = False
        # cards change height as their drops re-wrap: keep the scrollable area in step
        self._main_frame.bind(
            "<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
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
        self._canvas.configure(bg=palette.ground, highlightthickness=0)
        self._spinner.configure(background=palette.ground)
        self._spinner.itemconfigure(self._spinner_track, outline=palette.rule)
        self._spinner.itemconfigure(self._spinner_arc, outline=palette.twitch_text)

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

    def set_compact(self, compact: bool) -> None:
        set_filters_compact(self._filter_show, self._filter_checks, compact)
        if compact != self._compact:
            self._compact = compact
            for tray in self._tiles:
                self._place_tray(tray)
            self._update_min_width()
            self._canvas_update()

    def _place_tray(self, tray: ttk.Frame) -> None:
        # in a narrow window, the drops go under the campaign's info, at the full card width
        if self._compact:
            tray.grid_configure(column=0, row=5, columnspan=4, rowspan=1, padx=0, pady=(12, 0))
        else:
            tray.grid_configure(column=3, row=0, columnspan=1, rowspan=5, padx=(14, 0), pady=0)

    def _update_min_width(self) -> None:
        self._min_width = max(
            (
                # info already counts the card's padding
                max(info, tray + 32) if self._compact else info + tray
                for info, tray in self._card_sizes.values()
            ),
            default=0,
        )

    def current_games(self) -> list[str]:
        """
        The games of the Twitch campaigns running now that still have drops to earn.
        """
        return [
            campaign.game.name for campaign in self._campaigns
            if campaign.active and not campaign.finished and campaign.required_minutes > 0
        ]

    def _is_shown(self) -> bool:
        manager = self._manager
        return (
            manager.nav.current_tab() == manager.CAMPAIGNS_TAB
            and manager.campaign_tabs.current_tab() == manager.TWITCH_CAMPAIGNS
        )

    def _on_tab_switched(self) -> None:
        if self._is_shown():
            # refresh only if we're switching to the tab
            self.refresh()

    def get_status(self, campaign: DropsCampaign) -> tuple[str, str]:
        """
        Returns the status text and the label style to show it with.
        """
        if campaign.active:
            status_text: str = _("gui", "inventory", "status", "active")
            status_style: str = "PanelOk.TLabel"
        elif campaign.upcoming:
            status_text = _("gui", "inventory", "status", "upcoming")
            status_style = "PanelMuted.TLabel"
        else:
            status_text = _("gui", "inventory", "status", "expired")
            status_style = "PanelFaint.TLabel"
        return (plain(status_text), status_style)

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

    TRAY_PADDING = (14, 12)
    TILE_GAP = 22

    def _flow(self, tray: ttk.Frame, width: int) -> None:
        """
        Lay the drops out in rows that fit the tray's width.
        """
        tiles = self._tiles.get(tray)
        if not tiles or width <= 1:
            return
        available = width - 2 * self.TRAY_PADDING[0]
        layout: list[tuple[int, int]] = []
        row = column = used = 0
        for tile in tiles:
            tile_width = tile.winfo_reqwidth()
            if column and used + tile_width > available:
                row, column, used = row + 1, 0, 0
            layout.append((row, column))
            used += tile_width + self.TILE_GAP
            column += 1
        if self._layouts.get(tray) == layout:
            return
        self._layouts[tray] = layout
        for tile, (row, column) in zip(tiles, layout):
            tile.grid_configure(row=row, column=column, pady=(0 if row == 0 else 14, 0))

    def _canvas_update(self, event: tk.Event[tk.Canvas] | None = None):
        if event is not None:
            # the campaign cards span the whole width, but never get narrower than they
            # can be laid out in: below that, they scroll left and right
            self._canvas.itemconfigure(
                self._main_window, width=max(event.width, self._min_width)
            )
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
        campaign_frame = ttk.Frame(self._main_frame, style="Panel.TFrame", padding=(16, 14))
        campaign_frame.grid(column=0, row=len(self._campaigns), sticky="nsew", pady=(0, 10))
        campaign_frame.rowconfigure(4, weight=1)
        campaign_frame.columnconfigure(1, weight=1)
        campaign_frame.columnconfigure(3, weight=10000)
        # Name
        ttk.Label(
            campaign_frame,
            text=f"{campaign.game.name}: {campaign.name}",
            takefocus=False,
            style="PanelSection.TLabel",
        ).grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 8))
        # Status
        status_text, status_style = self.get_status(campaign)
        status_label = ttk.Label(
            campaign_frame, text=status_text, takefocus=False, style=status_style
        )
        status_label.grid(column=1, row=1, sticky="w", padx=12)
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
            style="Panel.TLabel",
        ).grid(column=1, row=2, sticky="w", padx=12)
        # Linking status
        if (
            not campaign.eligible
            and campaign.active
            and campaign.game.name in self._settings.priority
        ):
            self._manager.alerts.show(
                "twitch_link",
                _("gui", "alerts", "twitch_link").format(game=campaign.game.name),
                action=_("gui", "alerts", "connect"),
                command=partial(webopen, campaign.link_url),
                platform="twitch",
            )
        if campaign.eligible:
            ttk.Label(
                campaign_frame,
                text=plain(_("gui", "inventory", "status", "linked")),
                takefocus=False,
                style="PanelOk.TLabel",
            ).grid(column=1, row=3, sticky="w", padx=12)
        else:
            LinkLabel(
                campaign_frame,
                link=campaign.link_url,
                text=plain(_("gui", "inventory", "status", "not_linked")),
                image=self._manager.icons.get("link", "danger"),
                compound="right",
                takefocus=False,
                padding=0,
                style="PanelDangerLink.TLabel",
            ).grid(column=1, row=3, sticky="w", padx=12)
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
            style="PanelMuted.TLabel",
        ).grid(column=1, row=4, sticky="nw", padx=12, pady=(8, 0))
        # Image
        campaign_image = await self._cache.get(campaign.image_url, size=(108, 144))
        ttk.Label(
            campaign_frame, image=campaign_image, style="Panel.TLabel"
        ).grid(column=0, row=1, rowspan=4, sticky="nw")
        # Drops display
        drops_row = ttk.Frame(campaign_frame, style="Well.TFrame", padding=self.TRAY_PADDING)
        drops_row.grid(column=3, row=0, rowspan=5, sticky="nsew", padx=(14, 0))
        tiles: list[ttk.Frame] = []
        for i, drop in enumerate(campaign.drops):
            drop_frame = ttk.Frame(drops_row, style="Well.TFrame")
            drop_frame.grid(column=i, row=0, padx=(0, self.TILE_GAP), sticky="n")
            tiles.append(drop_frame)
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
        # the drops wrap onto more rows when they don't fit across the card
        self._tiles[drops_row] = tiles
        drops_row.bind("<Configure>", lambda e, tray=drops_row: self._flow(tray, e.width))
        # the narrowest the cards can get: the campaign's info and its widest drop
        drops_row.update_idletasks()
        widest = max((tile.winfo_reqwidth() for tile in tiles), default=0)
        info = campaign_frame.winfo_reqwidth() - drops_row.winfo_reqwidth()
        self._card_sizes[drops_row] = (info, widest + 2 * self.TRAY_PADDING[0])
        self._place_tray(drops_row)
        self._update_min_width()
        if self._is_shown():
            self._update_visibility(campaign)
            self._canvas_update()
        self._manager.check_suggestions()

    def clear(self) -> None:
        self._manager.alerts.hide("twitch_link")
        self._manager.check_suggestions()
        self._tiles.clear()
        self._layouts.clear()
        self._card_sizes.clear()
        self._min_width = 0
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
            progress_text = plain(_("gui", "inventory", "status", "claimed"))
        elif drop.can_claim:
            progress_style = "WellLoot.TLabel"
            progress_text = plain(_("gui", "inventory", "status", "ready_to_claim"))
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


def settings_column(master: ttk.Widget, *, title: str, plate: str) -> ttk.Frame:
    """
    One column of the settings page, headed by its plate, like a side of the scorebug.
    Returns the column's body.
    """
    column = ttk.Frame(master, style="Panel.TFrame")
    column.columnconfigure(0, weight=1)
    column.rowconfigure(1, weight=1)
    ttk.Label(column, text=title.upper(), style=f"{plate}.Plate.TLabel").grid(
        column=0, row=0, sticky="ew"
    )
    body = ttk.Frame(column, style="Panel.TFrame", padding=(18, 16, 18, 18))
    body.grid(column=0, row=1, sticky="nsew")
    body.columnconfigure(0, weight=1)
    column.body = body  # type: ignore[attr-defined]
    return column


def follow_width(label: ttk.Label, container: ttk.Widget, *, margin: int = 0) -> None:
    """
    Wrap the label's text at its container's width, instead of a fixed width.
    """
    def wrap(event: tk.Event[ttk.Widget]) -> None:
        wrap_to(label, event.width - margin - WRAP_SLACK)

    container.bind("<Configure>", wrap, add="+")


def set_filters_compact(
    show: ttk.Label, checks: list[ttk.Checkbutton], compact: bool
) -> None:
    """
    In a narrow window, the campaign filters drop their "Show:" label and sit closer.
    """
    if compact:
        show.grid_remove()
    else:
        show.grid()
    for check in checks:
        check.grid_configure(padx=(0, 8 if compact else 18))


def field_label(master: ttk.Widget, text: str, row: int, *, top: int = 14) -> None:
    ttk.Label(master, text=plain(text), style="FieldLabel.TLabel").grid(
        column=0, row=row, columnspan=2, sticky="w", pady=(top, 4)
    )


def list_editor(
    manager: GUIManager,
    master: ttk.Widget,
    *,
    title: str,
    placeholder: str,
    values: abc.Iterable[str],
    on_add: abc.Callable[[], Any],
    on_delete: abc.Callable[[], Any],
    moves: list[tuple[str, abc.Callable[[], Any]]] | None = None,
    height: int = 6,
) -> tuple[ttk.Frame, PlaceholderCombobox, PaddedListbox]:
    """
    A game list (priority or exclude): an input with an add button, the list,
    and a column of icon buttons to reorder and remove the selected entry.
    """
    icons = manager.icons
    frame = ttk.Frame(master, style="Panel.TFrame")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(2, weight=1)
    ttk.Label(frame, text=plain(title), style="FieldLabel.TLabel").grid(
        column=0, row=0, columnspan=2, sticky="w", pady=(0, 4)
    )
    entry = PlaceholderCombobox(frame, placeholder=placeholder, width=12)
    entry.grid(column=0, row=1, sticky="ew")
    entry.bind("<Return>", lambda event: on_add())
    ttk.Button(
        frame, image=icons.get("plus"), command=on_add, style="Icon.TButton"
    ).grid(column=1, row=1, sticky="nsew", padx=(6, 0))
    listbox = PaddedListbox(
        frame,
        height=height,
        padding=(8, 4),
        activestyle="none",
        selectmode="single",
        highlightthickness=0,
        exportselection=False,
    )
    listbox.grid(column=0, row=2, sticky="nsew", pady=(6, 0))
    listbox.insert("end", *values)
    manager._listboxes.append(listbox)
    tools = ttk.Frame(frame, style="Panel.TFrame")
    tools.grid(column=1, row=2, sticky="n", padx=(6, 0), pady=(6, 0))
    for i, (icon, command) in enumerate([*(moves or []), ("close", on_delete)]):
        ttk.Button(
            tools, image=icons.get(icon), command=command, style="Icon.TButton"
        ).grid(column=0, row=i, pady=(0, 4))
    return frame, entry, listbox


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

    def __init__(self, manager: GUIManager, app: ttk.Widget, twitch: ttk.Widget):
        """
        app: the body of the App settings column, twitch: of the Twitch one.
        """
        self._manager = manager
        self._settings: Settings = manager._twitch.settings
        priority_mode = self._settings.priority_mode
        if priority_mode not in self.PRIORITY_MODES:
            priority_mode = PriorityMode.PRIORITY_ONLY
            self._settings.priority_mode = priority_mode
        master = app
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

        # App column: the whole app
        irow = 0
        field_label(app, _("gui", "settings", "language"), irow, top=0)
        SelectCombobox(
            app,
            width=16,
            values=list(_.languages),
            textvariable=self._vars["language"],
            command=lambda e: setattr(self._settings, "language", self._vars["language"].get()),
        ).grid(column=0, row=(irow := irow + 1), sticky="ew")
        checks = ttk.Frame(app, style="Panel.TFrame")
        checks.grid(column=0, row=(irow := irow + 1), sticky="ew", pady=(14, 0))
        crow = 0
        ttk.Checkbutton(
            checks,
            text=plain(_("gui", "settings", "general", "dark_mode")),
            variable=self._vars["dark_mode"],
            command=self.update_dark_mode,
            style="Panel.TCheckbutton",
        ).grid(column=0, row=crow, sticky="w", pady=3)
        ttk.Checkbutton(
            checks,
            text=plain(_("gui", "settings", "general", "autostart")),
            variable=self._vars["autostart"],
            command=self.update_autostart,
            style="Panel.TCheckbutton",
        ).grid(column=0, row=(crow := crow + 1), sticky="w", pady=3)
        self._vars["autostart"].set(self._query_autostart())
        if sys.platform != "darwin":
            ttk.Checkbutton(
                checks,
                text=plain(_("gui", "settings", "general", "tray")),
                variable=self._vars["tray"],
                command=self.update_autostart,
                style="Panel.TCheckbutton",
            ).grid(column=0, row=(crow := crow + 1), sticky="w", pady=3)
            ttk.Checkbutton(
                checks,
                text=plain(_("gui", "settings", "general", "tray_notifications")),
                variable=self._vars["tray_notifications"],
                command=lambda: setattr(
                    self._settings,
                    "tray_notifications",
                    bool(self._vars["tray_notifications"].get()),
                ),
                style="Panel.TCheckbutton",
            ).grid(column=0, row=(crow := crow + 1), sticky="w", pady=3)
        self._vars_cross = IntVar(master, int(self._settings.cross_priority))

        def toggle_cross() -> None:
            self._settings.cross_priority = bool(self._vars_cross.get())
            manager.check_suggestions()

        ttk.Checkbutton(
            checks,
            text=plain(_("gui", "settings", "general", "cross_priority")),
            variable=self._vars_cross,
            command=toggle_cross,
            style="Wrap.Panel.TCheckbutton",
        ).grid(column=0, row=(crow := crow + 1), sticky="w", pady=3)
        field_label(app, _("gui", "settings", "general", "priority_mode"), (irow := irow + 1))
        SelectCombobox(
            app,
            width=16,
            command=self.priority_mode,
            textvariable=self._vars["priority_mode"],
            values=list(self.PRIORITY_MODES.values()),
        ).grid(column=0, row=(irow := irow + 1), sticky="ew")
        field_label(app, _("gui", "settings", "general", "proxy"), (irow := irow + 1))
        self._proxy = PlaceholderEntry(
            app,
            width=18,
            validate="focusout",
            prefill="http://",
            textvariable=self._vars["proxy"],
            placeholder="http://username:password@address:port",
        )
        self._proxy.config(validatecommand=partial(proxy_validate, self._proxy, self._settings))
        self._proxy.grid(column=0, row=(irow := irow + 1), sticky="ew")
        # Advanced
        ttk.Frame(app, style="Rule.TFrame", height=1).grid(
            column=0, row=(irow := irow + 1), sticky="ew", pady=(18, 14)
        )
        ttk.Label(
            app, text=_("gui", "settings", "advanced", "name"), style="PanelSection.TLabel"
        ).grid(column=0, row=(irow := irow + 1), sticky="w")
        warning = (
            f"{plain(_('gui', 'settings', 'advanced', 'warning'))} "
            + _("gui", "settings", "advanced", "warning_text").replace('\n', ' ')
        )
        warning_label = ttk.Label(
            app,
            text=warning,
            image=manager.icons.get("alert", "muted"),  # type: ignore[arg-type]
            compound="left",
            style="PanelWarn.TLabel",
            wraplength=270,
            justify="left",
        )
        warning_label.grid(column=0, row=(irow := irow + 1), sticky="w", pady=(4, 8))
        follow_width(warning_label, app, margin=60)

        for name in ("enable_badges_emotes", "available_drops_check"):
            ttk.Checkbutton(
                app,
                text=plain(_("gui", "settings", "advanced", name)),
                variable=self._vars[name],  # type: ignore[literal-required]
                command=partial(self._toggle_advanced, name),
                style="Wrap.Panel.TCheckbutton",
            ).grid(column=0, row=(irow := irow + 1), sticky="w", pady=3)

        # Twitch column: mining on or off, the game lists and the reload
        ttk.Checkbutton(
            twitch,
            text=plain(_("gui", "settings", "general", "twitch_enabled")),
            variable=self._vars["twitch_enabled"],
            command=self.update_twitch_enabled,
            style="Strong.Panel.TCheckbutton",
        ).grid(column=0, row=0, sticky="w")
        priority, self._priority_entry, self._priority_list = list_editor(
            manager,
            twitch,
            title=_("gui", "settings", "priority"),
            placeholder=_("gui", "settings", "game_name"),
            values=self._settings.priority,
            on_add=self.priority_add,
            on_delete=self.priority_delete,
            moves=[
                ("top", partial(self.priority_move, MAX_INT)),
                ("up", partial(self.priority_move, 1)),
                ("down", partial(self.priority_move, -1)),
                ("bottom", partial(self.priority_move, -MAX_INT)),
            ],
            height=6,
        )
        priority.grid(column=0, row=1, sticky="nsew", pady=(16, 0))
        twitch.rowconfigure(1, weight=1)
        exclude, self._exclude_entry, self._exclude_list = list_editor(
            manager,
            twitch,
            title=_("gui", "settings", "exclude"),
            placeholder=_("gui", "settings", "game_name"),
            values=sorted(self._settings.exclude),
            on_add=self.exclude_add,
            on_delete=self.exclude_delete,
            height=4,
        )
        exclude.grid(column=0, row=2, sticky="nsew", pady=(16, 0))

    def _toggle_advanced(self, name: str) -> None:
        setattr(self._settings, name, bool(self._vars[name].get()))  # type: ignore[literal-required]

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

    @rechecks_suggestions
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

    @rechecks_suggestions
    def priority_delete(self) -> None:
        idx: int | None = self._priority_idx()
        if idx is None:
            return
        self._priority_list.delete(idx)
        del self._settings.priority[idx]
        self._settings.alter()
        self.update_priority_choices()

    @rechecks_suggestions
    def add_priority_games(self, names: list[str]) -> None:
        """
        Add the games to the end of the Twitch priority list, then reload the Twitch inventory.
        """
        for name in names:
            if name not in self._settings.priority:
                self._settings.priority.append(name)
                self._priority_list.insert("end", name)
        self._settings.alter()
        self.update_priority_choices()
        self._manager._twitch.change_state(State.INVENTORY_FETCH)
        self._manager.check_suggestions()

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

    @rechecks_suggestions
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

    @rechecks_suggestions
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


class ScrollFrame:
    """
    A vertically scrolling area: put the content in .inner.
    """
    def __init__(self, master: ttk.Widget):
        self.frame = frame = ttk.Frame(master)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.canvas = canvas = tk.Canvas(frame, highlightthickness=0, borderwidth=0)
        canvas.grid(column=0, row=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        scroll.grid(column=1, row=0, sticky="ns")
        canvas.configure(yscrollcommand=scroll.set)
        self.inner = inner = ttk.Frame(canvas)
        inner.columnconfigure(0, weight=1)
        self._window = canvas.create_window(0, 0, anchor="nw", window=inner)
        inner.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(self._window, width=e.width))
        canvas.bind("<Enter>", self._bind_wheel)
        canvas.bind("<Leave>", self._unbind_wheel)

    def _bind_wheel(self, event: tk.Event[tk.Canvas]) -> None:
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)
        self.canvas.bind_all("<Button-4>", self._on_wheel)
        self.canvas.bind_all("<Button-5>", self._on_wheel)

    def _unbind_wheel(self, event: tk.Event[tk.Canvas]) -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.canvas.unbind_all(sequence)

    def _on_wheel(self, event: tk.Event[tk.Misc]) -> None:
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            self.canvas.yview_scroll(-1, "units")
        else:
            self.canvas.yview_scroll(1, "units")

    def configure_theme(self, palette: Palette) -> None:
        self.canvas.configure(background=palette.ground)


class _KickVars(TypedDict):
    enabled: IntVar
    login: StringVar
    token: StringVar


class KickTab:
    """
    Everything Kick, spread over the window:
    • Overview: the Kick team panel and the Kick side of the scorebug
    • Campaigns: the Kick drop campaigns
    • Settings: the Kick column, with the account and the Kick priority/exclude lists
    """
    def __init__(
        self,
        manager: GUIManager,
        card: PlatformCard,
        campaigns: ttk.Widget,
        settings: ttk.Widget,
    ):
        self._manager = manager
        self._settings: Settings = manager._twitch.settings
        self.card = self._card = card
        master = settings
        self._game_names: set[str] = set()
        self._campaign: KickCampaign | None = None
        self._logged_in: bool = False
        # set when the last Kick error came from Cloudflare blocking the miner
        self.blocked: bool = False
        # Kick's campaign and reward images
        self._failed_images: dict[str, datetime] = {}
        self._photos: dict[tuple[str, tuple[int, int]], PhotoImage] = {}
        self._shown: tuple[Any, ...] | None = None
        self._image_tasks: set[asyncio.Task[None]] = set()
        self._vars: _KickVars = {
            "enabled": IntVar(master, int(self._settings.kick_enabled)),
            "login": StringVar(master, _("gui", "kick", "logged_out")),
            "token": StringVar(master),
        }
        card.set_chip_map({
            _("gui", "kick", "disabled"): "off",
            _("gui", "kick", "idle"): "idle",
            _("gui", "kick", "login_required"): "login",
            _("gui", "kick", "error"): "error",
            _("gui", "kick", "fetching"): "busy",
            _("gui", "kick", "gathering"): "busy",
        })

        # Settings column: on/off, account, the game lists
        ttk.Checkbutton(
            settings,
            text=_("gui", "kick", "enable"),
            variable=self._vars["enabled"],
            command=self._toggle_enabled,
            style="Strong.Panel.TCheckbutton",
        ).grid(column=0, row=0, sticky="w")
        account = ttk.Frame(settings, style="Panel.TFrame")
        account.grid(column=0, row=1, sticky="ew", pady=(16, 0))
        account.columnconfigure(0, weight=1)
        ttk.Label(
            account, text=unprefixed(_("gui", "kick", "account")), style="FieldLabel.TLabel"
        ).grid(column=0, row=0, columnspan=2, sticky="w", pady=(0, 4))
        ttk.Label(
            account, textvariable=self._vars["login"], style="Panel.TLabel"
        ).grid(column=0, row=1, columnspan=2, sticky="w")
        buttons = ttk.Frame(account, style="Panel.TFrame")
        buttons.grid(column=0, row=2, columnspan=2, sticky="w", pady=(8, 0))
        self._login_button = ttk.Button(
            buttons, text=_("gui", "kick", "login_browser"), command=self._browser_login
        )
        self._login_button.grid(column=0, row=0, padx=(0, 6))
        self._logout_button = ttk.Button(
            buttons, text=_("gui", "kick", "logout"), command=self._logout, state="disabled"
        )
        self._logout_button.grid(column=1, row=0)
        token_label = ttk.Label(
            account,
            text=_("gui", "kick", "token_label"),
            style="PanelMuted.TLabel",
            wraplength=270,
            justify="left",
        )
        token_label.grid(column=0, row=3, columnspan=2, sticky="w", pady=(12, 4))
        follow_width(token_label, account)
        self._token_entry = ttk.Entry(
            account, textvariable=self._vars["token"], show="•", width=10
        )
        self._token_entry.grid(column=0, row=4, sticky="ew")
        self._token_entry.bind("<Return>", lambda e: self._use_token())
        ttk.Button(
            account, text=_("gui", "kick", "token_use"), command=self._use_token
        ).grid(column=1, row=4, sticky="ew", padx=(6, 0))
        drops_link = LinkLabel(
            account,
            link="https://kick.com/drops",
            text=_("gui", "kick", "drops_link"),
            image=manager.icons.get("link", "link"),
            compound="right",
            style="PanelLink.TLabel",
            wraplength=250,
            justify="left",
        )
        drops_link.grid(column=0, row=5, columnspan=2, sticky="w", pady=(10, 0))
        follow_width(drops_link, account, margin=24)
        priority, self._priority_entry, self._priority_list = list_editor(
            manager,
            settings,
            title=unprefixed(_("gui", "kick", "priority")),
            placeholder=_("gui", "kick", "game_name"),
            values=self._settings.kick_priority,
            on_add=self.priority_add,
            on_delete=self.priority_delete,
            moves=[
                ("up", partial(self.priority_move, 1)),
                ("down", partial(self.priority_move, -1)),
            ],
            height=5,
        )
        priority.grid(column=0, row=2, sticky="nsew", pady=(16, 0))
        settings.rowconfigure(2, weight=1)
        exclude, self._exclude_entry, self._exclude_list = list_editor(
            manager,
            settings,
            title=unprefixed(_("gui", "kick", "exclude")),
            placeholder=_("gui", "kick", "game_name"),
            values=sorted(self._settings.kick_exclude),
            on_add=self.exclude_add,
            on_delete=self.exclude_delete,
            height=3,
        )
        exclude.grid(column=0, row=3, sticky="nsew", pady=(16, 0))

        # Campaigns: the Kick campaigns as cards, with the same filters as the Twitch ones
        campaigns.columnconfigure(0, weight=1)
        campaigns.rowconfigure(1, weight=1)
        self._filters = {
            "not_linked": IntVar(
                master, self._settings.priority_mode is PriorityMode.PRIORITY_ONLY
            ),
            "upcoming": IntVar(master, 1),
            "expired": IntVar(master, 0),
            "excluded": IntVar(master, 0),
            "finished": IntVar(master, 0),
        }
        filter_frame = ttk.Frame(campaigns)
        filter_frame.grid(column=0, row=0, sticky="ew", pady=(0, 12))
        self._filter_show = ttk.Label(
            filter_frame, text=plain(_("gui", "inventory", "filter", "show")), style="Muted.TLabel"
        )
        self._filter_show.grid(column=0, row=0, padx=(0, 14))
        self._filter_checks: list[ttk.Checkbutton] = []
        for icolumn, name in enumerate(self._filters, start=1):
            check = ttk.Checkbutton(
                filter_frame,
                text=plain(_("gui", "inventory", "filter", name)),
                variable=self._filters[name],
                command=self.refilter,
            )
            check.grid(column=icolumn, row=0, padx=(0, 18))
            self._filter_checks.append(check)
        self._all_campaigns: list[KickCampaign] = []
        self._scroll = ScrollFrame(campaigns)
        self._scroll.frame.grid(column=0, row=1, sticky="nsew")
        self._empty = ttk.Label(
            campaigns,
            text=_("gui", "kick", "empty"),
            style="Muted.TLabel",
            justify="center",
            wraplength=420,
        )
        self._empty.place(in_=self._scroll.canvas, relx=0.5, rely=0.4, anchor="center")

        # Kick team panel footer: the account line, and the one action that's needed, if any
        self._card_account = StringVar(card.frame)
        ttk.Label(
            card.footer, textvariable=self._card_account, style="PanelMuted.TLabel"
        ).grid(column=0, row=0, sticky="w")
        self._card_action = ttk.Button(card.footer, style="Accent.TButton")
        self._card_action.grid(column=1, row=0, sticky="e", padx=(12, 0))
        self._card_action.grid_remove()
        self._watching: KickChannel | None = None
        self._choices: list[KickChannel] = []
        # the Kick clock's countdown between Kick's progress reports
        self._reported: tuple[str, int, int] | None = None
        self._reported_at: float = 0.0
        self._tick_id: str | None = None
        self.set_status(_("gui", "kick", "disabled"))
        self.set_login(None)

    # GUI callbacks
    @rechecks_suggestions
    def _toggle_enabled(self) -> None:
        self._manager._twitch.kick.set_enabled(bool(self._vars["enabled"].get()))
        self._update_card_action()

    def _turn_on(self) -> None:
        self._vars["enabled"].set(1)
        self._toggle_enabled()

    def _browser_login(self) -> None:
        self._manager._twitch.kick.request_browser_login()

    def _use_token(self) -> None:
        token = self._vars["token"].get()
        self._vars["token"].set('')
        if token.strip():
            self._manager._twitch.kick.submit_token(token)

    def _logout(self) -> None:
        self._manager._twitch.kick.logout()

    def _update_card_action(self) -> None:
        button = self._card_action
        if not self._vars["enabled"].get():
            button.configure(text=_("gui", "card", "turn_on"), command=self._turn_on)
            button.grid()
        elif not self._logged_in:
            button.configure(text=_("gui", "kick", "login_browser"), command=self._browser_login)
            button.grid()
        else:
            button.grid_remove()

    # Display methods, called by the Kick miner
    def set_login(self, username: str | None, status: str | None = None) -> None:
        self._logged_in = username is not None
        if username is not None:
            text = _("gui", "kick", "logged_in").format(user=username)
            self._logout_button.config(state="normal")
            self._manager.alerts.hide("kick_login")
        else:
            text = status or _("gui", "kick", "logged_out")
            self._logout_button.config(state="disabled")
        self._vars["login"].set(text)
        self._card_account.set(_("gui", "card", "account").format(status=text))
        self._manager.scorebug.update("kick", sub=username or '')
        self._update_card_action()

    def set_status(self, text: str) -> None:
        alerts = self._manager.alerts
        self._card.set_enabled(text != _("gui", "kick", "disabled"))
        self._card.set_status(text)
        if text == _("gui", "kick", "login_required"):
            alerts.show(
                "kick_login",
                _("gui", "alerts", "kick_login"),
                action=_("gui", "kick", "login_browser"),
                command=self._browser_login,
                platform="kick",
            )
        else:
            alerts.hide("kick_login")
        if text == _("gui", "kick", "error"):
            alerts.show(
                "kick_error",
                _("gui", "alerts", "kick_cloudflare" if self.blocked else "kick_error"),
                action=_("gui", "alerts", "show_activity"),
                command=self._manager.show_activity,
                platform="kick",
            )
        else:
            self.blocked = False
            alerts.hide("kick_error")
        if text == _("gui", "kick", "idle"):
            alerts.show(
                "kick_idle",
                _("gui", "alerts", "kick_idle"),
                action=_("gui", "alerts", "open_settings"),
                command=self._manager.show_app_settings,
                platform="kick",
                note=True,
            )
        else:
            alerts.hide("kick_idle")
        self._update_card_action()

    def set_watching(self, channel: KickChannel | None, campaign: KickCampaign | None) -> None:
        self._campaign = campaign
        self._watching = channel
        if campaign is None:
            self._stop_ticking()
            self._card.clear()
        self._update_picker()

    def set_channel_choices(self, channels: list[KickChannel]) -> None:
        """
        The live channels the Kick miner found for the campaign it's mining.
        """
        self._choices = list(channels)
        self._update_picker()

    def _update_picker(self) -> None:
        watching = self._watching
        if watching is None:
            # nothing being mined: nothing to switch away from
            self._card.set_channels([], None, lambda index: None)
            return
        channels = [ch for ch in self._choices if ch.slug != watching.slug]
        channels.sort(key=lambda ch: -(ch.viewers or 0))
        channels.insert(0, watching)
        labels = [
            channel_label(
                channel.name,
                channel.category.name if channel.category is not None else None,
                channel.viewers,
            )
            for channel in channels
        ]
        slugs = [channel.slug for channel in channels]
        self._card.set_channels(
            labels,
            0,
            lambda index: self._manager._twitch.kick.switch_channel(slugs[index]),
        )

    def _progress_text(self, reward: KickReward) -> str:
        return _("gui", "kick", "minutes_progress").format(
            current=reward.current_minutes,
            required=reward.required_minutes,
            percent=f"{reward.progress:.0%}",
        )

    @staticmethod
    def reward_rows(
        campaign: KickCampaign, current: KickReward | None
    ) -> list[tuple[str, str, str]]:
        rows: list[tuple[str, str, str]] = []
        for reward in sorted(campaign.rewards, key=lambda r: r.required_minutes):
            if reward.claimed:
                rows.append((reward.name, "claimed", _("gui", "card", "claimed")))
            elif current is not None and reward is current:
                rows.append((
                    reward.name,
                    "current",
                    _("gui", "card", "minutes_of").format(
                        current=reward.current_minutes, required=reward.required_minutes
                    ),
                ))
            elif reward.required_minutes > 0:
                rows.append((
                    reward.name,
                    "next",
                    _("gui", "card", "minutes_of").format(
                        current=reward.current_minutes, required=reward.required_minutes
                    ),
                ))
        return rows

    def display_reward(self, reward: KickReward | None) -> None:
        campaign = self._campaign
        if reward is None or campaign is None:
            self._stop_ticking()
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
        self._card.set_drops(self.reward_rows(campaign, reward))
        reported = (reward.id, reward.remaining_minutes, campaign.remaining_minutes)
        if reported != self._reported:
            # Kick reported new progress: count down from here
            self._reported = reported
            self._reported_at = monotonic()
        self._tick()

    # Kick reports watch time in whole minutes, every couple of minutes. Between reports,
    # the clock counts down by itself, like the Twitch one - an approximation, resynced
    # whenever Kick reports again. It holds after this long without a new report,
    # so a stalled stream doesn't count all the way down.
    MAX_AHEAD = 150

    def _tick(self) -> None:
        if self._tick_id is not None:
            self._card.frame.after_cancel(self._tick_id)
            self._tick_id = None
        if self._reported is None:
            return
        _, drop_minutes, campaign_minutes = self._reported
        elapsed = min(int(monotonic() - self._reported_at), self.MAX_AHEAD)

        def left(minutes: int) -> str:
            seconds = max(minutes * 60 - elapsed, 0)
            return format_duration(seconds // 60, seconds % 60)

        self._card.set_times(left(drop_minutes), left(campaign_minutes))
        if drop_minutes > 0 and elapsed < self.MAX_AHEAD:
            self._tick_id = self._card.frame.after(1000, self._tick)

    def _stop_ticking(self) -> None:
        self._reported = None
        if self._tick_id is not None:
            self._card.frame.after_cancel(self._tick_id)
            self._tick_id = None

    ART_SIZE = (108, 144)
    THUMB_SIZE = (40, 40)
    RETRY_IMAGES = timedelta(minutes=10)

    def _load_image(
        self, label: ttk.Label, url: str, size: tuple[int, int], *, hide: bool
    ) -> None:
        """
        Show Kick's image for url on the label, once it's downloaded. Kick's CDN needs the
        Kick session to get past Cloudflare; if the image can't be had, the label is hidden
        and the image isn't asked for again for a while.
        """
        photo = self._photos.get((url, size))
        if photo is not None:
            # already downloaded: show it right away, the cards are rebuilt often
            label.configure(image=photo)  # type: ignore[arg-type]
            return
        failed = self._failed_images.get(url)
        if failed is not None and datetime.now(timezone.utc) - failed < self.RETRY_IMAGES:
            if hide:
                label.grid_remove()
            return
        if hide:
            # keep the space empty until the image arrives, so nothing jumps around
            label.grid_remove()

        async def load() -> None:
            manager = self._manager
            try:
                photo = await manager._cache.get_with(
                    url, manager._twitch.kick.fetch_image, size
                )
            except Exception:
                logger.debug(f"Unable to load the Kick image: {url}", exc_info=True)
                photo = None
            if photo is None:
                self._failed_images[url] = datetime.now(timezone.utc)
                return
            self._photos[(url, size)] = photo
            with suppress(tk.TclError):
                if label.winfo_exists():
                    label.configure(image=photo)  # type: ignore[arg-type]
                    label.grid()

        task = asyncio.create_task(load())
        self._image_tasks.add(task)
        task.add_done_callback(self._image_tasks.discard)

    def _campaign_status(self, campaign: KickCampaign) -> tuple[str, str]:
        if campaign.needs_link:
            return (_("gui", "kick", "campaign_status", "needs_link"), "PanelDanger.TLabel")
        elif campaign.finished:
            return (_("gui", "kick", "campaign_status", "finished"), "PanelMuted.TLabel")
        elif campaign.upcoming:
            return (_("gui", "kick", "campaign_status", "upcoming"), "PanelMuted.TLabel")
        return (_("gui", "kick", "campaign_status", "active"), "PanelOk.TLabel")

    def _visible(self, campaign: KickCampaign) -> bool:
        """
        Whether the campaign passes the filters - the same rules as the Twitch campaigns.
        """
        filters = {name: bool(var.get()) for name, var in self._filters.items()}
        settings = self._settings
        priority_only = settings.priority_mode is PriorityMode.PRIORITY_ONLY
        name = campaign.game.name.casefold()
        priority = {game.casefold() for game in settings.kick_priority}
        exclude = {game.casefold() for game in settings.kick_exclude}
        return (
            (filters["not_linked"] or not campaign.needs_link)
            and (
                campaign.active
                or filters["upcoming"] and campaign.upcoming
                or filters["expired"] and campaign.expired
            )
            and (
                filters["excluded"]
                or (name not in exclude and not priority_only)
                or name in priority
            )
            and (filters["finished"] or not campaign.finished)
        )

    def _filter_state(self) -> tuple[Any, ...]:
        settings = self._settings
        return (
            tuple(var.get() for var in self._filters.values()),
            settings.priority_mode,
            tuple(settings.kick_priority),
            tuple(sorted(settings.kick_exclude)),
        )

    def refilter(self) -> None:
        """
        Show the campaigns again with the current filters, priority and exclude lists.
        """
        self.set_campaigns(self._all_campaigns)

    @staticmethod
    def _campaigns_shown(campaigns: list[KickCampaign]) -> tuple[Any, ...]:
        # everything the campaign cards show, to tell whether they need rebuilding
        return tuple(
            (
                campaign.id, campaign.name, campaign.game.name, campaign.game.image_url,
                campaign.needs_link, campaign.finished, campaign.upcoming,
                campaign.connect_url, campaign.ends_at, campaign.claimed_rewards,
                tuple(
                    (r.name, r.image_url, r.claimed, r.current_minutes, r.required_minutes)
                    for r in campaign.rewards
                ),
            )
            for campaign in campaigns
        )

    def set_compact(self, compact: bool) -> None:
        set_filters_compact(self._filter_show, self._filter_checks, compact)

    def current_games(self) -> list[str]:
        """
        The games of the Kick campaigns running now that still have drops to earn.
        """
        return [
            campaign.game.name for campaign in self._all_campaigns
            if campaign.active and not campaign.finished
        ]

    def add_priority_games(self, names: list[str]) -> None:
        """
        Add the games to the end of the Kick priority list, then reload the Kick campaigns.
        """
        priority: list[str] = self._settings.kick_priority
        for name in names:
            if name not in priority:
                priority.append(name)
                self._priority_list.insert("end", name)
        self._settings.alter()
        self.update_choices()
        self._manager._twitch.kick.reload()
        self._manager.check_suggestions()

    def set_campaigns(self, campaigns: abc.Iterable[KickCampaign]) -> None:
        campaigns = self._all_campaigns = list(campaigns)
        self._manager.check_suggestions()
        # problems are about every campaign, not just the ones the filters show
        needs_link = next((campaign for campaign in campaigns if campaign.needs_link), None)
        self._update_link_alert(needs_link)
        self._game_names.update(campaign.game.name for campaign in campaigns)
        self.update_choices()
        visible = [campaign for campaign in campaigns if self._visible(campaign)]
        shown = (self._filter_state(), self._campaigns_shown(visible))
        if shown == self._shown:
            # nothing on the cards changed: leave them be, so nothing flickers
            return
        self._shown = shown
        inner = self._scroll.inner
        for child in inner.winfo_children():
            child.destroy()
        icons = self._manager.icons
        for row, campaign in enumerate(visible):
            card = ttk.Frame(inner, style="Panel.TFrame", padding=(16, 14))
            card.grid(column=0, row=row, sticky="ew", pady=(0, 10))
            card.columnconfigure(1, weight=1)
            # the game's art, like the Twitch box art, loaded in the background
            if campaign.game.image_url:
                art = ttk.Label(card, style="Well.TLabel")
                art.grid(column=0, row=0, rowspan=3, sticky="nw", padx=(0, 16))
                self._load_image(art, campaign.game.image_url, self.ART_SIZE, hide=True)
            ttk.Label(
                card,
                text=f"{campaign.game.name}: {campaign.name}",
                style="PanelSection.TLabel",
            ).grid(column=1, row=0, sticky="w")
            status_text, status_style = self._campaign_status(campaign)
            ttk.Label(card, text=plain(status_text), style=status_style).grid(
                column=2, row=0, sticky="e", padx=(12, 0)
            )
            meta = ttk.Frame(card, style="Panel.TFrame")
            meta.grid(column=1, row=1, columnspan=2, sticky="ew", pady=(4, 10))
            meta.columnconfigure(2, weight=1)
            ttk.Label(
                meta,
                text=_("gui", "inventory", "ends").format(
                    time=campaign.ends_at.astimezone().strftime("%Y-%m-%d %H:%M")
                ),
                style="PanelMuted.TLabel",
            ).grid(column=0, row=0, sticky="w")
            ttk.Label(
                meta,
                text=(
                    f"{plain(_('gui', 'kick', 'headings', 'rewards'))} "
                    f"{campaign.claimed_rewards}/{campaign.total_rewards}"
                ),
                style="PanelLoot.TLabel",
            ).grid(column=1, row=0, sticky="w", padx=(16, 0))
            if campaign.needs_link:
                LinkLabel(
                    meta,
                    link=campaign.connect_url or "https://kick.com/drops",
                    text=_("gui", "alerts", "connect"),
                    image=icons.get("link", "danger"),
                    compound="right",
                    style="PanelDangerLink.TLabel",
                ).grid(column=3, row=0, sticky="e")
            rewards = ttk.Frame(card, style="Well.TFrame", padding=(10, 6))
            rewards.grid(column=1, row=2, columnspan=2, sticky="new")
            rewards.columnconfigure(2, weight=1)
            for rrow, reward in enumerate(
                sorted(campaign.rewards, key=lambda r: r.required_minutes)
            ):
                if reward.claimed:
                    icon = icons.get("check", "loot_text")
                    detail, detail_style = _("gui", "card", "claimed"), "WellLoot.TLabel"
                else:
                    icon = icons.get("dot", "kick_text" if reward.progress else "faint")
                    detail, detail_style = self._progress_text(reward), "WellMuted.TLabel"
                ttk.Label(rewards, image=icon, style="Well.TLabel").grid(
                    column=0, row=rrow, sticky="w", padx=(0, 8), pady=4
                )
                # the reward's picture, when Kick has one
                if reward.image_url:
                    thumb = ttk.Label(rewards, style="Well.TLabel")
                    thumb.grid(column=1, row=rrow, sticky="w", padx=(0, 10), pady=4)
                    self._load_image(thumb, reward.image_url, self.THUMB_SIZE, hide=True)
                ttk.Label(rewards, text=reward.name, style="Well.TLabel").grid(
                    column=2, row=rrow, sticky="w", pady=4
                )
                ttk.Progressbar(
                    rewards,
                    mode="determinate",
                    length=120,
                    maximum=1,
                    value=1.0 if reward.claimed else reward.progress,
                    style=(
                        "Loot.Thin.Horizontal.TProgressbar" if reward.claimed
                        else "Kick.Thin.Horizontal.TProgressbar"
                    ),
                ).grid(column=3, row=rrow, sticky="e", padx=(12, 12), pady=4)
                ttk.Label(rewards, text=detail, style=detail_style).grid(
                    column=4, row=rrow, sticky="e", pady=4
                )
        if visible:
            self._empty.place_forget()
        else:
            self._empty.configure(
                text=_("gui", "inventory", "empty", "filtered") if campaigns
                else _("gui", "kick", "empty")
            )
            self._empty.place(in_=self._scroll.canvas, relx=0.5, rely=0.4, anchor="center")

    def _update_link_alert(self, needs_link: KickCampaign | None) -> None:
        alerts = self._manager.alerts
        if needs_link is not None:
            url = needs_link.connect_url or "https://kick.com/drops"
            alerts.show(
                "kick_link",
                _("gui", "alerts", "kick_link").format(game=needs_link.game.name),
                action=_("gui", "alerts", "connect"),
                command=partial(webopen, url),
                platform="kick",
            )
        else:
            alerts.hide("kick_link")

    def configure_theme(self, palette: Palette) -> None:
        self._scroll.configure_theme(palette)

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

    @rechecks_suggestions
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

    @rechecks_suggestions
    def priority_delete(self) -> None:
        selection: tuple[int, ...] = self._priority_list.curselection()
        if not selection:
            return
        idx: int = selection[0]
        self._priority_list.delete(idx)
        del self._settings.kick_priority[idx]
        self._settings.alter()
        self.update_choices()

    @rechecks_suggestions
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

    @rechecks_suggestions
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
    WIDTH = 560

    def __init__(self, manager: GUIManager, master: ttk.Widget):
        self._twitch = manager._twitch
        icons = manager.icons
        master.columnconfigure(0, weight=3)
        master.columnconfigure(1, weight=2)
        master.rowconfigure(0, weight=1)
        self.scroll = ScrollFrame(master)
        self.scroll.frame.grid(column=0, row=0, sticky="nsew", padx=(0, 12))
        self.scroll.canvas.configure(height=420, width=self.WIDTH + 60)
        left = self.scroll.inner
        right = ttk.Frame(master)
        right.grid(column=1, row=0, sticky="nsew")
        right.columnconfigure(0, weight=1)
        self._master = master
        self._right = right

        def panel(parent: ttk.Widget, row: int, title: str) -> ttk.Frame:
            frame = ttk.Frame(parent, style="Panel.TFrame", padding=(18, 14, 18, 16))
            frame.grid(column=0, row=row, sticky="nsew", pady=(0, 12))
            frame.columnconfigure(1, weight=1)
            ttk.Label(frame, text=title, style="PanelSection.TLabel").grid(
                column=0, row=0, columnspan=2, sticky="w", pady=(0, 8)
            )
            return frame

        def link(parent: ttk.Widget, row: int, url: str, text: str, **kwargs: Any) -> LinkLabel:
            label = LinkLabel(
                parent,
                link=url,
                text=text,
                image=icons.get("link", "link"),
                compound="right",
                style="PanelLink.TLabel",
                **kwargs,
            )
            label.grid(column=1, row=row, sticky="w", pady=2)
            return label

        # About
        about = panel(left, 0, "About")
        ttk.Label(about, text="Repository", style="FieldLabel.TLabel").grid(
            column=0, row=1, sticky="w", padx=(0, 14), pady=2
        )
        link(
            about, 1,
            "https://github.com/Ra1dk1ll/VibeDropsMiner",
            "github.com/Ra1dk1ll/VibeDropsMiner",
        )
        ttk.Label(about, text="Based on", style="FieldLabel.TLabel").grid(
            column=0, row=2, sticky="w", padx=(0, 14), pady=2
        )
        link(
            about, 2,
            "https://github.com/DevilXD/TwitchDropsMiner",
            "Twitch Drops Miner by DevilXD",
        )
        ttk.Label(about, text="Donate", style="FieldLabel.TLabel").grid(
            column=0, row=3, sticky="nw", padx=(0, 14), pady=2
        )
        donate = link(
            about, 3,
            "https://www.buymeacoffee.com/DevilXD",
            (
                "If you found this application useful, please consider supporting DevilXD, "
                "the author of the original Twitch Drops Miner. Thank you!"
            ),
            wraplength=self.WIDTH - 140,
            justify="left",
        )
        follow_width(donate, about, margin=170)
        # Useful links
        links = panel(left, 1, _("gui", "help", "links", "name"))
        links.columnconfigure(0, weight=0)
        for row, (url, text) in enumerate((
            ("https://www.twitch.tv/drops/inventory", _("gui", "help", "links", "inventory")),
            ("https://www.twitch.tv/drops/campaigns", _("gui", "help", "links", "campaigns")),
            ("https://kick.com/drops", _("gui", "kick", "drops_link")),
        ), start=1):
            link(links, row, url, text)
        # How it works and getting started
        for row, (title, text) in enumerate((
            (_("gui", "help", "how_it_works"), _("gui", "help", "how_it_works_text")),
            (_("gui", "help", "getting_started"), _("gui", "help", "getting_started_text")),
        ), start=2):
            section = panel(left, row, title)
            body = ttk.Label(
                section, text=text, style="Panel.TLabel", wraplength=self.WIDTH, justify="left"
            )
            body.grid(column=0, row=1, columnspan=2, sticky="w")
            follow_width(body, section, margin=40)
        # Twitch connection details (websockets)
        self.websockets = WebsocketStatus(manager, right)
        self.websockets.frame.grid(column=0, row=0, sticky="nsew", pady=(0, 12))
        # Invalidate the auth token
        invalidate = panel(right, 1, plain(_("gui", "help", "invalidate", "button")))
        invalidate_text = ttk.Label(
            invalidate,
            text=plain(_("gui", "help", "invalidate", "text")),
            style="PanelMuted.TLabel",
            wraplength=300,
            justify="left",
        )
        invalidate_text.grid(column=0, row=1, columnspan=2, sticky="w")
        follow_width(invalidate_text, invalidate, margin=40)
        self._invalidate_button: ttk.Button = ttk.Button(
            invalidate,
            text=_("gui", "help", "invalidate", "button"),
            command=self.invalidate_token,
            state="disabled",
            style="Danger.TButton",
        )
        self._invalidate_button.grid(column=0, row=2, columnspan=2, sticky="w", pady=(10, 0))

    def set_narrow(self, narrow: bool) -> None:
        """
        In a narrow window, the connection details and the token panel go under the rest.
        """
        if narrow:
            self.scroll.frame.grid_configure(columnspan=2, padx=0)
            self._right.grid_configure(column=0, row=1, columnspan=2, pady=(12, 0))
            self._master.rowconfigure(1, weight=0)
        else:
            self.scroll.frame.grid_configure(columnspan=1, padx=(0, 12))
            self._right.grid_configure(column=1, row=0, columnspan=1, pady=0)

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
    # indexes of the pages, and of the platforms on the Campaigns page
    OVERVIEW_TAB = 0
    CAMPAIGNS_TAB = 1
    SETTINGS_TAB = 2
    HELP_TAB = 3
    TWITCH_CAMPAIGNS = 0
    KICK_CAMPAIGNS = 1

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
        # Drawn icons and checkbox indicators, recoloured in place by apply_theme
        self.icons = IconSet(root)
        self.icons.apply(self.palette)
        self._check_images: dict[str, PhotoImage] = {
            "off": PhotoImage(master=root, image=checkbox_image(self.palette, checked=False)),
            "hover": PhotoImage(
                master=root, image=checkbox_image(self.palette, checked=False, hover=True)
            ),
            "on": PhotoImage(master=root, image=checkbox_image(self.palette, checked=True)),
        }
        style.element_create(
            "Vdm.Checkbutton.indicator",
            "image",
            self._check_images["off"],
            ("selected", self._check_images["on"]),
            ("active", "!selected", self._check_images["hover"]),
        )
        # checkbuttons: the drawn indicator, then the label inside a focus ring
        style.layout("TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Vdm.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"}),
                ]}),
            ]}),
        ])
        # radiobuttons used as tabs and segments: no indicator, just the label
        for name in ("Nav.TRadiobutton", "Segment.TRadiobutton"):
            style.layout(name, [
                ("Radiobutton.padding", {"sticky": "nswe", "children": [
                    ("Radiobutton.focus", {"sticky": "nswe", "children": [
                        ("Radiobutton.label", {"sticky": "nswe"}),
                    ]}),
                ]}),
            ])
        # end of style changes
        self._listboxes: list[PaddedListbox] = []
        # cross-platform suggestions: dismissed and already notified games, per platform
        self._suggest_pending: str | None = None
        self._suggest_dismissed: dict[str, set[str]] = {}
        self._suggest_seen: dict[str, set[str]] = {}

        root_frame = ttk.Frame(root, padding=(20, 14, 20, 20))
        root_frame.grid(column=0, row=0, sticky="nsew")
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        root_frame.columnconfigure(0, weight=1)
        root_frame.rowconfigure(1, weight=1)
        # Top bar: the app's name, the pages, and the tray button
        top = ttk.Frame(root_frame)
        top.grid(column=0, row=0, sticky="ew", pady=(0, 16))
        top.columnconfigure(2, weight=1)
        with Image_module.open(resource_path("icons/pickaxe.ico")) as image:
            self._brand_image = PhotoImage(
                master=root, image=image.convert("RGBA").resize((24, 24), Image_module.Resampling.LANCZOS)
            )
        self._brand = ttk.Label(
            top,
            text="VibeDropsMiner",
            image=self._brand_image,  # type: ignore[arg-type]
            compound="left",
            style="Brand.TLabel",
        )
        self._brand.grid(column=0, row=0, sticky="w", padx=(0, 32))
        content = ttk.Frame(root_frame)
        content.grid(column=0, row=1, sticky="nsew")
        self.nav = NavBar(self, top, content)
        self.nav.frame.grid(column=1, row=0, sticky="sw")
        tray_frame = ttk.Frame(top)
        tray_frame.grid(column=3, row=0, sticky="e")
        self.tray = TrayIcon(self, tray_frame)
        overview = ttk.Frame(content)
        campaigns = ttk.Frame(content)
        settings_page = ttk.Frame(content)
        help_page = ttk.Frame(content)

        # Overview: problems, the scorebug, the two team panels, and activity/channels
        overview.columnconfigure(0, weight=1, uniform="teams")
        overview.columnconfigure(1, weight=1, uniform="teams")
        self.alerts = AlertStrip(self, overview)
        self.alerts.frame.grid(column=0, row=0, columnspan=2, sticky="ew", pady=(0, 12))
        self.alerts.frame.grid_remove()
        self.scorebug = Scorebug(self, overview)
        self.scorebug.canvas.grid(column=0, row=1, columnspan=2, sticky="ew")
        self.twitch_card = PlatformCard(self, overview, platform="twitch", title="Twitch")
        self.twitch_card.frame.grid(column=0, row=2, sticky="nsew", padx=(0, 7), pady=(12, 0))
        self.twitch_card.set_chip_map({
            _("gui", "status", "twitch_disabled"): "off",
            _("gui", "status", "idle"): "idle",
        })
        self.status = StatusBar(self, self.twitch_card)
        self.login = LoginForm(self, self.twitch_card)
        self.progress = CampaignProgress(self, self.twitch_card)
        self._twitch_turn_on = ttk.Button(
            self.twitch_card.footer,
            text=_("gui", "card", "turn_on"),
            style="Accent.TButton",
            command=self._enable_twitch,
        )
        self._twitch_turn_on.grid(column=2, row=0, sticky="e", padx=(12, 0))
        self._twitch_turn_on.grid_remove()
        self.kick_card = PlatformCard(self, overview, platform="kick", title="Kick")
        self.kick_card.frame.grid(column=1, row=2, sticky="nsew", padx=(7, 0), pady=(12, 0))
        # under each team panel, its own activity log
        overview.rowconfigure(3, weight=1, minsize=170)
        twitch_bottom = ttk.Frame(overview, style="Panel.TFrame", padding=(14, 10, 14, 14))
        twitch_bottom.grid(column=0, row=3, sticky="nsew", padx=(0, 7), pady=(12, 0))
        self._overview = overview
        self._twitch_bottom = twitch_bottom
        twitch_bottom.columnconfigure(0, weight=1)
        twitch_bottom.rowconfigure(1, weight=1)
        twitch_header = ttk.Frame(twitch_bottom, style="Panel.TFrame")
        twitch_header.grid(column=0, row=0, sticky="ew", pady=(0, 8))
        # both log headers are the same height, so the two logs line up
        twitch_header.rowconfigure(0, minsize=34)
        ttk.Label(twitch_header, text=_("gui", "output"), style="PanelSection.TLabel").grid(
            column=0, row=0, sticky="w"
        )
        self.output = ConsoleOutput(self, twitch_bottom)
        self.output.frame.grid(column=0, row=1, sticky="nsew")
        # the Twitch miner keeps its channels here; they're shown through the channel picker
        # on the Twitch panel, the table itself isn't shown
        self.channels = ChannelList(self, twitch_bottom, twitch_header)
        kick_bottom = ttk.Frame(overview, style="Panel.TFrame", padding=(14, 10, 14, 14))
        kick_bottom.grid(column=1, row=3, sticky="nsew", padx=(7, 0), pady=(12, 0))
        self._kick_bottom = kick_bottom
        # narrow window: one team at a time below the scorebug, picked with this
        self._team_var = StringVar(overview, "twitch")
        self._team_bar = ttk.Frame(overview, style="SegmentBar.TFrame")
        for column, platform in enumerate(("twitch", "kick")):
            ttk.Radiobutton(
                self._team_bar,
                text=_("gui", "tabs", platform),
                image=self.icons.get("disc", platform),  # type: ignore[arg-type]
                compound="left",
                value=platform,
                variable=self._team_var,
                command=self._layout_overview,
                style="Segment.TRadiobutton",
            ).grid(column=column, row=0)
        kick_bottom.columnconfigure(0, weight=1)
        kick_bottom.rowconfigure(1, weight=1)
        kick_header = ttk.Frame(kick_bottom, style="Panel.TFrame")
        kick_header.grid(column=0, row=0, sticky="ew", pady=(0, 8))
        kick_header.rowconfigure(0, minsize=34)
        ttk.Label(kick_header, text=_("gui", "output"), style="PanelSection.TLabel").grid(
            column=0, row=0, sticky="w"
        )
        self.kick_output = ConsoleOutput(self, kick_bottom)
        self.kick_output.frame.grid(column=0, row=1, sticky="nsew")

        # Campaigns: Twitch and Kick, one at a time
        campaigns.columnconfigure(0, weight=1)
        campaigns.rowconfigure(1, weight=1)
        campaigns_header = ttk.Frame(campaigns)
        campaigns_header.grid(column=0, row=0, sticky="ew", pady=(0, 14))
        campaigns_body = ttk.Frame(campaigns)
        campaigns_body.grid(column=0, row=1, sticky="nsew")
        self.campaign_tabs = NavBar(
            self, campaigns_header, campaigns_body, style="Segment", marker=False
        )
        self.campaign_tabs.frame.grid(column=0, row=0, sticky="w")
        campaigns_header.columnconfigure(1, weight=1)
        ttk.Button(
            campaigns_header,
            text=_("gui", "settings", "reload"),
            image=self.icons.get("refresh"),  # type: ignore[arg-type]
            compound="left",
            command=self.reload,
        ).grid(column=2, row=0, sticky="e")
        twitch_campaigns = ttk.Frame(campaigns_body)
        kick_campaigns = ttk.Frame(campaigns_body)
        self.campaign_tabs.add(
            twitch_campaigns, name=_("gui", "tabs", "twitch"), image=self.icons.get("disc", "twitch")
        )
        self.campaign_tabs.add(
            kick_campaigns, name=_("gui", "tabs", "kick"), image=self.icons.get("disc", "kick")
        )
        self.inv = InventoryOverview(self, twitch_campaigns)
        self.campaign_tabs.add_view_event(self.inv._on_tab_switched)

        # Settings: the app, Twitch and Kick, side by side
        for column in range(3):
            settings_page.columnconfigure(column, weight=1, uniform="settings")
        settings_page.rowconfigure(1, weight=1)
        app_column = settings_column(settings_page, title=_("gui", "settings", "app"), plate="App")
        app_column.grid(column=0, row=1, sticky="nsew", padx=(0, 7))
        twitch_column = settings_column(
            settings_page, title=_("gui", "tabs", "twitch"), plate="Twitch"
        )
        twitch_column.grid(column=1, row=1, sticky="nsew", padx=7)
        kick_column = settings_column(settings_page, title=_("gui", "tabs", "kick"), plate="Kick")
        kick_column.grid(column=2, row=1, sticky="nsew", padx=(7, 0))
        self._settings_page = settings_page
        self._settings_columns = (app_column, twitch_column, kick_column)
        # narrow window: one settings column at a time, picked with this
        self._settings_var = IntVar(settings_page, 0)
        self._settings_bar = ttk.Frame(settings_page, style="SegmentBar.TFrame")
        for column, name in enumerate((
            _("gui", "settings", "app"), _("gui", "tabs", "twitch"), _("gui", "tabs", "kick")
        )):
            ttk.Radiobutton(
                self._settings_bar,
                text=name,
                value=column,
                variable=self._settings_var,
                command=self._layout_settings,
                style="Segment.TRadiobutton",
            ).grid(column=column, row=0)
        # one reload for both platforms, under both of their columns
        reload_bar = ttk.Frame(settings_page, style="Panel.TFrame", padding=(18, 12))
        reload_bar.grid(column=1, row=2, columnspan=2, sticky="ew", padx=(7, 0), pady=(12, 0))
        self._reload_bar = reload_bar
        reload_bar.columnconfigure(0, weight=1)
        reload_label = ttk.Label(
            reload_bar,
            text=plain(_("gui", "settings", "reload_text")),
            style="PanelMuted.TLabel",
            justify="left",
        )
        reload_label.grid(column=0, row=0, sticky="w")
        follow_width(reload_label, reload_bar, margin=200)
        ttk.Button(
            reload_bar,
            text=_("gui", "settings", "reload"),
            image=self.icons.get("refresh", "panel"),  # type: ignore[arg-type]
            compound="left",
            style="Accent.TButton",
            command=self.reload,
        ).grid(column=1, row=0, sticky="e", padx=(12, 0))
        self.settings = SettingsPanel(
            self, app_column.body, twitch_column.body  # type: ignore[attr-defined]
        )
        self.kick = KickTab(
            self, self.kick_card, kick_campaigns, kick_column.body  # type: ignore[attr-defined]
        )

        def kick_campaigns_shown() -> None:
            # the Kick priority and exclude lists, or the priority mode, may have changed
            if (
                self.nav.current_tab() == self.CAMPAIGNS_TAB
                and self.campaign_tabs.current_tab() == self.KICK_CAMPAIGNS
            ):
                self.kick.refilter()

        self.nav.add_view_event(kick_campaigns_shown)
        self.campaign_tabs.add_view_event(kick_campaigns_shown)

        # Help
        self.help = HelpTab(self, help_page)
        self.websockets = self.help.websockets

        for page, name in (
            (overview, _("gui", "tabs", "overview")),
            (campaigns, _("gui", "tabs", "campaigns")),
            (settings_page, _("gui", "tabs", "settings")),
            (help_page, _("gui", "tabs", "help")),
        ):
            self.nav.add(page, name=name)
        self.nav.select(self.OVERVIEW_TAB)
        root.bind_all("<Control-Tab>", lambda e: self.nav.step(1))
        root.bind_all("<Control-Shift-Tab>", lambda e: self.nav.step(-1))
        root.bind_all("<Control-ISO_Left_Tab>", lambda e: self.nav.step(-1))
        for index in range(4):
            root.bind_all(f"<Control-Key-{index + 1}>", partial(self._select_page, index))
        # below a width, the pages switch to a narrow layout
        self._narrow: bool = False
        root.bind("<Configure>", self._on_resize, add="+")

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
        # clamp minimum window size - measured with the theme applied, as its fonts,
        # paddings and wrap widths decide how much room everything needs
        root.update_idletasks()
        # at least MIN_WIDTH wide, or wider if the content needs it (translations, scaling)
        min_width = max(root.winfo_reqwidth(), self.MIN_WIDTH)
        root.minsize(width=min_width, height=root.winfo_reqheight())
        # Give the window a size of its own. Left alone, Tk resizes the window to whatever
        # its content asks for, every time that changes - text wrapping to the window's width
        # can then keep resizing it. A bit of extra height leaves room for the problem strip.
        width = min_width
        height = max(root.winfo_reqheight(), min(900, root.winfo_screenheight() - 80))
        root.geometry(f"{width}x{height}")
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
        # mining again: whatever stood in the way is gone
        self.alerts.hide("twitch_connection")
        self.alerts.hide("twitch_idle")
        if self.twitch_card._chip_override == "error":
            self.twitch_card.set_chip(None)
        self.progress.display(drop, countdown=countdown, subone=subone)  # main tab
        # inventory overview is updated from within drops themselves via change events
        self.tray.update_title(drop)  # tray

    def clear_drop(self):
        self.progress.display(None)
        self.tray.update_title(None)

    def _select_page(self, index: int, event: tk.Event[tk.Misc] | None = None) -> None:
        self.nav.select(index)

    def _enable_twitch(self) -> None:
        self.settings._vars["twitch_enabled"].set(1)
        self.settings.update_twitch_enabled()

    def reload(self) -> None:
        """
        Reload both platforms: Twitch fetches its inventory again, and the Kick miner
        fetches its campaigns again, retrying the ones that needed an account connected.
        """
        self._twitch.change_state(State.INVENTORY_FETCH)
        self._twitch.kick.reload()

    # the narrowest the window can be made. Below NARROW_BELOW the pages switch to a one-column
    # layout, and back above WIDE_FROM - the gap keeps it from flipping on the edge; with
    # MIN_WIDTH above NARROW_BELOW, the one-column layout isn't used
    MIN_WIDTH = 1250
    NARROW_BELOW = 1000
    WIDE_FROM = 1040

    def _on_resize(self, event: tk.Event[tk.Misc]) -> None:
        if event.widget is not self._root:
            return
        if self._narrow and event.width >= self.WIDE_FROM:
            self._set_narrow(False)
        elif not self._narrow and event.width < self.NARROW_BELOW:
            self._set_narrow(True)

    def _set_narrow(self, narrow: bool) -> None:
        self._narrow = narrow
        # the name next to the logo makes room for the tabs
        self._brand.configure(
            text='' if narrow else "VibeDropsMiner", compound="image" if narrow else "left"
        )
        self._brand.grid_configure(padx=(0, 16 if narrow else 32))
        self.scorebug.set_stacked(narrow)
        self.alerts.set_narrow(narrow)
        self.twitch_card.set_compact(narrow)
        self.kick_card.set_compact(narrow)
        self._layout_overview()
        self._layout_settings()
        self.help.set_narrow(narrow)
        self.inv.set_compact(narrow)
        self.kick.set_compact(narrow)

    def _layout_overview(self) -> None:
        overview = self._overview
        teams = {
            "twitch": (self.twitch_card.frame, self._twitch_bottom),
            "kick": (self.kick_card.frame, self._kick_bottom),
        }
        if not self._narrow:
            self._team_bar.grid_remove()
            for column, (card, bottom) in enumerate(teams.values()):
                padx = (0, 7) if column == 0 else (7, 0)
                card.grid(column=column, row=2, columnspan=1, sticky="nsew", padx=padx,
                          pady=(12, 0))
                bottom.grid(column=column, row=3, columnspan=1, sticky="nsew", padx=padx,
                            pady=(12, 0))
            overview.rowconfigure(3, weight=1, minsize=170)
            overview.rowconfigure(4, weight=0, minsize=0)
            return
        # one team at a time; both clocks stay on the stacked scorebug above
        self._team_bar.grid(column=0, row=2, columnspan=2, sticky="w", pady=(12, 0))
        shown = self._team_var.get()
        for platform, (card, bottom) in teams.items():
            if platform == shown:
                card.grid(column=0, row=3, columnspan=2, sticky="nsew", padx=0, pady=(10, 0))
                bottom.grid(column=0, row=4, columnspan=2, sticky="nsew", padx=0, pady=(12, 0))
            else:
                card.grid_remove()
                bottom.grid_remove()
        overview.rowconfigure(3, weight=0, minsize=0)
        overview.rowconfigure(4, weight=1, minsize=100)

    def _layout_settings(self) -> None:
        columns = self._settings_columns
        if not self._narrow:
            self._settings_bar.grid_remove()
            for index, column in enumerate(columns):
                padx = ((0, 7), 7, (7, 0))[index]
                column.grid(column=index, row=1, columnspan=1, sticky="nsew", padx=padx)
            self._reload_bar.grid(column=1, row=2, columnspan=2, sticky="ew", padx=(7, 0))
            return
        self._settings_bar.grid(column=0, row=0, columnspan=3, sticky="w", pady=(0, 12))
        shown = self._settings_var.get()
        for index, column in enumerate(columns):
            if index == shown:
                column.grid(column=0, row=1, columnspan=3, sticky="nsew", padx=0)
            else:
                column.grid_remove()
        self._reload_bar.grid(column=0, row=2, columnspan=3, sticky="ew", padx=0)

    def check_suggestions(self) -> None:
        """
        Check, soon, for games with drops on one platform that are on the other platform's
        priority list but not on this one's. Many changes come at once, so it's coalesced.
        """
        if getattr(self, "_suggest_pending", None) is None and hasattr(self, "kick"):
            self._suggest_pending = self._root.after_idle(self._check_suggestions)

    def _check_suggestions(self) -> None:
        self._suggest_pending = None
        settings = self._twitch.settings

        def norm(name: str) -> str:
            return ' '.join(name.split()).casefold()

        for platform, other, enabled, games, own_priority, own_exclude, other_priority in (
            (
                "kick", "twitch", settings.kick_enabled, self.kick.current_games(),
                settings.kick_priority, settings.kick_exclude, settings.priority,
            ),
            (
                "twitch", "kick", settings.twitch_enabled, self.inv.current_games(),
                settings.priority, settings.exclude, settings.kick_priority,
            ),
        ):
            key = f"{platform}_suggest"
            wanted = {norm(name) for name in other_priority}
            have = {norm(name) for name in own_priority} | {norm(name) for name in own_exclude}
            dismissed = self._suggest_dismissed.setdefault(platform, set())
            suggested: dict[str, str] = {}
            if settings.cross_priority and enabled:
                for name in games:
                    n = norm(name)
                    if n in wanted and n not in have and n not in dismissed:
                        suggested.setdefault(n, name)
            if not suggested:
                self.alerts.hide(key)
                continue
            names = list(suggested.values())
            shown = ", ".join(names[:3])
            if len(names) > 3:
                shown = _("gui", "alerts", "games_more").format(
                    games=shown, amount=len(names) - 3
                )
            text = _("gui", "alerts", key).format(games=shown)
            target = self.kick if platform == "kick" else self.settings
            self.alerts.show(
                key,
                text,
                action=_("gui", "alerts", f"add_{platform}"),
                command=partial(target.add_priority_games, names),
                platform=platform,
                note=True,
                dismiss=partial(dismissed.update, suggested),
            )
            # a tray notification for games not suggested before
            seen = self._suggest_seen.setdefault(platform, set())
            new = set(suggested) - seen
            seen.update(suggested)
            if new:
                self.tray.notify(
                    text,
                    _("gui", "alerts", "suggest_title").format(
                        platform=_("gui", "tabs", platform)
                    ),
                )

    def show_activity(self) -> None:
        self.nav.select(self.OVERVIEW_TAB)

    def show_help(self) -> None:
        self.nav.select(self.HELP_TAB)

    def show_app_settings(self) -> None:
        self.nav.select(self.SETTINGS_TAB)

    @staticmethod
    def _starts_like(message: str, template: str) -> bool:
        # does the message come from this (formatted) translation string?
        prefix = template.split("{", 1)[0].strip()
        return bool(prefix) and message.startswith(prefix)

    def print(self, message: str):
        # Kick messages go to the log under the Kick panel, everything else under Twitch
        if message.startswith(KICK_PREFIX):
            message = message[len(KICK_PREFIX):].lstrip()
            self.kick_output.print(message)
            if _("kick", "cloudflare") in message:
                self.kick.blocked = True
            return
        self.output.print(message)
        # problems the Twitch miner only reports in the log surface on the problem strip
        if (
            self._starts_like(message, _("error", "no_connection"))
            or self._starts_like(message, _("error", "site_down"))
        ):
            self.alerts.show(
                "twitch_connection",
                _("gui", "alerts", "twitch_connection"),
                action=_("gui", "alerts", "show_activity"),
                command=self.show_activity,
                platform="twitch",
            )
            self.twitch_card.set_chip("error")
        elif message in (_("status", "no_campaign"), _("status", "no_channel")):
            self.alerts.show(
                "twitch_idle",
                _("gui", "alerts", "twitch_idle"),
                action=_("gui", "alerts", "open_settings"),
                command=self.show_app_settings,
                platform="twitch",
                note=True,
            )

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
        Apply the "Scorebug" palette (dark or light) to every ttk style and Tk widget.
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

        # Drawn images follow the palette
        self.icons.apply(p)
        self._check_images["off"].paste(checkbox_image(p, checked=False))
        self._check_images["hover"].paste(checkbox_image(p, checked=False, hover=True))
        self._check_images["on"].paste(checkbox_image(p, checked=True))

        # Base
        s.configure(
            '.',
            background=p.ground,
            foreground=p.ink,
            bordercolor=p.rule,
            lightcolor=p.ground,
            darkcolor=p.ground,
            troughcolor=p.well,
            focuscolor=p.link,
            selectbackground=p.select,
            selectforeground=p.ink,
            insertcolor=p.ink,
            fieldbackground=p.well,
            font=fonts["body"],
        )
        s.map('.', foreground=[("disabled", p.faint)])
        # Frames
        s.configure("TFrame", background=p.ground)
        s.configure("NavBar.TFrame", background=p.ground)
        s.configure("SegmentBar.TFrame", background=p.raised)
        s.configure("NavMark.TFrame", background=p.ground)
        s.configure("NavMarkOn.TFrame", background=p.ink)
        s.configure("Panel.TFrame", background=p.panel)
        s.configure("Well.TFrame", background=p.well)
        s.configure("Rule.TFrame", background=p.rule)
        s.configure("Alert.TFrame", background=p.danger_tint)
        s.configure("Note.TFrame", background=p.panel)
        # Labels on the ground
        s.configure("TLabel", background=p.ground, foreground=p.ink)
        s.configure("Muted.TLabel", foreground=p.muted)
        s.configure("Brand.TLabel", font=fonts["brand"], foreground=p.ink)
        s.configure("Warn.TLabel", foreground=p.warn)
        s.configure("Danger.TLabel", foreground=p.danger)
        s.configure("Link.TLabel", font=fonts["underlined"], foreground=p.link)
        s.configure("Alert.TLabel", background=p.danger_tint, foreground=p.ink)
        s.configure("Note.TLabel", background=p.panel, foreground=p.ink)
        # Labels on panels
        for name, fg, font in (
            ("Panel", p.ink, fonts["body"]),
            ("PanelMuted", p.muted, fonts["body"]),
            ("PanelFaint", p.faint, fonts["body"]),
            ("PanelStrong", p.ink, fonts["body_bold"]),
            ("PanelHeading", p.ink, fonts["heading"]),
            ("PanelSection", p.ink, fonts["section"]),
            ("PanelLoot", p.loot_text, fonts["body_bold"]),
            ("PanelOk", p.ink, fonts["body_bold"]),
            ("PanelWarn", p.muted, fonts["body"]),
            ("PanelDanger", p.danger, fonts["body_bold"]),
            ("PanelDangerLink", p.danger, fonts["underlined"]),
            ("PanelLink", p.link, fonts["underlined"]),
            ("FieldLabel", p.muted, fonts["small_bold"]),
        ):
            s.configure(f"{name}.TLabel", background=p.panel, foreground=fg, font=font)
        s.configure("MS.TLabel", font=fonts["monospaced"], background=p.panel, foreground=p.ink)
        # Labels in wells (the drop lists)
        for name, fg, font in (
            ("Well", p.ink, fonts["body"]),
            ("WellMuted", p.muted, fonts["body"]),
            ("WellFaint", p.faint, fonts["body"]),
            ("WellStrong", p.ink, fonts["body_bold"]),
            ("WellLoot", p.loot_text, fonts["body_bold"]),
            ("WellWarn", p.warn, fonts["body"]),
            ("WellTwitch", p.twitch_text, fonts["body_bold"]),
            ("WellKick", p.kick_text, fonts["body_bold"]),
        ):
            s.configure(f"{name}.TLabel", background=p.well, foreground=fg, font=font)
        # The plates heading the settings columns
        for name, bg, fg in (
            ("App", p.plate, p.plate_ink),
            ("Twitch", p.twitch, p.twitch_ink),
            ("Kick", p.kick, p.kick_ink),
        ):
            s.configure(
                f"{name}.Plate.TLabel",
                background=bg,
                foreground=fg,
                font=fonts["plate"],
                padding=(18, 6, 18, 4),
            )
        # Buttons
        s.configure(
            "TButton",
            background=p.raised,
            foreground=p.ink,
            bordercolor=p.raised,
            lightcolor=p.raised,
            darkcolor=p.raised,
            focuscolor=p.link,
            focusthickness=1,
            padding=(12, 5),
            relief="flat",
        )
        s.map(
            "TButton",
            background=[("disabled", p.well), ("pressed", p.rule), ("active", p.select)],
            lightcolor=[("disabled", p.well), ("pressed", p.rule), ("active", p.select)],
            darkcolor=[("disabled", p.well), ("pressed", p.rule), ("active", p.select)],
            bordercolor=[("focus", p.link), ("disabled", p.rule)],
            foreground=[("disabled", p.faint)],
        )
        # the one action that's needed now: ink on a light button, the strongest contrast
        s.configure(
            "Accent.TButton",
            background=p.ink,
            foreground=p.panel,
            bordercolor=p.ink,
            lightcolor=p.ink,
            darkcolor=p.ink,
            font=fonts["body_bold"],
        )
        s.map(
            "Accent.TButton",
            background=[("disabled", p.well), ("pressed", p.muted), ("active", p.muted)],
            lightcolor=[("disabled", p.well), ("pressed", p.muted), ("active", p.muted)],
            darkcolor=[("disabled", p.well), ("pressed", p.muted), ("active", p.muted)],
            bordercolor=[("focus", p.link), ("disabled", p.rule)],
            foreground=[("disabled", p.faint)],
        )
        s.configure("Danger.TButton", foreground=p.danger, font=fonts["body_bold"])
        s.configure("Icon.TButton", padding=(7, 6))
        # Checkbuttons: the drawn indicator, on the ground or on a panel
        for name, bg in (("TCheckbutton", p.ground), ("Panel.TCheckbutton", p.panel)):
            s.configure(
                name, background=bg, foreground=p.ink, padding=(0, 2), focuscolor=p.link
            )
            s.map(
                name,
                background=[("active", bg), ("pressed", bg)],
                foreground=[("disabled", p.faint)],
            )
        s.configure("Strong.Panel.TCheckbutton", font=fonts["body_bold"])
        # a fixed wrap width: changing a style re-lays out the whole window,
        # so it must never follow the window's size
        s.configure("Wrap.Panel.TCheckbutton", wraplength=fonts["body"].measure("0") * 36)
        # Radiobuttons used as the page tabs and as segmented switches
        s.configure(
            "Nav.TRadiobutton",
            background=p.ground,
            foreground=p.muted,
            font=fonts["nav"],
            padding=(10, 6, 10, 7),
            focuscolor=p.link,
        )
        s.map(
            "Nav.TRadiobutton",
            background=[("active", p.ground)],
            foreground=[("selected", p.ink), ("active", p.ink)],
        )
        s.configure(
            "Segment.TRadiobutton",
            background=p.raised,
            foreground=p.muted,
            font=fonts["body_bold"],
            padding=(14, 5),
            focuscolor=p.link,
        )
        s.map(
            "Segment.TRadiobutton",
            background=[("selected", p.ink), ("active", p.select)],
            foreground=[("selected", p.panel), ("active", p.ink)],
        )
        # Entries and comboboxes
        s.configure(
            "TEntry",
            fieldbackground=p.well,
            foreground=p.ink,
            bordercolor=p.rule,
            lightcolor=p.well,
            darkcolor=p.well,
            insertcolor=p.ink,
            padding=(8, 5),
        )
        s.map(
            "TEntry",
            bordercolor=[("focus", p.link)],
            lightcolor=[("focus", p.well)],
            foreground=[("disabled", p.faint)],
        )
        s.configure(
            "TCombobox",
            fieldbackground=p.well,
            background=p.raised,
            foreground=p.ink,
            bordercolor=p.rule,
            lightcolor=p.well,
            darkcolor=p.well,
            arrowcolor=p.ink,
            insertcolor=p.ink,
            padding=(8, 5),
        )
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", p.well)],
            background=[("readonly", p.raised), ("active", p.select)],
            foreground=[("readonly", p.ink), ("disabled", p.faint)],
            bordercolor=[("focus", p.link)],
            arrowcolor=[("disabled", p.faint)],
        )
        # Tables
        row_height = fonts["body"].metrics("linespace") + 12
        s.configure(
            "Treeview",
            background=p.well,
            fieldbackground=p.well,
            foreground=p.ink,
            bordercolor=p.well,
            lightcolor=p.well,
            darkcolor=p.well,
            rowheight=row_height,
            font=fonts["body"],
        )
        s.map("Treeview", background=[("selected", p.select)], foreground=[("selected", p.ink)])
        s.configure(
            "Treeview.Heading",
            background=p.panel,
            foreground=p.muted,
            bordercolor=p.rule,
            lightcolor=p.panel,
            darkcolor=p.panel,
            relief="flat",
            padding=(8, 5),
            font=fonts["small_bold"],
        )
        s.map("Treeview.Heading", background=[("active", p.raised)])
        # Progress bars: the platform's colour for drops, amber for claimed loot
        for name, color, thickness in (
            ("Twitch.Thin.Horizontal.TProgressbar", p.twitch_text, 5),
            ("Kick.Thin.Horizontal.TProgressbar", p.kick_text, 5),
            ("Loot.Thin.Horizontal.TProgressbar", p.loot, 5),
            ("Horizontal.TProgressbar", p.loot, 8),
        ):
            # NOTE: clam draws progress bars with scrollbar elements,
            # so the bar's thickness is controlled by the arrow size
            s.configure(
                name,
                background=color,
                troughcolor=p.rule,
                bordercolor=p.rule,
                lightcolor=color,
                darkcolor=color,
                arrowsize=thickness,
            )
        # Separators and scrollbars
        s.configure("TSeparator", background=p.rule)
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
        self._root.configure(background=p.ground)
        self.output.configure_theme(p, fonts)
        self.kick_output.configure_theme(p, fonts)
        self.channels.configure_theme(p, fonts)
        for listbox in self._listboxes:
            listbox.configure_theme(
                bg=p.well, fg=p.ink, sel_bg=p.select, sel_fg=p.ink, border=p.rule
            )
            listbox.config(font=fonts["body"])
        self.kick.configure_theme(p)
        self.help.scroll.configure_theme(p)
        self.inv.configure_theme(palette=p)
        self.inv.refresh()
        self.scorebug.redraw()

        # Tk option database for popups (combobox dropdowns)
        for key, value in (
            ("*TCombobox*Listbox.background", p.well),
            ("*TCombobox*Listbox.foreground", p.ink),
            ("*TCombobox*Listbox.selectBackground", p.select),
            ("*TCombobox*Listbox.selectForeground", p.ink),
            ("*TCombobox*Listbox.font", fonts["body"]),
            ("*Listbox.background", p.well),
            ("*Listbox.foreground", p.ink),
            ("*Listbox.selectBackground", p.select),
            ("*Listbox.selectForeground", p.ink),
            ("*selectBackground", p.select),
            ("*selectForeground", p.ink),
        ):
            self._root.option_add(key, value)

        # Match the Windows title bar to the window, in dark mode
        if dark:
            red, green, blue = (int(p.ground[i:i + 2], 16) for i in (1, 3, 5))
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
