---
name: VibeDropsMiner
description: Twitch and Kick drop miner, read like a match scorebug.
colors:
  studio-navy: "#0E1220"
  studio-panel: "#161B2B"
  studio-raised: "#222A3E"
  studio-well: "#0B0E19"
  studio-rule: "#2A3350"
  studio-ink: "#EEF1F7"
  studio-muted: "#A0A9BE"
  studio-faint: "#828BA3"
  studio-select: "#2C3655"
  paper-ground: "#ECEEF3"
  paper-panel: "#FFFFFF"
  paper-raised: "#E2E6EE"
  paper-well: "#F6F7FA"
  paper-rule: "#D2D7E2"
  paper-ink: "#121726"
  paper-muted: "#525B72"
  paper-faint: "#646D82"
  paper-select: "#DAE0EE"
  broadcast-black: "#05070D"
  broadcast-black-light: "#121726"
  plate-ink: "#FFFFFF"
  plate-muted: "#8E97AD"
  plate-muted-light: "#9AA3B8"
  plate-rule: "#232A3D"
  plate-rule-light: "#2E3650"
  twitch-plate: "#772CE8"
  twitch-on-plate: "#B794FF"
  twitch-text-light: "#6420CF"
  twitch-tint: "#2C2452"
  twitch-tint-light: "#EDE5FD"
  kick-plate: "#53FC18"
  kick-ink: "#06120A"
  kick-on-plate: "#6DFF3E"
  kick-text-light: "#1D7406"
  loot-amber: "#FFB020"
  loot-text: "#FFB838"
  loot-text-light: "#9A5B00"
  ok: "#5ED6A0"
  ok-light: "#12804F"
  warn: "#FF9A4D"
  warn-light: "#B85000"
  danger: "#FF5F5F"
  danger-light: "#C9282D"
  danger-tint: "#3B1622"
  danger-tint-light: "#FCE6E7"
  link: "#8DB6FF"
  link-light: "#1D5CCB"
typography:
  clock:
    fontFamily: "Saira Condensed, TkDefaultFont"
    fontSize: "38pt"
    fontWeight: 700
  score:
    fontFamily: "Saira Condensed, TkDefaultFont"
    fontSize: "28pt"
    fontWeight: 700
  plate:
    fontFamily: "Saira Condensed ExtraBold, Saira Condensed, TkDefaultFont"
    fontSize: "22pt"
    fontWeight: 800
  brand:
    fontFamily: "Saira Condensed ExtraBold, Saira Condensed, TkDefaultFont"
    fontSize: "19pt"
    fontWeight: 800
  heading:
    fontFamily: "Saira Condensed SemiBold, Saira Condensed, TkDefaultFont"
    fontSize: "17pt"
    fontWeight: 600
  section:
    fontFamily: "Saira Condensed SemiBold, Saira Condensed, TkDefaultFont"
    fontSize: "14pt"
    fontWeight: 600
  plate-small:
    fontFamily: "Saira Condensed, TkDefaultFont"
    fontSize: "11pt"
    fontWeight: 700
  chip:
    fontFamily: "Saira Condensed, TkDefaultFont"
    fontSize: "11pt"
    fontWeight: 700
  nav:
    fontFamily: "TkDefaultFont"
    fontSize: "body + 1pt"
    fontWeight: 700
  body:
    fontFamily: "TkDefaultFont"
    fontSize: "platform default, min 9pt"
    fontWeight: 400
  body-bold:
    fontFamily: "TkDefaultFont"
    fontSize: "platform default, min 9pt"
    fontWeight: 700
  small-bold:
    fontFamily: "TkDefaultFont"
    fontSize: "body - 1pt"
    fontWeight: 700
  mono:
    fontFamily: "Courier New"
    fontSize: "platform default, min 9pt"
    fontWeight: 400
rounded:
  none: "0px"
  check: "4px"
spacing:
  hair: "2px"
  xs: "4px"
  sm: "6px"
  gutter-half: "7px"
  md: "12px"
  gutter: "14px"
  lg: "16px"
  panel: "18px"
  window: "20px"
