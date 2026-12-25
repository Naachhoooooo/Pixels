# Visually Identical Images & Videos Queue

**Priority:** `MEDIUM`  
**Scope:** `D:\RClone - Active\Personal\` (never `Family\` unless explicitly approved; `exclude_folders.json` skipped).  
**Refresh:** `python d:\Projects\Pixels\scripts\find_visual_dupes.py --folder "Personal" --dhash`

---

## Active Checklist

- [ ] Run `find_visual_dupes.py --folder "Personal\VVIET 2022 - 2025" --dhash` to surface same-second original + WhatsApp/Snapchat re-encode pairs.
- [ ] Run `find_visual_dupes.py --folder "Personal\Organize" --dhash` to catch duplicate copies before moving into dated albums.
- [ ] Generate side-by-side comparison contact sheets (`scripts/contact_sheet.py --files ...`) for any flagged pairs before proposing quarantine.
