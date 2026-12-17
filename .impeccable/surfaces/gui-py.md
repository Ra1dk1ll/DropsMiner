---
version: 1
slug: "gui-py"
primary_target: "gui.py"
related_targets: []
---

# Surface brief: VibeDropsMiner desktop window (gui.py)

Scope: the whole Tk window (replacement world). Mode: Operate.
Audience and job: a gamer who pops the window out of the tray for a few seconds to check that Twitch and Kick are both earning, then hides it again. Setup is rare.
Must show at a glance: time left on each platform's drop, both platforms together, claimed and upcoming drops, and any problem that needs the user.
Constraints: every existing feature and the GUI API used by twitch.py/kick.py; translate.py strings; dark and light modes; pure Tk/ttk.
Open decisions: none.

## Direction contract

THESIS: The window is a match scorebug: Twitch and Kick are the two teams, each with its plate, its score (drops claimed in the current campaign) and its clock (time left on the drop), facing each other across one band. It refuses the category default of a grey launcher dashboard with nested platform tabs.

OWN-WORLD: Broadcast studio navy ground (#0E1220) with one step-up panel (#161B2B) and hairline rules (#263049); Twitch plate purple (#772CE8, white type) and Kick plate green (#53FC18, ink type) are full-colour fields, never glows; clocks in white on near-black plates; broadcast amber (#FFB020) only for claimed loot and the score; red only for problems. Saira Condensed (Bold/ExtraBold, uppercase on plates, digits set in fixed cells) for plates, scores and clocks; the platform UI font for everything else. Slanted plate edges on the band only. Light mode: cool paper ground (#EDEFF4), white panels, navy ink, the same plates.

STORY: The user opens the window and reads both plates in one look: who is mining, how long until the next drop, how many are claimed. If anything needs them, a red strip above the band says what and offers the fix. Otherwise they glance at the split list of drops per platform, maybe switch channel, and minimise to tray.

FIRST VIEWPORT: Top bar: pickaxe, VibeDropsMiner, flat nav (Overview, Campaigns, Settings, Help), Minimize to tray on the right. Under it, the problem strip (only when needed). Then the scorebug band full width, ~100px: Twitch plate, score, clock and status left; mirrored Kick clock, score and plate right. Below, two equal team panels (game, campaign, reward, drop list with claimed/current/next, watching and account line with its action). Bottom: Activity log (merged, team-coloured markers) with a Twitch channels toggle.

FORM: Match scorebug (broadcast score graphic) as the shell's signature move; list position: candidate 1 of my grounded list, chosen by the user over the dealt candidate 7; seed:8dbddf629b7bfe53 (degraded roll, no challengers).

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