components:
  button:
    backgroundColor: "{colors.studio-raised}"
    textColor: "{colors.studio-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.none}"
    padding: "5px 12px"
  button-hover:
    backgroundColor: "{colors.studio-select}"
  button-pressed:
    backgroundColor: "{colors.studio-rule}"
  button-accent:
    backgroundColor: "{colors.studio-ink}"
    textColor: "{colors.studio-panel}"
    typography: "{typography.body-bold}"
    rounded: "{rounded.none}"
    padding: "5px 12px"
  button-accent-hover:
    backgroundColor: "{colors.studio-muted}"
  button-icon:
    backgroundColor: "{colors.studio-raised}"
    rounded: "{rounded.none}"
    padding: "6px 7px"
  nav-tab:
    backgroundColor: "{colors.studio-navy}"
    textColor: "{colors.studio-muted}"
    typography: "{typography.nav}"
    padding: "6px 10px 7px"
  nav-tab-selected:
    textColor: "{colors.studio-ink}"
  segment:
    backgroundColor: "{colors.studio-raised}"
    textColor: "{colors.studio-muted}"
    typography: "{typography.body-bold}"
    padding: "5px 14px"
  segment-selected:
    backgroundColor: "{colors.studio-ink}"
    textColor: "{colors.studio-panel}"
  entry:
    backgroundColor: "{colors.studio-well}"
    textColor: "{colors.studio-ink}"
    rounded: "{rounded.none}"
    padding: "5px 8px"
  team-panel:
    backgroundColor: "{colors.studio-panel}"
    textColor: "{colors.studio-ink}"
    rounded: "{rounded.none}"
    padding: "14px 18px"
  alert-strip:
    backgroundColor: "{colors.danger-tint}"
    textColor: "{colors.studio-ink}"
    padding: "8px 14px"
  plate-twitch:
    backgroundColor: "{colors.twitch-plate}"
    textColor: "{colors.plate-ink}"
    typography: "{typography.plate}"
    padding: "6px 18px 4px"
  plate-kick:
    backgroundColor: "{colors.kick-plate}"
    textColor: "{colors.kick-ink}"
    typography: "{typography.plate}"
    padding: "6px 18px 4px"
  plate-app:
    backgroundColor: "{colors.broadcast-black}"
    textColor: "{colors.plate-ink}"
    typography: "{typography.plate}"
    padding: "6px 18px 4px"
  scorebug:
    backgroundColor: "{colors.broadcast-black}"
    textColor: "{colors.plate-ink}"
    typography: "{typography.clock}"
    height: "96px"
---

# Design System: VibeDropsMiner

## Overview

**Creative North Star: "The Match Scorebug"**

The window is a broadcast score graphic. Twitch and Kick are the two teams; each owns a full-colour plate, a score (drops claimed in the campaign being mined) and a clock (time left on the current drop), and the two sides face each other across one band at the top of the Overview. Everything else in the window is the studio around that band: a navy ground, one step-up panel, hairline rules, and the platform's own UI font for everything people read or operate.

The system exists for a glance from across the desk, then back to the tray. Loudness is rationed: the plates are the only large colour fields, amber appears only where loot was earned, red appears only where the user must act, and a healthy miner shows no alert strip at all. Navigation is one flat row (Overview, Campaigns, Settings, Help); per-platform pages are gone, replaced by side-by-side team panels and plate-headed settings columns. The world rejects the grey launcher dashboard with nested platform tabs that it replaced ("Ore & graphite"), and it rejects platform colour used as glow: Twitch purple and Kick green are always flat, opaque fields or text, never halos.

This is a native Tk/ttk desktop app on the `clam` theme. Tokens are the hex values in `PALETTES` and the Tk font specs in `create_fonts()` (`gui.py`); components are named by their ttk style names. Dark (`PALETTES[True]`) is the default scene, a dim room lit by monitors; light (`PALETTES[False]`) swaps the studio for cool paper and keeps the plates.

