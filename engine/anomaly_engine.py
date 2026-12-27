#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔------------------------------------------------------------------╗
║   MEMORY ANOMALY DETECTOR  v4.0                                 ║
║                                                                  ║
║   Enterprise-grade anomaly detector for media metadata scans.    ║
║   Uses pandas vectorization and the Strategy Pattern.            ║
║                                                                  ║
║   Engines:                                                       ║
║     E1  Temporal        — file date outside folder window       ║
║     E2  Filename+Burst  — filename date ≠ EXIF date, bursts    ║
║     E3  Geolocation     — DBSCAN outliers, impossible travel    ║
║     E4  Folder Structure — thin/deep/wrong-type/date-overlap   ║
║     E5  Metadata Integrity — 3-way conflict, re-export stamp   ║
║     E6  Sequence & Gap  — catch-all folders, format anomalies  ║
║                                                                  ║
║   Requirements:                                                  ║
║     • Python 3.10+                                               ║
║     • pandas, numpy, python-dateutil, scikit-learn              ║
╚------------------------------------------------------------------╝
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import math
import re
import sys
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from dateutil import parser as dparser

pd.set_option("mode.chained_assignment", None)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

from rich.console import Console
from rich.progress import Progress, BarColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

console = Console()
VERSION = "4.0"
log = logging.getLogger("anomaly")

# Severity ranking for final sort
SEV_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}
DATE_COLUMNS = ["DateTimeOriginal", "CreateDate", "MediaCreateDate", "GPSDateStamp"]

# ----------------------------------------------------------------
#   CONFIG & DATACLASSES
# ----------------------------------------------------------------

@dataclass
class DetectorConfig:
    gap_hours: float = 4.0
    temporal_high_days: int = 30
    temporal_medium_days: int = 2
    burst_conflict_high_days: int = 60
    burst_conflict_medium_days: int = 2
    burst_count_threshold: int = 8
    geo_eps_km: float = 100.0
    geo_impossible_speed_kmh: float = 900.0
    geo_min_dist_km: float = 10.0
    folder_thin_zscore: float = -1.5
    folder_deep_depth: int = 4
    folder_overlap_days: int = 7
    integrity_batch_count: int = 5
    seq_catchall_days: int = 180
    seq_catchall_gaps: int = 3
    seq_catchall_gap_days: int = 14


@dataclass
class AnomalyRecord:
    engine_id: str
    severity: str
    filepath: str
    related_filepaths: str
    folder: str
    description: str
    evidence_expected: str
    evidence_actual: str
    security_parallel: str
    remediation_command: str
    id: str = field(default_factory=str)  # Set explicitly after construction via stable_anomaly_id()

    def __post_init__(self):
        # Derive a stable, deterministic ID from the immutable identity of the anomaly.
        # This ensures the same finding gets the same ID across all pipeline runs,
        # enabling cross-run state persistence (e.g. false positive suppression).
        if not self.id:
            identity = self.filepath or self.folder
            key = f"{self.engine_id}|{identity}|{self.description}"
            self.id = hashlib.sha1(key.encode("utf-8", errors="replace")).hexdigest()[:12]

    def to_dict(self) -> dict[str, str]:
        rem = self.remediation_command
        if self.severity == "high" and self.filepath:
            hash_cmd = f'Get-FileHash -LiteralPath "{self.filepath}" -Algorithm SHA256'
            if rem:
                new_cmds = []
                for c in rem.split('|||'):
                    c = c.strip()
                    if c.startswith('['):
                        idx = c.find(']')
                        if idx != -1:
                            new_cmds.append(f'{c[:idx+1]} {hash_cmd} ; {c[idx+1:].strip()}')
                            continue
                    new_cmds.append(f'{hash_cmd} ; {c}')
                rem = "|||".join(new_cmds)
            else:
                rem = hash_cmd
                
        return {
            "id": self.id,
            "engine_id": self.engine_id,
            "severity": self.severity,
            "filepath": self.filepath,
            "related_filepaths": self.related_filepaths,
            "folder": self.folder,
            "description": self.description,
            "evidence_expected": self.evidence_expected,
            "evidence_actual": self.evidence_actual,
            "security_parallel": self.security_parallel,
            "remediation_command": rem
        }


class AnomalyEngine(ABC):
    def __init__(self, config: DetectorConfig):
        self.config = config

    @abstractmethod
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        pass


# ----------------------------------------------------------------
#   PARSING HELPERS
# ----------------------------------------------------------------

FNAME_PATTERNS = [
    re.compile(r"PXL_(\d{8})_(\d{6})"),
    re.compile(r"IMG_(\d{8})_(\d{6})"),
    re.compile(r"VID_(\d{8})_(\d{6})"),
    re.compile(r"DSC_(\d{8})_(\d{6})"),
    re.compile(r"^(\d{8})_(\d{6})"),
    re.compile(r"IMG-(\d{8})-WA"),
    re.compile(r"VID-(\d{8})-WA"),
    re.compile(r"VIDEO-(\d{4})-(\d{2})-(\d{2})"),
    re.compile(r"^(\d{4})-(\d{2})-(\d{2})_[0-9A-Fa-f-]{8,}"),
]

SCREENSHOT_PAT = re.compile(
    r"(?i)^(?:screenshot|screen[\s_-]?recording|screen[\s_-]?shot"
    r"|screenrecord|capture)", re.IGNORECASE
)

CATCHALL_WHITELIST = re.compile(
    r"(?i)camera[\s_-]?roll|all[\s_-]?photos?|my[\s_-]?photos?"
    r"|gallery|pictures?|images?|media|dcim"
)

