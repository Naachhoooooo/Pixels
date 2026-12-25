# Devices & Turn-by-Turn Renames Queue

**Priority:** `LOW`  
**Registry:** [`engine/devices.json`](../../../engine/devices.json)  
**Refresh:** `python d:\Projects\Pixels\scripts\device_scanner.py`

---

## Active Checklist

- [ ] **Unknown Devices (Checked Manually `25 Dec 2026`):** `iPhone 13 Pro` (`9` files in `Hangouts`), `iPhone 11 Pro` (`1` file in `Hangouts` — `2023-01-17 19:04` INOX lobby).
- [ ] **Turn-by-Turn Messy Export Renames:** Convert `PHOTO-YYYY-MM-DD-HH-MM-SS.*` / `VIDEO-YYYY-MM-DD-HH-MM-SS.*` and `YYYY-MM-DD_<UUID>-main.*` (`Snapchat-<31bit_crc32>.*`) **only when their date/folder is being processed** (keep `63DFDC03-...` AirDrop UUIDs untouched).
