# Critical & High-Severity Integrity Queue

**Priority:** `CRITICAL / HIGH`  
**Source:** Latest `reports/anomaly report *.csv` (`E1 High`, `E3 High`, `E2 High`, `E5 High`)  
**Rule:** Always verify with `scripts/inspect_folder.py` + `scripts/hasher.py` before proposing edits.

---

## Active Checklist

- [ ] **E1 High (`>30d` Temporal Drift):** Re-audit remaining `E1 High` items after latest `Personal\Organize\` moves (`run.py`).
- [ ] **E3 High (Impossible Travel / GPS Noise):** Separate stale transit GPS snaps (`false-positive` in `triage_state.json`) from genuine wrong-city outliers.
- [ ] **E5 High (3-Way Filename / EXIF / Folder Conflicts):** Cross-check camera sequence neighbors (`IMG_XXXX`) and burned-in visual clues (`pixels-visual-analysis`).
- [ ] **QuickTime Atom Splits (`.MOV` / `.MP4`):** Verify container `CreateDate` vs. Apple `CreationDate` using `-api QuickTimeUTC=1`.
