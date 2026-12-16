# Source

This folder is a copy of the Claude Code skill from [Impeccable](https://github.com/pbakaus/impeccable)
by Paul Bakaus, licensed under the Apache License 2.0 (see `LICENSE` and `NOTICE.md` here).

- Copied from: `.claude/skills/impeccable` in `pbakaus/impeccable`
- Upstream commit: `ff6a9cdd74d1fb27fd7986504fb6d4ec95e1a87a` (2026-12-16)
- Skill version: 4.13.16
- The files are unmodified, apart from adding `LICENSE`, `NOTICE.md` and this file.

The project's design hook and subagents aren't included: the upstream README notes a manual copy
skips them, and `npx impeccable install` sets them up if wanted.

On first use, the skill's helper tool (`scripts/impeccable`) downloads a small engine binary from
the project's GitHub releases into `~/.impeccable/bin/`, and checks it against the SHA-256 digests
in `scripts/engine-checksums.txt`. If it can't, the skill falls back to reading the project files directly.

To update, copy `.claude/skills/impeccable` from a newer upstream checkout over this folder,
then re-add these three files and update the commit above.
