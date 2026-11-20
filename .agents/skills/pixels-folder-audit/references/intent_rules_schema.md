# Project Pixels: Intent Layer Specification (`engine/intended.json`)

The intent layer provides declarative configuration to codify human ground truth for event boundaries, multi-day road trips, overnight outings, and camera bursts.

When codified into `engine/intended.json`, both `anomaly_engine.py` and `inspect_dated_folders.py` respect these boundaries, suppressing false positive alerts without modifying original files unnecessarily.

---

## 1. File Location & JSON Structure

Location: `c:\Users\Nachoo\Downloads\pixels\engine\intended.json`

Root Schema:
```json
{
  "version": 1,
  "folders": {
    "<Folder/Relative/Path>": { ... rule properties ... }
  }
}
```

*Note*: Paths inside `folders` use forward slashes `/` and are relative to the library root (e.g. `Personal/VVIET 2022 - 2025/Banglore 9 - 10 Oct 2024`).

---

## 2. Rule Types & Definitions

### 1. `overnight_event`
- **When to Use**: A single event that began in the evening/night and extended past midnight into the early morning hours of the next calendar day.
- **Example**: A late-night bike ride, dinner party, or hostel hangout.
- **Properties**:
  - `type`: `"overnight_event"`
  - `extend_to`: `string` (Format: `"YYYY-MM-DD HH:MM:SS"`, typically `04:00:00` or `06:00:00`)
  - `reason`: `string` (Human-readable rationale)

```json
"Personal/VVIET 2022 - 2025/Overnight Hangout 27 April 2025": {
  "type": "overnight_event",
  "extend_to": "2025-04-28 04:00:00",
  "reason": "Sunday night hangout extending past midnight into Monday morning"
}
```

### 2. `multi_day_trip`
- **When to Use**: A continuous journey, vacation, or festival trip spanning 2 or more days where the travel or celebrations continue uninterrupted.
- **Example**: Bangalore road trip, Eid celebrations with friend visits across 3 days.
- **Properties**:
  - `type`: `"multi_day_trip"`
  - `extend_to`: `string` (Format: `"YYYY-MM-DD HH:MM:SS"`)
  - `reason`: `string`

```json
"Personal/VVIET 2022 - 2025/Banglore 9 - 10 Oct 2024": {
  "type": "multi_day_trip",
  "extend_to": "2024-10-12 04:00:00",
  "reason": "Bangalore trip departing 9 Oct 2:39 AM and returning Mysore 12 Oct 3:30 AM"
}
```

### 3. `extended_event`
- **When to Use**: An event with preceding preparation days, construction progress checks, or prolonged post-event recovery where the media belongs to the same conceptual album.
- **Example**: Checking new house construction progress before the housewarming function, or hospital recovery following a bike trip.
- **Properties**:
  - `type`: `"extended_event"`
  - `start`: `string` (Format: `"YYYY-MM-DD"`)
  - `end`: `string` (Format: `"YYYY-MM-DD"`)
  - `reason`: `string`

```json
"Family/Fais House Warming 26 Jan 2025": {
  "type": "extended_event",
  "start": "2025-01-05",
  "end": "2025-01-27",
  "reason": "Personal relative checkup on work progress on new house prior to housewarming"
}
```

### 4. `custom_window`
- **When to Use**: An album named after a topic, year, or non-calendar title whose contents belong to a specific discrete date window.
- **Example**: Outing to see the movie '2018' in May 2023.
- **Properties**:
  - `type`: `"custom_window"`
  - `start`: `string` (Format: `"YYYY-MM-DD"`)
  - `end`: `string` (Format: `"YYYY-MM-DD"`)
  - `reason`: `string`

```json
"Personal/Whoami/Cousins/Movies/2018": {
  "type": "custom_window",
  "start": "2023-05-18",
  "end": "2023-05-20",
  "reason": "Theater outing for Malayalam movie '2018' on May 19, 2023"
}
```

### 5. `event_bursts`
- **When to Use**: Folders where authentic high-speed camera bursts (Samsung `_CS`, Apple rapid shots) were intentionally captured, causing many files to share the exact second.
- **Properties**:
  - `type`: `"event_bursts"`
  - `allow_bursts`: `true`
  - `reason`: `string`

```json
"Personal/GHSSK 2019/10th Tour": {
  "type": "event_bursts",
  "allow_bursts": true,
  "reason": "School field trip with authentic camera bursts (_CS)"
}
```