def extract_folder_window(folder_leaf: str) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    folder_leaf = str(folder_leaf)
    if re.search(r"(?i)data|upload|backup|takeout|export|dump", folder_leaf):
        return None, None
        
    # 1. Multi-year range: "2020 - 2022", "2025 - 2026"
    m_year_range = re.search(r"\b(20\d{2})\s*-\s*(20\d{2})\b", folder_leaf)
    if m_year_range:
        y1, y2 = int(m_year_range.group(1)), int(m_year_range.group(2))
        return pd.Timestamp(y1, 1, 1), pd.Timestamp(y2, 12, 31, 23, 59, 59)

    # 2. Multi-day range with one month/year: "9 - 10 Oct 2024", "4 5 6 July 2024", "1 - 2 Feb 2026"
    m_days_range = re.search(r"\b(\d{1,2})(?:\s*[,-]\s*|\s+(?:\d{1,2}\s+)*)(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2}|\d{2})\b", folder_leaf)
    if m_days_range:
        d_start, d_end, month, year = m_days_range.groups()
        if len(year) == 2: year = "20" + year
        try:
            start_date = dparser.parse(f"{d_start} {month} {year}", fuzzy=False)
            end_date = dparser.parse(f"{d_end} {month} {year}", fuzzy=False)
            return start_date - pd.Timedelta(days=1), end_date + pd.Timedelta(days=1, hours=23, minutes=59, seconds=59)
        except (ValueError, OverflowError):
            pass

    # 3. Standard single date with month name: "29 March 2021", "8 Sept 22"
    m_date = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2}|\d{2})\b", folder_leaf)
    if m_date:
        d, m, y = m_date.groups()
        if len(y) == 2: y = "20" + y
        try:
            date_obj = dparser.parse(f"{d} {m} {y}", fuzzy=False)
            return date_obj - pd.Timedelta(days=1), date_obj + pd.Timedelta(days=1, hours=23, minutes=59, seconds=59)
        except (ValueError, OverflowError):
            pass

    # 4a. ISO numerical dates: "2024-05-18", "2024.05.18", "2024/05/18"
    m_iso_date = re.search(r"\b((?:19|20)\d{2})[\./-](\d{1,2})[\./-](\d{1,2})\b", folder_leaf)
    if m_iso_date:
        y, m, d = m_iso_date.groups()
        try:
            date_obj = pd.Timestamp(year=int(y), month=int(m), day=int(d))
            return date_obj - pd.Timedelta(days=1), date_obj + pd.Timedelta(days=1, hours=23, minutes=59, seconds=59)
        except ValueError:
            pass

    # 4b. Standard numerical dates: "12.04.2026"
    m_num_date = re.search(r"\b(\d{1,2})[\./-](\d{1,2})[\./-](\d{2,4})\b", folder_leaf)
    if m_num_date:
        try:
            date_obj = dparser.parse(m_num_date.group(0), dayfirst=True, fuzzy=False)
            return date_obj - pd.Timedelta(days=1), date_obj + pd.Timedelta(days=1, hours=23, minutes=59, seconds=59)
        except (ValueError, OverflowError):
            pass

    # 5. Single year: "2023", "2025" (Isolated 4-digit number starting with 201x or 202x)
    m_year = re.search(r"\b(201\d|202\d)\b", folder_leaf)
    if m_year:
        y = int(m_year.group(1))
        return pd.Timestamp(y, 1, 1), pd.Timestamp(y, 12, 31, 23, 59, 59)

    return None, None

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ----------------------------------------------------------------
#   DATA LOADING
# ----------------------------------------------------------------

def load_places(places_file: str | None = None) -> list[dict]:
    """Load named geofence anchors from places.json."""
    if places_file is None:
        default_places = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "places.json")
        if os.path.exists(default_places):
            places_file = default_places

    if not places_file or not os.path.exists(places_file):
        return []

    try:
        with open(places_file, "r", encoding="utf-8") as f:
            raw = json.load(f).get("places", [])
        places = []
        for entry in raw:
            if not isinstance(entry, dict) or "name" not in entry or "lat" not in entry or "lon" not in entry:
                continue
            places.append({
                "id": str(entry.get("id") or entry["name"]).strip(),
                "name": str(entry["name"]).strip(),
                "lat": float(entry["lat"]),
                "lon": float(entry["lon"]),
                "radius_km": float(entry.get("radius_km", 2.0)),
                "tags": [str(t).lower() for t in entry.get("tags", [])],
                "aliases": [str(a).lower() for a in entry.get("aliases", [])],
            })
        if places:
            log.info("  Loaded %d geofence place(s) from %s", len(places), os.path.basename(places_file))
        return places
    except Exception as e:
        log.warning("Could not load places.json: %s", e)
        return []


def resolve_place(lat: float, lon: float, places: list[dict]) -> dict | None:
    """Return the closest matching place whose geofence radius contains (lat, lon)."""
    if not places or pd.isna(lat) or pd.isna(lon):
        return None
    best = None
    best_dist = float("inf")
    for p in places:
        dist = haversine_km(lat, lon, p["lat"], p["lon"])
        if dist <= p["radius_km"] and dist < best_dist:
            best = p
            best_dist = dist
    return best


def _parse_exif_dates(series: pd.Series) -> pd.Series:
    """Parse EXIF/QuickTime timestamps preserving timezone offsets and filtering <1980 sentinels."""
    s = (
        series.astype(str)
        .str.strip()
        .str.replace(r"^(\d{4}):(\d{2}):(\d{2})", r"\1-\2-\3", regex=True)
    )
    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    non_empty = s.str.len() >= 8
    if not non_empty.any():
        return parsed

    local_tz = datetime.now().astimezone().tzinfo
    tz_mask = non_empty & s.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True, na=False)
    naive_mask = non_empty & ~tz_mask

    if naive_mask.any():
        parsed.loc[naive_mask] = pd.to_datetime(s[naive_mask], format="mixed", errors="coerce")
    if tz_mask.any():
        tz_dt = pd.to_datetime(s[tz_mask], format="mixed", utc=True, errors="coerce")
        valid_tz = tz_dt.notna()
        if valid_tz.any():
            parsed.loc[tz_dt[valid_tz].index] = tz_dt[valid_tz].dt.tz_convert(local_tz).dt.tz_localize(None)

    valid_year = (parsed.dt.year >= 1980) & (parsed.dt.year <= 2100)
    return parsed.where(valid_year, pd.NaT)


def _matches_folder_rule(folder_path: str, rule_path: str) -> bool:
    """Match a folder path against an intended.json rule path on segment boundaries."""
    norm_f = str(folder_path).replace("\\", "/").strip("/").lower()
    norm_r = str(rule_path).replace("\\", "/").strip("/").lower()
    return bool(norm_r) and (norm_f == norm_r or norm_f.endswith("/" + norm_r))


def _matches_folder_prefix(folder_path: str, prefix_path: str) -> bool:
    """Case-insensitive subtree prefix check on folder boundaries for exclude_folders.json."""
    norm_f = str(folder_path).replace("\\", "/").rstrip("/").lower()
    norm_p = str(prefix_path).replace("\\", "/").rstrip("/").lower()
    return bool(norm_p) and (norm_f == norm_p or norm_f.startswith(norm_p + "/"))


