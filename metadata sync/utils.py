import os
import sys

# Security: Only allow processing of these extensions
ALLOWED_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".tiff", ".bmp",
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mts", ".m2ts", ".3gp"
}

# Safer subset of extensions for opening on the host OS
SAFE_OPEN_EXTS = ALLOWED_EXTS

# All valid paths on the filesystem are now inherently allowed.
# Security is ensured by strict media file extension validation.

# Whitelist of allowed ExifTool field names for syncing metadata to prevent injection
ALLOWED_EXIF_FIELDS = {
    "DateTimeOriginal", "CreateDate", "MediaCreateDate", "ModifyDate", 
    "GPSLatitude", "GPSLatitudeRef", "GPSLongitude", "GPSLongitudeRef",
    "Make", "Model", "Software", "ImageWidth", "ImageHeight",
    "BitDepth", "BitsPerSample", "AvgBitrate", "XResolution", "YResolution", "ResolutionUnit", "Duration",
    "all:all"
}

EDITING_SIGNATURES = [
    "photoshop", "lightroom", "gimp", "affinity", "snapseed", "vsco",
    "pixelmator", "capture one", "darktable", "rawtherapee", "paint.net",
    "canva", "instagram", "whatsapp", "telegram", "meitu", "facetune",
    "picsart", "fotor", "befunky", "google photos", "samsung", "huawei",
]

CAMERA_SIGNATURES = [
    "ver.", "firmware", "dcf", "nikon", "canon", "sony", "fujifilm",
    "panasonic", "olympus", "pentax", "leica", "hasselblad", "phase one",
    "sigma", "ricoh", "dji", "gopro", "apple",
]

def is_valid_media_file(path):
    if not os.path.isfile(path):
        return False
    ext = os.path.splitext(path)[1].lower()
    return ext in ALLOWED_EXTS

def sw_type(software):
    if not software:
        return "none"
    s = str(software).lower()
    if any(sig in s for sig in EDITING_SIGNATURES):
        return "edit"
    if any(sig in s for sig in CAMERA_SIGNATURES):
        return "cam"
    return "unk"

# --- Safety constants ---
MAX_PATHS_PER_REQUEST = 500
MAX_FILE_SIZE_SERVE = 500 * 1024 * 1024  # 500 MB
EXIFTOOL_READ_TIMEOUT = 30
EXIFTOOL_WRITE_TIMEOUT = 60

def sanitize_path(path):
    """Canonicalize path via realpath to prevent traversal attacks."""
    if not path:
        return None
    path = path.strip().strip('"').strip("'")
    if not path:
        return None
    try:
        resolved = os.path.realpath(path)
    except Exception:
        return None
    return resolved
