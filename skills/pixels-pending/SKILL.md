---
name: pixels-pending
description: >-
  Centralized, priority-tiered pending work queues for Project Pixels (`D:\RClone - Active\Personal`).
  Separates all open tasks by issue type and criticality into dedicated `.md` queue files so the user
  and agent can pick the highest-value batch whenever free time is available.
---

# Project Pixels: Pending Work Queues (By Type & Criticality)

Use this skill whenever the user asks *"what's pending?"*, *"what should we tackle next?"*, or when `pixels-deep-sweep` / `pixels-anomaly-triage` discovers new issues to queue for later review.

Always follow [`AGENTS.md`](../../AGENTS.md): **never mutate `D:\RClone - Active` without explicit user approval**, and keep `Family\` untouched unless explicitly requested.

---

## Queue Index (Ordered by Criticality)

| Priority | Queue File | Scope & Focus | Refresh Command |
| :--- | :--- | :--- | :--- |
| **CRITICAL / HIGH** | [`queues/critical_integrity.md`](queues/critical_integrity.md) | E1 `>30d` drift, E3 impossible travel, E5 3-way conflicts, QuickTime atom splits | `python d:\Projects\Pixels\engine\run.py` |
| **HIGH / MEDIUM** | [`queues/nodate_coverage.md`](queues/nodate_coverage.md) | 5-Level 100% EXIF Date Coverage (`Personal\` `2,329` `no_date` files) | `python d:\Projects\Pixels\scripts\nodate_campaign.py --scope Personal` |
| **MEDIUM** | [`queues/organize_clusters.md`](queues/organize_clusters.md) | `Personal\Organize\` date clusters (`1,517` files, `28` clusters `>= 8` files) | `python d:\Projects\Pixels\scripts\cluster_report.py` |
| **MEDIUM** | [`queues/visual_duplicates.md`](queues/visual_duplicates.md) | Visually identical image/video pairs (friend originals vs. WhatsApp/re-encodes) | `python d:\Projects\Pixels\scripts\find_visual_dupes.py --dhash` |
| **LOW** | [`queues/screenshots_and_crops.md`](queues/screenshots_and_crops.md) | Out-of-place `Screenshot_*` files (inform user, strip tag & offer crop if kept) | `anomaly report *.csv` (`E6 Low`) |
| **LOW** | [`queues/devices_and_renames.md`](queues/devices_and_renames.md) | Unassigned/unknown phones in `devices.json` & turn-by-turn messy export renames | `python d:\Projects\Pixels\scripts\device_scanner.py` |

---

## How to Use These Queues

1. **Pick One Batch**: Present the top `[ ]` item(s) from the chosen queue with a contact sheet (`scripts/contact_sheet.py`) when visual verification helps.
2. **Execute Only After Approval**: Present Source → Dest, SHA-256 pre-hashes (`scripts/hasher.py`), and exact `.ps1` commands in an IDE Markdown Artifact first.
3. **Update Queue State**: Mark completed items `[x]` with the date/outcome and update counts on the next refresh.
4. **Historical Dossier**: Prior cross-examination logs are archived in [`references/library_wide_cross_examination_dossier.md`](references/library_wide_cross_examination_dossier.md).