**Key Characteristics:**
- One signature band: the canvas-drawn scorebug with slanted plate edges, full width, 96px tall.
- Two equal teams, mirrored: Twitch on the left reads outward-in, Kick on the right is its mirror image.
- Broadcast-black plates carry the clocks and scores in white and amber; the condensed display face lives only on plates, headings and numbers.
- Square, flat, borderless surfaces separated by tone and 1px rules, not shadows.
- Problems surface themselves in a red strip with the fix button; otherwise the window stays quiet.

## Colors

A cool navy studio with two loud team plates, one amber for loot and one red for trouble; every other colour is a step of the studio's own neutral.

### Primary (the team plates)
- **Twitch Plate** (#772CE8, white type #FFFFFF): the Twitch side of the scorebug and the Twitch settings column plate. As text on panels it lifts to **Twitch Lilac** (#B794FF, dark) or deepens to **Twitch Violet** (#6420CF, light); on the broadcast black it is always lilac. **Twitch Tint** (#2C2452 dark, #EDE5FD light) marks the watched channel's row in the channel table.
- **Kick Plate** (#53FC18, ink type #06120A): the Kick side of the scorebug and the Kick settings column plate. On the plate and as dark-mode text it is **Kick Volt** (#6DFF3E); as light-mode text it deepens to **Kick Turf** (#1D7406).

### Secondary (the broadcast)
- **Broadcast Black** (#05070D dark, #121726 light): the score and clock plates of the scorebug, and the App settings column plate. Type on it is **Plate White** (#FFFFFF), secondary text **Plate Muted** (#8E97AD / #9AA3B8), tracks and idle chips **Plate Rule** (#232A3D / #2E3650).
- **Loot Amber** (#FFB020): the score on the plate, the score plate's claim flash, the claimed-drop progress fill. As text on panels and wells it is **Loot Text** (#FFB838 dark, #9A5B00 light): claimed drop details, the check icon on claimed drops, claimed lines in the activity log.

### Tertiary (signal)
- **Danger** (#FF5F5F dark, #C9282D light): the alert icon, the scorebug's `LOGIN` and `ERROR` chips, `PanelDanger` text and `Danger.TButton`. **Danger Tint** (#3B1622 dark, #FCE6E7 light) is the alert strip's ground.
- **Warn** (#FF9A4D / #B85000), **Ok** (#5ED6A0 / #12804F) and **Link** (#8DB6FF / #1D5CCB): text-only signals. Link is also every focus ring.

### Neutral (the studio)
- **Studio Navy** (#0E1220) / **Paper Ground** (#ECEEF3): the window and the Windows title bar in dark mode.
- **Studio Panel** (#161B2B) / **Paper Panel** (#FFFFFF): team panels, settings columns, the activity block, help cards.
- **Raised** (#222A3E / #E2E6EE): buttons, segment bars, scrollbar thumbs.
- **Well** (#0B0E19 / #F6F7FA): sunken areas: drop lists, the log, listboxes, entries, tables.
- **Rule** (#2A3350 / #D2D7E2): borders, 1px dividers, progress troughs, pressed buttons.
- **Ink** (#EEF1F7 / #121726), **Muted** (#A0A9BE / #525B72), **Faint** (#828BA3 / #646D82): text in three steps. **Select** (#2C3655 / #DAE0EE): selected rows and hovered controls.

### Named Rules
**The Amber Is Loot Rule.** Loot Amber marks only what was earned: the score, claimed drops, claim lines in the log, the claimed-progress bar. It is never a generic highlight, warning or call to action.

**The Red Is a Problem Rule.** Danger red appears only where the user must do something (logged out, blocked, unlinked, error). A healthy miner shows no red anywhere, and the alert strip is removed from the grid when empty.

**The Flat Plate Rule.** Twitch purple and Kick green are opaque fields with their own ink (white on purple, #06120A on green), or plain text tints. No gradients, glows or translucent washes of team colour.

## Typography

**Display Font:** Saira Condensed (SemiBold, Bold, ExtraBold), bundled from `fonts/` under the SIL OFL and registered per-process at startup; falls back to the platform UI font in bold. It is the broadcast voice: tall, narrow, numeric.
**Body Font:** `TkDefaultFont`, the platform's own UI face, at its native size (never below 9pt). Everything people read or operate is set in it.
**Mono:** Courier New at body size, only for `MS.TLabel` technical readouts.

### Hierarchy
- **Clock** (Saira Condensed Bold, 38pt): time left on the drop, on the broadcast black. Every digit is drawn in a fixed-width cell (`Scorebug._draw_clock`) so a ticking clock never jitters. White while mining, Plate Muted otherwise.
- **Score** (Saira Condensed Bold, 28pt): `claimed/total` in Loot Amber; an en dash in Plate Muted when nothing is mined.
- **Plate** (Saira Condensed ExtraBold, 22pt, uppercase): the platform name on scorebug plates and the `App/Twitch/Kick.Plate.TLabel` settings headers.
- **Brand** (Saira Condensed ExtraBold, 19pt): "VibeDropsMiner" beside the 24px pickaxe in the top bar. Not uppercased.
- **Heading** (Saira Condensed SemiBold, 17pt): the game name in a team panel (`PanelHeading.TLabel`).
- **Section** (Saira Condensed SemiBold, 14pt): section titles inside panels (`PanelSection.TLabel`) and the drop percentage on the plate.
- **Plate Small / Chip** (Saira Condensed Bold, 11pt, uppercase): the `CLAIMED` caption under the score and the state chip (`MINING`, `IDLE`, `LOGIN`, `ERROR`, `BUSY`, `OFF`) on the clock plate.
- **Nav** (UI font bold, body + 1pt): the page tabs.
- **Body / Body Bold** (UI font, native size): all reading text, buttons (accent buttons bold), segments, list rows.
- **Small Bold** (UI font bold, body - 1pt): field labels above inputs (`FieldLabel.TLabel`) and table headings.

### Named Rules
**The Plates Speak Condensed Rule.** Saira Condensed is reserved for plates, scores, clocks, the brand and panel headings. Labels, buttons, inputs, lists and messages stay in the platform UI font, so 20 community translations render in a face that covers their script.

**The Fixed Cell Rule.** Any ticking number in the display face is drawn digit by digit in equal-width cells, never as one proportional string.

## Layout

One window, one shared content area under a flat top bar. The root frame is padded 20px on the sides and bottom, 14px on top; the top bar holds the brand (32px clear to its right), the nav tabs, and Minimize to Tray flush right, with 16px below it.

The Overview is a two-column grid of equal (`uniform="teams"`) columns with a 14px gutter (7px either side). Top to bottom: the alert strip (spans both columns, 12px below, only when needed), the scorebug (full width, 96px), the two team panels (12px above), then under each team panel its own activity log under a Section heading (minimum 170px, takes all spare height). Both headers are 34px tall so the two logs line up. There's no channels table on screen: the channel pickers on the team panels are the way to switch. Settings is three equal columns (`uniform="settings"`), App, Twitch, Kick, with the same 14px gutters.

The window can be made as narrow as 600px. Below 1000px wide it switches to a one-column layout, and back above 1040px (the gap keeps it from flipping at the edge): the brand drops to the logo alone; the scorebug stacks Twitch's row (84px) above Kick's; the Overview shows one team at a time under a Twitch / Kick segment bar, with one alert row before "+N more", one drop less in the list and a narrower channel picker; Settings shows one column at a time under an App / Twitch / Kick segment bar; Help moves its side column underneath; the campaign filters lose their "Show" label and sit closer, and the Twitch cards put their drops under the campaign's info. Campaigns switches Twitch and Kick with a segment bar, 14px above the content; both platforms have the same filter bar (Show: Not linked, Upcoming, Expired, Excluded, Finished) over their cards, 12px above them.

Spacing steps are 2, 4, 6, 12, 14, 16, 18 and 20px: 4px between nav items and icon-button stacks, 6px between an input and its list, 12px between blocks within a panel, 14px between field groups (field label 4px above its input), 18px panel side padding. The window's minimum size is clamped to its requested size, so every page fits without clipping; labels wrap to their container width instead of truncating.

The scorebug collapses rather than reflows: below 470px per side the plates narrow (196px to 150px) and the score plate shrinks (104px to 84px); below 360px the score plate is dropped; the state chip only draws where it clears the clock by 12px.

## Elevation & Depth

Flat. No shadows exist anywhere in the system. Depth is tonal: the navy ground, panels one step lighter, wells one step darker than the ground (lists and inputs read as sunk into the panel), raised buttons one step above the panel. Separation is a 1px `Rule.TFrame` or a gutter of ground showing between panels. The only layering effect is the scorebug's claim flash: the score plate blends from Broadcast Black to Loot Amber and back over 12 steps of 50ms when a drop is claimed, the one authored motion in the window.

### Named Rules
**The Tone Not Shadow Rule.** Raise or sink a surface by moving one step on the ground, panel, well, raised ladder; never with a drop shadow, bevel or `relief` other than flat.

## Shapes

Square. Panels, plates, buttons, entries, chips, tables and the alert strip all have 0px corners. The one exception is the drawn checkbox indicator: an 18px square with 4px corners, filled with ink and a panel-coloured check when on, a well fill with a 1.5px faint (hover: muted) outline when off.

The slant belongs to the band only: each scorebug segment has a 16px slanted run on its edge, with 4px seams of ground between plate, score and clock, and the Kick side mirrored so the slants point at each other. Settings plates and every other surface are rectangular.

Icons are one family, drawn in code (`IconSet`): 16px, 1.75px round-capped strokes, recoloured per palette key (plus, close, up, down, top, bottom, check, play, disc, dot, alert, link, refresh). Progress bars are thin square bars: 5px for drop progress, 8px default, 4px on the scorebug.

### Named Rules
**The Slant Lives on the Band Rule.** Slanted edges are the scorebug's signature and appear nowhere else.

## Components

### The Scorebug (signature)
A broadcast score graphic on a `tk.Canvas`, 96px tall, full width, two sides separated by a 14px gap. Each side: the team plate (platform name in Plate 22pt uppercase at 18px inset, the account or status line in small UI type at the bottom), the score plate (score 28pt, `CLAIMED` caption 11pt in Plate Muted), and the clock plate (clock 38pt, fixed digit cells, 12px from its edge). The clock plate carries the state chip top-right (20px tall, square, 8px side padding; team on-plate colour with broadcast-black ink while mining, danger red for login and error, Plate Rule with Plate Muted otherwise), the drop percentage in Section type in the team colour below it, and a 4px progress track along its foot (Plate Rule track, team on-plate fill). Disabled platforms draw an empty bar and muted clock.

### Alert Strip
A stack of full-width rows above the scorebug, problems first then notes, at most two visible with a "+N more" button on the tint of the row above it. Problem rows: `Alert.TFrame` on Danger Tint, padding 8px 14px, a 16px filled alert icon in danger red, ink text, and the fix as an `Accent.TButton` on the right. Note rows (nothing to mine, games with drops on the other platform): `Note.TFrame` on the panel, muted icon, plain `TButton`, and for suggestions a dismiss `Icon.TButton` (close icon) after it. Removed from the grid when empty.

### Team Panels
`PlatformCard`: a `Panel.TFrame` at 14px 18px padding. Game name in Heading, campaign in muted body, then the drop list in a `Well.TFrame` (10px 6px): the last claimed drop (amber check, amber detail), the current drop (team-coloured play icon, bold name, team-coloured detail), up to two next drops (faint dot, muted name), each row 4px top and bottom, and a faint "+N more" line when drops are left out. Below: a faint campaign line, a 1px rule, the status line sharing its row with the channel picker (a read-only combobox of the channels this platform can watch, "name · game · N viewers", the watched one first, its list opening leftwards as wide as its longest entry, and a Switch button that turns Accent only once another channel is picked), and an account footer with its action.

### Buttons
- **Default `TButton`:** Raised fill, ink text, square, 5px 12px padding, flat. Hover Select, pressed Rule, disabled Well with Faint text; focus draws a Link-coloured 1px border.
- **`Accent.TButton`:** ink fill, panel-coloured bold text; the one action needed now (alert fixes, Reload, Turn on). Hover and pressed go to Muted.
- **`Danger.TButton`:** default fill with danger-red bold text, for the one destructive action (invalidating the login token, in Help).
- **`Icon.TButton`:** default fill, 6px 7px padding, a 16px line icon; stacked 4px apart beside list editors.

### Navigation
- **`Nav.TRadiobutton`:** the page tabs: no indicator, Nav type, muted text turning ink on hover and selection, 6px 10px 7px padding, with a 3px bar under the selected tab (`NavMarkOn.TFrame`, ink). Ctrl+Tab and Ctrl+1..4 switch pages.
- **`Segment.TRadiobutton`:** segmented switches (Twitch / Kick campaigns) on a Raised bar: muted bold text, 5px 14px; selected is ink fill with panel text, hover is Select.

### Inputs
`TEntry` and `TCombobox`: Well field, ink text, 1px Rule border turning Link on focus, 5px 8px padding, square; readonly comboboxes keep the Well field with a Raised arrow area. Placeholders render in Faint. Field labels sit 4px above in `FieldLabel.TLabel` (Small Bold, muted). List editors pair a combobox and a plus button with a padded Listbox (Well, 8px 4px inner padding) and a column of icon buttons.

### Checkboxes
`TCheckbutton` / `Panel.TCheckbutton` use the drawn indicator (see Shapes) with 8px between box and label; `Strong.Panel.TCheckbutton` sets the label bold for platform on/off switches.

### Settings Columns
`settings_column`: a panel headed by a full-width plate (`App.Plate.TLabel` on Broadcast Black, `Twitch.Plate.TLabel` purple, `Kick.Plate.TLabel` green; uppercase Plate type, 6px 18px 4px padding), body padded 16px 18px 18px.

### Tables, Log and Progress
`Treeview` rows on the Well at linespace + 12px; headings in Small Bold muted on the panel. The watched channel row is tinted Twitch Tint; offline rows Faint, pending rows Muted. Each activity log is a Well text area with a tab stop aligning the message after a faint timestamp; long messages wrap at word boundaries with a hanging indent under the message, so there's no horizontal scrollbar. Claims are bold Loot Text. Progress bars: `Twitch/Kick.Thin.Horizontal.TProgressbar` (5px, team text colour), `Loot.Thin` (5px amber), default 8px amber, all on a Rule trough.

## Do's and Don'ts

### Do:
- **Do** keep both teams visible together on the Overview, Twitch left and Kick mirrored right, in equal `uniform` columns.
- **Do** set plates, scores, clocks and panel headings in Saira Condensed (22pt plate, 28pt score, 38pt clock, 17pt heading) and everything else in `TkDefaultFont`.
- **Do** draw ticking numbers in fixed-width digit cells.
- **Do** use Loot Amber (#FFB020, text #FFB838 / #9A5B00) only for claimed loot and the score.
- **Do** put every problem in the alert strip on Danger Tint (#3B1622 / #FCE6E7) with its fix as an `Accent.TButton`, and remove the strip when nothing is wrong.
- **Do** separate surfaces by the ground / panel / well / raised tone ladder and 1px Rule (#2A3350 / #D2D7E2) dividers.
- **Do** take every colour from `PALETTES` by role and every icon from `IconSet`, so both modes follow `apply_theme`.
- **Do** route every string through `translate.py` and let labels wrap to their container.

### Don't:
- **Don't** reintroduce per-platform page tabs or nested tab rows; navigation is one flat row of four.
- **Don't** use Twitch purple or Kick green as glows, gradients or translucent washes; they are flat plates or text.
- **Don't** use amber for warnings or calls to action, or red for anything the user can't act on.
- **Don't** add drop shadows, bevels, rounded panels or rounded buttons; only the checkbox indicator has 4px corners.
- **Don't** slant anything outside the scorebug band.
- **Don't** set body text, buttons or inputs in the condensed display face, or uppercase anything outside plates and the scorebug's caption and chip.
- **Don't** use emoji or text glyphs as icons; draw them in `IconSet` at 16px with 1.75px strokes.