def load_data(path: str, intended_file: str | None = None, places_file: str | None = None) -> pd.DataFrame:
    log.debug("Loading %s …", path)
    df = pd.read_csv(path, dtype=str).fillna("")

    # Load intended.json if present
    if intended_file is None:
        default_intended = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "intended.json")
        if os.path.exists(default_intended):
            intended_file = default_intended

    intended_rules = {}
    if intended_file and os.path.exists(intended_file):
        try:
            with open(intended_file, "r", encoding="utf-8") as f:
                intended_rules = json.load(f).get("folders", {})
            if intended_rules:
                log.info("  Loaded %d folder intent rule(s) from %s", len(intended_rules), os.path.basename(intended_file))
        except Exception as e:
            log.warning("Could not load intended.json: %s", e)

    for col in ["folder", "category", "extension", "status"]:
        if col in df.columns:
            df[col] = df[col].astype("category")

    dt_series = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    for col in DATE_COLUMNS:
        if col not in df.columns:
            continue
        parsed = _parse_exif_dates(df[col])
        mask = dt_series.isna() & parsed.notna()
        dt_series[mask] = parsed[mask]
    df["dt"] = dt_series

    pat1 = r"(?:PXL|IMG|VID|DSC|_|^)_?((?:19|20)\d{6})_(\d{6})"
    pat2 = r"(?:IMG|VID)-((?:19|20)\d{6})-WA"
    pat3 = r"(?:VIDEO|^)-?((?:19|20)\d{2})-(\d{2})-(\d{2})(?:_[0-9A-Fa-f-]{8,})?"
    
    ex1 = df["filename"].str.extract(pat1)
    ex2 = df["filename"].str.extract(pat2)
    ex3 = df["filename"].str.extract(pat3)
    
    fname_date = pd.Series(pd.NaT, index=df.index)
    has_time = pd.Series(False, index=df.index)
    
    mask1 = ex1[0].notna()
    if mask1.any():
        fname_date[mask1] = pd.to_datetime(ex1.loc[mask1, 0] + " " + ex1.loc[mask1, 1], format="%Y%m%d %H%M%S", errors="coerce")
        has_time[mask1] = True
        
    mask2 = ex2[0].notna() & fname_date.isna()
    if mask2.any():
        fname_date[mask2] = pd.to_datetime(ex2.loc[mask2, 0], format="%Y%m%d", errors="coerce")
        
    mask3 = ex3[0].notna() & fname_date.isna()
    if mask3.any():
        fname_date[mask3] = pd.to_datetime(ex3.loc[mask3, 0] + ex3.loc[mask3, 1] + ex3.loc[mask3, 2], format="%Y%m%d", errors="coerce")
        
    valid_year = (fname_date.dt.year >= 1970) & (fname_date.dt.year <= 2100)
    df["fname_date"] = fname_date.where(valid_year, pd.NaT)
    df["fname_has_time"] = has_time & valid_year

    df["folder_leaf"] = df["folder"].astype(str).str.replace("\\", "/", regex=False).apply(lambda x: x.split("/")[-1])
    
    unique_folders = pd.Series(df["folder"].astype(str).unique())
    folder_win_map = {}
    for fpath in unique_folders:
        leaf = fpath.replace("\\", "/").rstrip("/").split("/")[-1]
        start_w, end_w = extract_folder_window(leaf)
        
        # Apply intended.json overrides if matching rule exists
        for rule_path, rule in intended_rules.items():
            if _matches_folder_rule(fpath, rule_path):
                r_type = rule.get("type")
                if rule.get("start") and rule.get("end"):
                    start_w = pd.to_datetime(rule["start"])
                    end_raw = str(rule["end"]).strip()
                    end_w = pd.to_datetime(end_raw)
                    if len(end_raw) == 10:
                        end_w = end_w + pd.Timedelta(hours=23, minutes=59, seconds=59)
                elif r_type in ("overnight_event", "multi_day_trip", "multi_day_event") and rule.get("extend_to"):
                    ext_raw = str(rule["extend_to"]).strip()
                    ext_dt = pd.to_datetime(ext_raw)
                    if len(ext_raw) == 10:
                        ext_dt = ext_dt + pd.Timedelta(hours=23, minutes=59, seconds=59)
                    end_w = max(end_w, ext_dt) if end_w is not None else ext_dt
                break
        folder_win_map[fpath] = (start_w, end_w)
    
    win = df["folder"].astype(str).map(folder_win_map)
    df["folder_start"] = pd.to_datetime([w[0] if w and w[0] is not None else pd.NaT for w in win], errors="coerce")
    df["folder_end"] = pd.to_datetime([w[1] if w and w[1] is not None else pd.NaT for w in win], errors="coerce")

    burst_folders = set()
    for rule_path, rule in intended_rules.items():
        if rule.get("allow_bursts"):
            burst_folders.add(rule_path.replace("\\", "/").rstrip("/").lower())
    df.attrs["burst_folders"] = burst_folders
    df.attrs["places"] = load_places(places_file)

    df["depth"] = df["folder"].astype(str).str.replace("\\", "/", regex=False).str.count("/")

    if "GPSPosition" in df.columns:
        gps = df["GPSPosition"].str.split(",", n=1, expand=True)
        if gps.shape[1] == 2:
            df["lat"] = pd.to_numeric(gps[0], errors="coerce")
            df["lon"] = pd.to_numeric(gps[1], errors="coerce")
        else:
            df["lat"] = None
            df["lon"] = None
    else:
        df["lat"] = None
        df["lon"] = None

    log.info("  Loaded %s files across %s folders", f"{len(df):,}", f"{df['folder'].nunique():,}")
    return df


# ----------------------------------------------------------------
#   ENGINES
# ----------------------------------------------------------------

def find_matching_event_folder(file_dt, current_folder, dated_folders_df):
    """Search for the best existing folder whose date window encompasses file_dt.
    Prioritizes specific tight events (<=14 days) and folders sharing the closest
    parent path in the directory hierarchy.
    """
    if dated_folders_df is None or len(dated_folders_df) == 0 or pd.isna(file_dt):
        return None
        
    cands = dated_folders_df[
        (dated_folders_df["folder_start"] <= file_dt) & 
        (file_dt <= dated_folders_df["folder_end"]) & 
        (dated_folders_df["folder"] != current_folder)
    ]
    if len(cands) == 0:
        return None
        
    curr_parts = str(current_folder).replace("\\", "/").lower().split("/")
    scored = []
    for _, c_row in cands.iterrows():
        c_parts = str(c_row["folder"]).replace("\\", "/").lower().split("/")
        depth = 0
        for p1, p2 in zip(curr_parts, c_parts):
            if p1 == p2:
                depth += 1
            else:
                break
        dur = float(c_row["duration_days"])
        is_tight = 1 if dur <= 14.0 else 0
        is_month = 1 if dur <= 35.0 else 0
        scored.append((is_tight, is_month, depth, -dur, c_row))
        
    scored.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)
    return scored[0][4]


class TemporalEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        dated = df[df["folder_start"].notna() & df["dt"].notna()]
        if len(dated) == 0:
            return out
            
        before_h = (dated["folder_start"] - dated["dt"]).dt.total_seconds() / 3600.0
        after_h = (dated["dt"] - dated["folder_end"]).dt.total_seconds() / 3600.0
        offset_h = np.maximum(before_h, after_h)
        anomalies = dated[offset_h > 0]
        
        # Build index of all dated folders for destination matching
        unique_f = df[["folder", "folder_leaf", "folder_start", "folder_end"]].drop_duplicates(subset=["folder"])
        dated_f = unique_f[unique_f["folder_start"].notna() & unique_f["folder_end"].notna()].copy()
        if len(dated_f) > 0:
            dated_f["duration_days"] = (dated_f["folder_end"] - dated_f["folder_start"]).dt.total_seconds() / 86400.0
        else:
            dated_f["duration_days"] = 0.0
        
        for idx, row in anomalies.iterrows():
            off_d = int(offset_h.loc[idx] / 24.0) + 1
            sev = "high" if off_d > self.config.temporal_high_days else ("medium" if off_d > self.config.temporal_medium_days else "low")
            
            expt = f"Date between {row['folder_start'].date()} and {row['folder_end'].date()}"
            inf_date = row['folder_start'].strftime('%Y:%m:%d 12:00:00')
            is_vid = str(row["filepath"]).lower().endswith(('.mp4', '.mov', '.m4v', '.3gp'))
            qt_flag = ' -api QuickTimeUTC=1' if is_vid else ''
            vid_extra = f' "-Track*Date={inf_date}" "-Media*Date={inf_date}"' if is_vid else ''
            
            best_match = find_matching_event_folder(row["dt"], str(row["folder"]), dated_f)
            if best_match is not None:
                target_leaf = str(best_match["folder_leaf"])
                target_folder = str(best_match["folder"]).rstrip("\\")
                act = f"EXIF date is {row['dt'].date()} ({off_d} days outside window) [Match: {target_leaf}]"
                desc = f"File EXIF date ({row['dt'].date()}) falls outside folder, but matches existing folder '{target_leaf}'."
                opt_a = f"[Option A: Move to matching folder '{target_leaf}'] Move-Item -LiteralPath \"{row['filepath']}\" -Destination \"{target_folder}\\\""
                opt_b = f"[Option B: Rewrite EXIF to match current folder] exiftool{qt_flag} \"-AllDates={inf_date}\"{vid_extra} \"{row['filepath']}\""
                rem = f"{opt_a}|||{opt_b}"
            else:
                act = f"EXIF date is {row['dt'].date()} ({off_d} days outside window)"
                desc = f"File EXIF date falls outside the date range implied by its folder name."
                rem = f'exiftool{qt_flag} "-AllDates={inf_date}\"{vid_extra} \"{row["filepath"]}"'
            
            out.append(AnomalyRecord(
                engine_id="E1 Temporal Drift",
                severity=sev,
                filepath=str(row["filepath"]),
                related_filepaths="",
                folder=str(row["folder"]),
                description=desc,
                evidence_expected=expt,
                evidence_actual=act,
                security_parallel="Timeline forensics — building a super-timeline and hunting outliers",
                remediation_command=rem
            ))
        return out

class FilenameBurstEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        have = df[df["fname_date"].notna() & df["dt"].notna()]
        have = have[have["dt"].dt.year >= 1990]
        if len(have) > 0:
            delta_hours = (have["dt"] - have["fname_date"]).dt.total_seconds() / 3600.0
            conflicts = have[delta_hours.abs() >= 24.0 * self.config.burst_conflict_medium_days]
            
            for idx, r in conflicts.iterrows():
                d_days = int(delta_hours.loc[idx] / 24.0)
                sev = "high" if abs(d_days) > self.config.burst_conflict_high_days else "medium"
                
                ext = str(r["filepath"]).lower().split('.')[-1]
                date_tag = "QuickTime:CreateDate" if ext in ['mp4', 'mov', 'avi', 'mkv', 'hevc', 'webm'] else "DateTimeOriginal"
                
                is_vid = str(r["filepath"]).lower().endswith(('.mp4', '.mov', '.m4v', '.3gp'))
                qt_flag = ' -api QuickTimeUTC=1' if is_vid else ''
                vid_extra = ' "-Track*Date<filename" "-Media*Date<filename"' if is_vid else ''
                rem_cmd = f'[Option A: Rename from EXIF] exiftool{qt_flag} "-FileName<{date_tag}" -d "%Y%m%d_%H%M%S%%-c.%%e" "{r["filepath"]}"|||[Option B: Rewrite EXIF from filename] exiftool{qt_flag} "-AllDates<filename"{vid_extra} "{r["filepath"]}"'

                out.append(AnomalyRecord(
                    engine_id="E2 Filename/EXIF Burst",
                    severity=sev,
                    filepath=str(r["filepath"]),
                    related_filepaths="",
                    folder=str(r["folder"]),
                    description="Filename-implied date conflicts with embedded EXIF date.",
                    evidence_expected=f"EXIF matching filename date ({r['fname_date'].date()})",
                    evidence_actual=f"EXIF claims {r['dt'].date()} ({d_days:+d}d difference)",
                    security_parallel="Metadata tampering / provenance checks — re-encoded or re-shared evidence",
                    remediation_command=rem_cmd
                ))

        burst_folders = df.attrs.get("burst_folders", set())
        bursty = df[df["fname_has_time"] & df["dt"].notna()]
        bursty = bursty[bursty["dt"].dt.year >= 1990]
        if len(bursty) > 0:
            grp = bursty.groupby(["folder", bursty["dt"]], observed=True, sort=True)
            for (folder, ts), group_df in grp:
                norm_f = str(folder).replace("\\", "/").rstrip("/").lower()
                if any(_matches_folder_rule(folder, bf) for bf in burst_folders):
                    continue
                if len(group_df) >= self.config.burst_count_threshold:
                    fpaths = sorted(group_df["filepath"].astype(str).tolist(), key=lambda s: s.lower())
                    primary = fpaths[0]
                    related = ";".join(fpaths[1:])
                    
                    out.append(AnomalyRecord(
                        engine_id="E2 Filename/EXIF Burst",
                        severity="info",
                        filepath=str(primary),
                        related_filepaths=related,
                        folder=str(folder),
                        description=f"Multiple files share the exact same timestamp, suggesting a continuous-shooting burst.",
                        evidence_expected="Unique timestamps per photo",
                        evidence_actual=f"{len(group_df)} files share {ts}",
                        security_parallel="Metadata tampering / provenance checks — re-encoded or re-shared evidence",
                        remediation_command=""
                    ))
        return out


class GeolocationEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        gps_df = df[df["lat"].notna() & df["lon"].notna()].copy()
        gps_df = gps_df[(gps_df["lat"] != 0.0) | (gps_df["lon"] != 0.0)]
        if len(gps_df) == 0:
            return out

        eps_rad = self.config.geo_eps_km / 6371.0

        places = df.attrs.get("places", [])

        try:
            from sklearn.cluster import DBSCAN
            for folder, g in gps_df.groupby("folder", observed=True, sort=True):
                if len(g) < 2:
                    continue
                g = g.sort_values("filepath", kind="mergesort")
                coords_rad = np.radians(g[["lat", "lon"]].values.astype(float))
                db = DBSCAN(eps=eps_rad, min_samples=2, metric="haversine")
                labels = db.fit_predict(coords_rad)

                if len(set(labels)) <= 1:
                    continue

                label_counts = defaultdict(int)
                for lbl in labels:
                    label_counts[lbl] += 1

                valid_labels = {k: v for k, v in label_counts.items() if k != -1}
                if not valid_labels:
                    continue
                majority_label = max(valid_labels.keys(), key=lambda k: (valid_labels[k], -k))
                maj_rows = g[labels == majority_label]
                maj_place = resolve_place(float(maj_rows["lat"].median()), float(maj_rows["lon"].median()), places)
                maj_label_suffix = f" ({maj_place['name']})" if maj_place else ""

                for lbl, (_, r) in zip(labels, g.iterrows()):
                    dt_val = r.get("dt")
                    dt_str = dt_val.strftime("%Y-%m-%d %H:%M:%S") if (pd.notna(dt_val) and hasattr(dt_val, "strftime")) else ""
                    time_suffix = f" on {dt_str}" if dt_str else ""
                    pt_place = resolve_place(float(r["lat"]), float(r["lon"]), places)
                    place_suffix = f" [{pt_place['name']}]" if pt_place else ""

                    if lbl == -1:
                        desc = (
                            f"GPS point is isolated and far from any location cluster (matches known place '{pt_place['name']}')."
                            if pt_place else
                            "GPS point is isolated and far from any location cluster."
                        )
                        out.append(AnomalyRecord(
                            engine_id="E3 Geolocation",
                            severity="high",
                            filepath=str(r["filepath"]),
                            related_filepaths="",
                            folder=str(r["folder"]),
                            description=desc,
                            evidence_expected=f"Coordinates within {self.config.geo_eps_km}km of other media{maj_label_suffix}",
                            evidence_actual=f"GPS noise point ({r['lat']:.4f}, {r['lon']:.4f}){place_suffix}{time_suffix}",
                            security_parallel="Impossible-travel detection in identity/UEBA security",
                            remediation_command=f'exiftool -gps:all= "{r["filepath"]}"'
                        ))
                    elif lbl != majority_label:
                        out.append(AnomalyRecord(
                            engine_id="E3 Geolocation",
                            severity="medium",
                            filepath=str(r["filepath"]),
                            related_filepaths="",
                            folder=str(r["folder"]),
                            description="GPS point belongs to a minority location cluster.",
                            evidence_expected=f"Consistent location across folder{maj_label_suffix}",
                            evidence_actual=f"Minority cluster ({r['lat']:.4f}, {r['lon']:.4f}){place_suffix}{time_suffix}",
                            security_parallel="Impossible-travel detection in identity/UEBA security",
                            remediation_command=f'exiftool -gps:all= "{r["filepath"]}"'
                        ))
        except ImportError:
            log.warning("scikit-learn not installed — skipping DBSCAN clustering")

        gps_dated = gps_df[gps_df["dt"].notna()]
        for folder, g in gps_dated.groupby("folder", observed=True, sort=True):
            if len(g) < 2:
                continue
            g = g.sort_values(["dt", "filepath"], kind="mergesort")
            lats = g["lat"].values.astype(float)
            lons = g["lon"].values.astype(float)
            dts = g["dt"].values
            fpaths = g["filepath"].values
            fnames = g["filename"].values

            for i in range(1, len(g)):
                dist = haversine_km(lats[i - 1], lons[i - 1], lats[i], lons[i])
                if dist < self.config.geo_min_dist_km:
                    continue
                dt1 = pd.Timestamp(dts[i - 1])
                dt2 = pd.Timestamp(dts[i])
                delta_h = (dt2 - dt1).total_seconds() / 3600.0
                if delta_h <= 0:
                    continue
                speed = dist / delta_h
                if speed > self.config.geo_impossible_speed_kmh:
                    dt1_str = dt1.strftime("%Y-%m-%d %H:%M:%S")
                    dt2_str = dt2.strftime("%Y-%m-%d %H:%M:%S")
                    p1 = resolve_place(lats[i - 1], lons[i - 1], places)
                    p2 = resolve_place(lats[i], lons[i], places)
                    p1_tag = f" [{p1['name']}]" if p1 else ""
                    p2_tag = f" [{p2['name']}]" if p2 else ""
                    out.append(AnomalyRecord(
                        engine_id="E3 Geolocation",
                        severity="high",
                        filepath=str(fpaths[i]),
                        related_filepaths=str(fpaths[i-1]),
                        folder=str(folder),
                        description="Physically impossible travel between two consecutive timestamps.",
                        evidence_expected=f"Travel speed < {self.config.geo_impossible_speed_kmh} km/h",
                        evidence_actual=f"{dist:.0f}km in {delta_h:.1f}h ({speed:.0f} km/h) from {fnames[i-1]}{p1_tag} ({dt1_str}) to{p2_tag} ({dt2_str})",
                        security_parallel="Impossible-travel detection in identity/UEBA security",
                        remediation_command=f'exiftool -gps:all= "{fpaths[i]}"'
                    ))
        return out


class StructureEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        counts = df.groupby("folder", observed=True).size()
        counts = counts[counts > 0]
        
        if len(counts) > 2 and counts.std() > 0:
            logc = np.log1p(counts)
            z = (logc - logc.mean()) / logc.std()
            for folder, zval in z[z < self.config.folder_thin_zscore].items():
                out.append(AnomalyRecord(
                    engine_id="E4 Folder Structure",
                    severity="low",
                    filepath="",
                    related_filepaths="",
                    folder=str(folder),
                    description="Near-empty folder indicating possible fragmentation.",
                    evidence_expected="Average folder density",
                    evidence_actual=f"Only {counts[folder]} files (log-z={zval:.2f})",
                    security_parallel="Data-source hygiene — de-duplicating overlapping log sources",
                    remediation_command=""
                ))

        deep = df[df["depth"] > self.config.folder_deep_depth]
        for folder, g in deep.groupby("folder", observed=True):
            if len(g) == 1:
                out.append(AnomalyRecord(
                    engine_id="E4 Folder Structure",
                    severity="low",
                    filepath=str(g.iloc[0]["filepath"]),
                    related_filepaths="",
                    folder=str(folder),
                    description="Single-file leaf at unusually deep nesting.",
                    evidence_expected="Proper grouping",
                    evidence_actual="Isolated file in deep structure",
                    security_parallel="Data-source hygiene — de-duplicating overlapping log sources",
                    remediation_command=""
                ))

        non_media = df[~df["category"].isin(["image", "video", "audio"])]
        for _, r in non_media.iterrows():
            sibling_cats = df[df["folder"] == r["folder"]]["category"].value_counts()
            media_count = sibling_cats.get("image", 0) + sibling_cats.get("video", 0)
            if media_count > 5:
                doc_sub = os.path.join(str(r["folder"]), "Documents")
                rem_cmd = f'[Option A: Move to Documents subfolder] New-Item -ItemType Directory -Force -Path "{doc_sub}" ; Move-Item -LiteralPath "{r["filepath"]}" -Destination "{doc_sub}\\"'
                out.append(AnomalyRecord(
                    engine_id="E4 Folder Structure",
                    severity="medium",
                    filepath=str(r["filepath"]),
                    related_filepaths="",
                    folder=str(r["folder"]),
                    description="Mixed content types in a single folder.",
                    evidence_expected="Media only",
                    evidence_actual=f"{r['category']} mixed into {media_count} media files",
                    security_parallel="Data-source hygiene — de-duplicating overlapping log sources",
                    remediation_command=rem_cmd
                ))

        dated = df[df["dt"].notna()]
        folder_ranges = dated.groupby("folder", observed=True)["dt"].agg(["min", "max"]).dropna()
        folder_ranges = folder_ranges[folder_ranges["min"] != folder_ranges["max"]]
        
        if len(folder_ranges) > 1:
            folders = folder_ranges.index.tolist()
            parent_groups = defaultdict(list)
            for f in folders:
                parent = str(f).replace("\\", "/").rsplit("/", 1)[0]
                parent_groups[parent].append(f)

            for parent in sorted(parent_groups):
                siblings = sorted(parent_groups[parent], key=lambda s: str(s).lower())
                if len(siblings) < 2 or len(siblings) > 10:
                    continue
                    
                for i in range(len(siblings)):
                    for j in range(i + 1, len(siblings)):
                        f1, f2 = siblings[i], siblings[j]
                        r1 = folder_ranges.loc[f1]
                        r2 = folder_ranges.loc[f2]
                        overlap_start = max(r1["min"], r2["min"])
                        overlap_end = min(r1["max"], r2["max"])
                        if overlap_start < overlap_end:
                            overlap_days = (overlap_end - overlap_start).days
                            if overlap_days > self.config.folder_overlap_days:
                                leaf1 = str(f1).replace("\\", "/").split("/")[-1]
                                leaf2 = str(f2).replace("\\", "/").split("/")[-1]
                                
                                f1_files = dated[(dated["folder"] == f1) & (dated["dt"] >= overlap_start) & (dated["dt"] <= overlap_end)].sort_values(["dt", "filepath"], kind="mergesort")
                                f2_files = dated[(dated["folder"] == f2) & (dated["dt"] >= overlap_start) & (dated["dt"] <= overlap_end)].sort_values(["dt", "filepath"], kind="mergesort")
                                
                                primary = ""
                                related = []
                                if not f1_files.empty:
                                    primary = str(f1_files.iloc[0]["filepath"])
                                if not f2_files.empty:
                                    related.append(str(f2_files.iloc[0]["filepath"]))
                                
                                out.append(AnomalyRecord(
                                    engine_id="E4 Folder Structure",
                                    severity="medium",
                                    filepath=primary,
                                    related_filepaths=";".join(related),
                                    folder=parent,
                                    description="Overlapping folder date-windows.",
                                    evidence_expected="Disjoint chronological folders",
                                    evidence_actual=f"'{leaf1}' and '{leaf2}' overlap by {overlap_days}d ({overlap_start.date()} to {overlap_end.date()})",
                                    security_parallel="Data-source hygiene — de-duplicating overlapping log sources",
                                    remediation_command=""
                                ))
        return out


class IntegrityEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        rows = df[df["dt"].notna()].copy()
        rows = rows[rows["dt"].dt.year >= 1990]
        
        fname_conflict = pd.Series(False, index=rows.index)
        has_fname = rows["fname_date"].notna()
        fname_conflict[has_fname] = (rows.loc[has_fname, "dt"].dt.normalize() - rows.loc[has_fname, "fname_date"]).dt.days.abs() >= 2
        
        folder_conflict = pd.Series(False, index=rows.index)
        has_folder = rows["folder_start"].notna()
        folder_start_tol = rows.loc[has_folder, "folder_start"] - pd.Timedelta(days=1)
        folder_end_tol = rows.loc[has_folder, "folder_end"] + pd.Timedelta(days=1)
        folder_conflict[has_folder] = (rows.loc[has_folder, "dt"] < folder_start_tol) | (rows.loc[has_folder, "dt"] > folder_end_tol)
        
        score = fname_conflict.astype(int) + folder_conflict.astype(int)
        mask = (score >= 1) & has_fname & has_folder
        anomalies = rows[mask]
        
        for idx, r in anomalies.iterrows():
            s = score.loc[idx]
            sev = "high" if s == 2 else "low"
            details = []
            if fname_conflict.loc[idx]: 
                details.append(f"file ({r['fname_date'].date()})")
            if folder_conflict.loc[idx]: 
                details.append(f"folder ({r['folder_start'].date()} to {r['folder_end'].date()})")
            
            is_vid = str(r["filepath"]).lower().endswith(('.mp4', '.mov', '.m4v', '.3gp'))
            qt_flag = ' -api QuickTimeUTC=1' if is_vid else ''
            vid_extra = ' "-Track*Date<filename" "-Media*Date<filename"' if is_vid else ''
            
            if s == 2:
                desc = "Filename, folder, and EXIF each imply a different date."
                rem_cmd = f'exiftool{qt_flag} "-AllDates<filename"{vid_extra} "{r["filepath"]}"'
            elif folder_conflict.loc[idx]:
                desc = "File date aligns with EXIF, but was placed in the wrong chronological folder."
                rem_cmd = ""
            else:
                desc = "Filename implies a different date than EXIF and Folder."
                date_tag = "CreateDate" if str(r["filepath"]).lower().endswith(('.mp4', '.mov', '.m4v', '.3gp')) else "DateTimeOriginal"
                rem_cmd = f'exiftool{qt_flag} "-FileName<{date_tag}" -d "%Y%m%d_%H%M%S%%-c.%%e" "{r["filepath"]}"'

            out.append(AnomalyRecord(
                engine_id="E5 Metadata Integrity",
                severity=sev,
                filepath=str(r["filepath"]),
                related_filepaths="",
                folder=str(r["folder"]),
                description=desc,
                evidence_expected="Consistent date across filename, folder, and EXIF",
                evidence_actual=f"EXIF is {r['dt'].date()} vs {' & '.join(details)}",
                security_parallel="File Integrity Monitoring (FIM) — hash-drift-style detection",
                remediation_command=rem_cmd
            ))
        
        burst_folders = df.attrs.get("burst_folders", set())
        grp = rows.groupby(["folder", "dt"], observed=True, sort=True)
        for (folder, ts), group_df in grp:
            norm_f = str(folder).replace("\\", "/").rstrip("/").lower()
            if any(norm_f.endswith(bf) or bf in norm_f for bf in burst_folders):
                continue
            if len(group_df) >= self.config.integrity_batch_count:
                fpaths = sorted(group_df["filepath"].astype(str).tolist(), key=lambda s: s.lower())
                primary = fpaths[0]
                related = ";".join(fpaths[1:])
                out.append(AnomalyRecord(
                    engine_id="E5 Metadata Integrity",
                    severity="medium",
                    filepath=str(primary),
                    related_filepaths=related,
                    folder=str(folder),
                    description="Suspiciously exact timestamp shared by multiple files (batch-export fingerprint).",
                    evidence_expected="Organic timestamp distribution",
                    evidence_actual=f"{len(group_df)} files share exact timestamp {ts}",
                    security_parallel="File Integrity Monitoring (FIM) — hash-drift-style detection",
                    remediation_command=""
                ))
        return out


class SequenceEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        dated = df[df["dt"].notna()]
        
        for folder, g in dated.groupby("folder", observed=True):
            if len(g) < 5:
                continue
            folder_leaf = str(folder).replace("\\", "/").split("/")[-1]
            if CATCHALL_WHITELIST.search(folder_leaf):
                continue
            g = g.sort_values("dt")
            span_days = (g["dt"].max() - g["dt"].min()).days
            gaps_h = g["dt"].diff().dt.total_seconds().dropna() / 3600.0
            big_gaps = int((gaps_h > 24 * self.config.seq_catchall_gap_days).sum())
            if span_days > self.config.seq_catchall_days and big_gaps >= self.config.seq_catchall_gaps:
                diffs = g["dt"].diff().dt.total_seconds() / 3600.0
                gap_mask = diffs > 24 * self.config.seq_catchall_gap_days
                gap_indices = np.where(gap_mask)[0]
                
                gap_details = []
                related = []
                seen_related = set()
                
                for idx in gap_indices:
                    file_before = g.iloc[idx - 1]
                    file_after = g.iloc[idx]
                    gap_days = int(diffs.iloc[idx] / 24)
                    
                    gap_details.append(f"{gap_days}d gap ({file_before['dt'].date()} to {file_after['dt'].date()})")
                    for fp_val in (str(file_before["filepath"]), str(file_after["filepath"])):
                        if fp_val not in seen_related:
                            seen_related.add(fp_val)
                            related.append(fp_val)
                
                related_list = related
                primary_file = related_list[0] if related_list else ""
                related_str = ";".join(related_list[1:])
                
                details_str = ", ".join(gap_details[:2])
                if len(gap_details) > 2:
                    details_str += "..."
                
                out.append(AnomalyRecord(
                    engine_id="E6 Sequence Break",
                    severity="medium",
                    filepath=primary_file,
                    related_filepaths=related_str,
                    folder=str(folder),
                    description="Chronological gaps within a folder suggesting a generic catch-all rather than one event.",
                    evidence_expected="Continuous timeframe for an event",
                    evidence_actual=f"{len(g)} files span {span_days}d with {big_gaps} gaps [{details_str}]",
                    security_parallel="Timeline continuity gaps — incident-reconstruction gap-hunting",
                    remediation_command=""
                ))

        for folder, g in df.groupby("folder", observed=True, sort=True):
            if "screenshot" in str(folder).lower() or "screenrecord" in str(folder).lower():
                continue
                
            camera_count = g["filename"].str.match(r"^(?:PXL_|IMG_|VID_|DSC_)\d{8}_\d{6}", na=False).sum()
            if camera_count < 5:
                continue
            screenshots = g[g["filename"].apply(lambda fn: bool(SCREENSHOT_PAT.match(str(fn))))].sort_values("filepath", kind="mergesort")
            for _, r in screenshots.iterrows():
                out.append(AnomalyRecord(
                    engine_id="E6 Sequence Break",
                    severity="low",
                    filepath=str(r["filepath"]),
                    related_filepaths="",
                    folder=str(r["folder"]),
                    description="Screenshot or screen recording mixed into a camera roll sequence.",
                    evidence_expected="Camera media only",
                    evidence_actual="Screenshot detected",
                    security_parallel="Timeline continuity gaps — incident-reconstruction gap-hunting",
                    remediation_command=""
                ))
        return out



class ScatteredDatesEngine(AnomalyEngine):
    def run(self, df: pd.DataFrame) -> list[AnomalyRecord]:
        out = []
        generic_folders = {
            "PG", "College", "Hangouts", "Snapchat", "iPhone Camera Uploads", 
            "Others", "Screenshots", "My 2nd Year Room", "My 3rd Year Room", 
            "Sonu 1st Year Room", "Sonu 3rd Year Room", "My Hometown", 
            "Family Photos", "Family Others", "Whatsapp Media", "Other Stuff", 
            "Back Gate", "Cheppu Room", "Around Hashir", "Around Hashim", 
            "Hidden", "Google Takeout", "Family Others 2", "pic", "Indoor"
        }
        
        # Use regex to extract date from filename, fallback to EXIF dt
        date_keys = df['filename'].astype(str).str.extract(r"(20[12]\d[01]\d[0123]\d)", expand=False)
        date_keys = date_keys.fillna(df['dt'].dt.strftime("%Y%m%d"))
        
        temp_df = df.copy()
        temp_df['date_key'] = date_keys
        
        for date_key, group in temp_df.dropna(subset=['date_key']).groupby('date_key', sort=True):
            group = group.sort_values("filepath", kind="mergesort")
            folders = group['folder'].unique()
            if len(folders) > 1 and len(group) >= 3:
                best_folder = None
                max_non_generic_count = -1
                
                counts = group['folder'].value_counts()
                for folder_path, count in sorted(counts.items(), key=lambda kv: (-int(kv[1]), str(kv[0]).lower())):
                    d_name = os.path.basename(str(folder_path))
                    is_generic = d_name in generic_folders
                    if not is_generic:
                        if count > max_non_generic_count:
                            max_non_generic_count = count
                            best_folder = str(folder_path)
                
                try:
                    parsed_date = pd.to_datetime(date_key, format="%Y%m%d").strftime("%d %b %Y")
                except:
                    parsed_date = str(date_key)
                
                cmds = []
                dest_dir = best_folder if best_folder else f"D:\\RClone - Active\\Event {parsed_date}"
                if not best_folder:
                    cmds.append(f'New-Item -ItemType Directory -Force -Path "{dest_dir}"')
                
                for f in group['filepath']:
                    f_dir = os.path.dirname(str(f))
                    if f_dir != dest_dir:
                        cmds.append(f'Move-Item -LiteralPath "{f}" -Destination "{dest_dir}\\"')
                
                full_cmd = " ||| ".join(cmds)
                
                rec_text = f"Recommend moving files to {os.path.basename(dest_dir)}"
                if not best_folder:
                    rec_text = f"Recommend creating new folder Event {parsed_date} and consolidating"
                
                out.append(AnomalyRecord(
                    engine_id="E7 Scattered Dates",
                    severity="medium",
                    filepath=str(group.iloc[0]['filepath']),
                    related_filepaths=";".join(group['filepath'].astype(str).tolist()[1:20]),
                    folder=str(group.iloc[0]['folder']),
                    description=f"Files from {parsed_date} are scattered across {len(folders)} folders. {rec_text}",
                    evidence_expected="Files from the same event should be contained in a single directory.",
                    evidence_actual=f"{len(group)} files across {len(folders)} folders",
                    security_parallel="Forensic artifact scattering — tracking related indicators dispersed across systems.",
                    remediation_command=full_cmd
                ))
        return out

