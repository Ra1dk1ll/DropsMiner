# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop (Python + Tkinter/ttk, `clam` theme; Windows, macOS and Linux builds via PyInstaller and AppImage)

## Users

People who play games and want the timed Twitch and Kick drop rewards (skins, items, cosmetics) without sitting through streams. The miner runs for hours, usually minimized to the system tray. They open the window for a few seconds to check progress, then send it back to the tray. Setup (logging in, ordering the game priority lists, linking accounts) happens rarely.

## Product Purpose

VibeDropsMiner AFK-mines timed drops on Twitch and Kick at the same time, without downloading video: it fakes watching on Twitch through stream metadata, and keeps a light viewer websocket open on Kick. It switches channels when one goes offline or a higher-priority game goes live, and claims finished drops automatically. Success: the user opens the window, sees in seconds that both platforms are earning (or exactly what needs them), and closes it again.

## Positioning

A fork of DevilXD's Twitch Drops Miner whose difference is Kick support running alongside Twitch, independently, in one app.

## Operating Context

- Glance-then-tray: the window is a quick status check, not a workspace.
- At a glance the main screen must show: time left on the current drop, both platforms side by side without switching tabs, what loot is queued next and what has been claimed, and any problem that needs the user (logged out, unlinked game account, Cloudflare block, nothing to mine).
- Tray notifications announce claimed drops.

## Capabilities and Constraints

- Every existing feature stays: Twitch login form, Kick browser/token login, channel list with manual switch, Twitch inventory with filters and campaign cards, Kick campaigns list, per-platform priority and exclude lists, priority mode, enable/disable each platform, language, autostart, tray, tray notifications, dark mode, proxy, advanced options, reload, help/links/websocket status, token invalidation.
- Navigation may be restructured freely (user's answer). The current nested tabs (platform > Main/Inventory/Settings) are felt as too many clicks.
- All UI strings go through `translate.py` (20 community translations in `lang/`); new strings need English defaults there, and layouts must tolerate longer translations.
- Pure Tk/ttk: no web views. Bundled fonts (SIL OFL) live in `fonts/`.
- Both a dark and a light mode exist and are user-selectable.
- The rest of the app calls into the GUI through a fixed API (`gui.status`, `gui.login`, `gui.progress`, `gui.channels`, `gui.inv`, `gui.kick.*`, `gui.websockets`, `gui.tray`, `gui.print`, ...); it must keep working.

## Brand Commitments

- Name: VibeDropsMiner. Pickaxe icon (`icons/pickaxe.ico`) and tray state icons.
- Twitch purple and Kick green identify their platforms.
- Credits DevilXD's original project in Help.

## Evidence on Hand

No real screenshots of the revamped UI, testimonials or usage numbers. Demo data in previews is synthetic.

## Product Principles

1. The glance is the product: status readable in a few seconds, from across the desk.
2. Both platforms are equals and visible together.
3. Problems surface themselves; a healthy miner stays quiet.
4. Loot is the reward: what was claimed and what is next deserve visible space.
5. Setup is rare, so settings get one calm place, not a tab per platform.