# ----------------------------------------------------------------
#   ORCHESTRATION

# ----------------------------------------------------------------

def run_analysis(args: argparse.Namespace):
    t0 = time.time()
    df = load_data(args.input, getattr(args, "intended", None), getattr(args, "places", None))
    
    exclude_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "excluded.json")
    if os.path.exists(exclude_path):
        try:
            with open(exclude_path, 'r', encoding='utf-8') as f:
                excludes = json.load(f)
            if isinstance(excludes, list) and len(excludes) > 0:
                before_len = len(df)
                exclude_mask = df["folder"].astype(str).apply(
                    lambda x: any(_matches_folder_prefix(x, ex) for ex in excludes)
                ).astype(bool)
                df = df[~exclude_mask]
                skipped = before_len - len(df)
                if skipped > 0:
                    log.info(f"  Excluded {skipped} files matching {len(excludes)} folders from excluded.json")
        except Exception as e:
            log.warning(f"  Failed to load excluded.json: {e}")
            
    config = DetectorConfig(gap_hours=args.gap_hours)

    engines = [
        ("E1 Temporal", TemporalEngine(config)),
        ("E2 Filename + Burst", FilenameBurstEngine(config)),
        ("E3 Geolocation", GeolocationEngine(config)),
        ("E4 Folder Structure", StructureEngine(config)),
        ("E5 Metadata Integrity", IntegrityEngine(config)),
        ("E6 Sequence & Gap", SequenceEngine(config)),
        ("E7 Scattered Dates", ScatteredDatesEngine(config)),
    ]

    all_results = []
    
    # Load known false-positive IDs from triage_state.json (if provided)
    # so they are suppressed from the output before the CSV is written.
    suppressed_ids: set[str] = set()
    if getattr(args, 'state_file', None) and args.state_file:
        try:
            with open(args.state_file, 'r', encoding='utf-8') as f:
                state = json.load(f)
            suppressed_ids = {
                k for k, v in state.get('decisions', {}).items()
                if v.get('status') == 'false-positive'
            }
            if suppressed_ids:
                log.info("  Suppressing %d known false positives from triage_state.json", len(suppressed_ids))
        except Exception as e:
            log.warning("  Could not load triage state file: %s", e)
    
    running_total = 0
    with Progress(
        TextColumn("[cyan]  {task.description}"),
        BarColumn(bar_width=35),
        TextColumn("[bold cyan]{task.completed}/{task.total} engines[/]"),
        TimeElapsedColumn(),
        console=console,
        transient=True
    ) as progress:
        task = progress.add_task("Evaluating detection engines...", total=len(engines))
        for i, (name, engine) in enumerate(engines, 1):
            progress.update(task, description=f"Evaluating [cyan]{name}[/]")
            results = engine.run(df)
            if suppressed_ids:
                results = [
                    r for r in results
                    if r.id not in suppressed_ids
                    and not (r.filepath and f"{r.engine_id}::{r.filepath}" in suppressed_ids)
                    and not (not r.filepath and r.folder and f"{r.engine_id}::{r.folder}" in suppressed_ids)
                ]
            engine_count = len(results)
            running_total += engine_count
            all_results.extend(results)
            console.print(f"  [dim]•[/] [cyan]{name}[/]: [bold yellow]{engine_count:,}[/] anomalies — total: [bold cyan]{running_total:,}[/]")
            progress.advance(task)

    out = pd.DataFrame([r.to_dict() for r in all_results])
    
    if len(out) > 0:
        out["sev_rank"] = out["severity"].map(SEV_RANK)
        out = out.sort_values(["sev_rank", "engine_id", "folder", "filepath", "id"], kind="mergesort").drop(columns=["sev_rank"])
    else:
        out = pd.DataFrame(columns=[
            "id", "engine_id", "severity", "filepath", "related_filepaths", 
            "folder", "description", "evidence_expected", "evidence_actual", 
            "security_parallel", "remediation_command"
        ])
        
    out.to_csv(args.output, index=False)

    console.print(f"  [bold green]✔ [/] Evaluated [cyan]{len(engines)}[/cyan] anomaly engines across [cyan]{len(df):,}[/cyan] files: [bold yellow]{len(out):,}[/] total anomalies identified in [dim]{time.time() - t0:.1f}s[/]")

    if len(out) > 0 and args.verbose:
        summary_table = Table(title="Anomaly Engine Breakdown", border_style="dim", show_header=True)
        summary_table.add_column("Engine / Dimension", style="cyan")
        summary_table.add_column("Count", justify="right", style="bold yellow")
        for engine_id in out["engine_id"].unique():
            c = len(out[out["engine_id"] == engine_id])
            summary_table.add_row(engine_id, f"{c:,}")
        console.print(summary_table)


# ----------------------------------------------------------------
#   CLI
# ----------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=f"Memory Anomaly Detector v{VERSION} — find anomalies in media metadata scan reports.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("input", help="Path to scan_full_*.csv from scan_media_metadata.py")
    p.add_argument("-o", "--output", default="anomaly_report.csv", help="Output anomaly report CSV (default: %(default)s)")
    p.add_argument("--gap-hours", type=float, default=4.0, help="Gap threshold in hours for Engine 6 (default: %(default)s)")
    p.add_argument("-v", "--verbose", action="store_true", help="Enable debug-level logging")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress informational messages")
    p.add_argument(
        "--state-file", default=None,
        help="Path to triage_state.json — anomalies marked false-positive will be suppressed from output"
    )
    p.add_argument(
        "--intended", default=None,
        help="Path to intended.json — declarative folder intent and event window overrides (default: auto-detected in script dir)"
    )
    p.add_argument(
        "--places", default=None,
        help="Path to places.json — named geofence anchors for E3 geolocation context (default: auto-detected in script dir)"
    )
    return p.parse_args()


def setup_logging(verbose: bool, quiet: bool):
    if verbose: level = logging.DEBUG
    elif quiet: level = logging.WARNING
    else: level = logging.INFO
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.setLevel(level)
    log.addHandler(handler)


def main():
    args = parse_args()
    setup_logging(args.verbose, args.quiet)
    try:
        run_analysis(args)
    except KeyboardInterrupt:
        print("\n  [Interrupted]")
        sys.exit(130)
    except FileNotFoundError as e:
        log.error("File not found: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
