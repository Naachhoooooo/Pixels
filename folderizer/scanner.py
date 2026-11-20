import os
import logging
from pathlib import Path
from PIL import Image
import exifread

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.heic', '.webp', '.gif', '.bmp', '.tiff',
    '.mp4', '.mov', '.mkv', '.avi', '.wmv', '.m4v', '.webm'
}


def _get_system_drives():
    """Auto-detect available drives on Windows, or return ['/'] on Unix."""
    if os.name == 'nt':
        drives = []
        for letter in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
            drive_path = f"{letter}:\\"
            if os.path.exists(drive_path):
                drives.append(drive_path)
        return drives if drives else ['C:\\']
    return ['/']


def list_directories(path_str):
    try:
        if not path_str:
            if os.name == 'nt':
                drives = _get_system_drives()
                return {
                    "current_path": "",
                    "parent_path": None,
                    "directories": drives,
                    "is_root": True
                }
            path = Path('/')
        else:
            path = Path(path_str).resolve()

        if not path.exists() or not path.is_dir():
            return {"error": "Invalid directory", "path": str(path)}

        dirs = []
        for p in path.iterdir():
            if p.is_dir() and not p.name.startswith('.') and not p.name.startswith('$'):
                try:
                    os.listdir(p)
                    dirs.append(p.name)
                except (PermissionError, OSError):
                    pass

        parent = path.parent
        # At drive root (e.g. C:\), parent == path; go to drive picker
        if parent == path:
            parent_path = "" if os.name == 'nt' else None
        else:
            parent_path = str(parent)

        return {
            "current_path": str(path),
            "parent_path": parent_path,
            "directories": sorted(dirs)
        }
    except Exception as e:
        logger.error("list_directories error: %s", e)
        return {"error": str(e), "path": path_str}


def get_media_files(directory):
    path = Path(directory)
    if not path.exists() or not path.is_dir():
        return []

    files = []
    try:
        for p in path.iterdir():
            if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS:
                files.append(p.name)
    except Exception as e:
        logger.error("get_media_files error: %s", e)

    return sorted(files)


def _convert_to_degrees(value):
    try:
        def to_float(v):
            if hasattr(v, 'num') and hasattr(v, 'den'):
                return float(v.num) / float(v.den) if v.den != 0 else float(v.num)
            return float(v)
        d = to_float(value.values[0])
        m = to_float(value.values[1])
        s = to_float(value.values[2])
        return d + (m / 60.0) + (s / 3600.0)
    except Exception:
        return 0.0


IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.heic', '.webp', '.gif', '.bmp', '.tiff'}


def extract_metadata(file_path):
    path = Path(file_path)
    if not path.exists():
        return None

    meta = {
        "name": path.name,
        "type": "image" if path.suffix.lower() in IMAGE_EXTS else "video",
        "sizeBytes": path.stat().st_size,
        "exifDate": None,
        "exifTime": None,
        "resolution": None,
        "hasLocation": False,
        "device": None
    }

    if meta["type"] == "image":
        try:
            with Image.open(path) as img:
                meta["resolution"] = {"width": img.width, "height": img.height}
                exif = img.getexif()
                if exif:
                    date_str = exif.get(36867) or exif.get(306)
                    if date_str and isinstance(date_str, str):
                        parts = date_str.split(' ')
                        if len(parts) >= 2:
                            meta["exifDate"] = parts[0].replace(':', '-')
                            meta["exifTime"] = parts[1]
        except Exception as e:
            logger.debug("PIL metadata error for %s: %s", path.name, e)

        try:
            with open(path, 'rb') as f:
                tags = exifread.process_file(f, details=False)
                if 'GPS GPSLatitude' in tags and 'GPS GPSLongitude' in tags:
                    try:
                        lat = _convert_to_degrees(tags['GPS GPSLatitude'])
                        lat_ref = tags.get('GPS GPSLatitudeRef', None)
                        if lat_ref and lat_ref.values and lat_ref.values[0] != 'N':
                            lat = -lat

                        lon = _convert_to_degrees(tags['GPS GPSLongitude'])
                        lon_ref = tags.get('GPS GPSLongitudeRef', None)
                        if lon_ref and lon_ref.values and lon_ref.values[0] != 'E':
                            lon = -lon

                        if lat != 0.0 or lon != 0.0:
                            meta["hasLocation"] = True
                            meta["location"] = {"lat": lat, "lon": lon}
                    except Exception:
                        pass

                if not meta["exifDate"] and 'EXIF DateTimeOriginal' in tags:
                    date_str = str(tags['EXIF DateTimeOriginal'])
                    parts = date_str.split(' ')
                    if len(parts) >= 2:
                        meta["exifDate"] = parts[0].replace(':', '-')
                        meta["exifTime"] = parts[1]

                if 'Image Make' in tags or 'Image Model' in tags:
                    make = str(tags.get('Image Make', '')).strip()
                    model = str(tags.get('Image Model', '')).strip()
                    if make and model and make not in model:
                        meta["device"] = f"{make} {model}"
                    elif model:
                        meta["device"] = model
                    elif make:
                        meta["device"] = make
        except Exception as e:
            logger.debug("exifread error for %s: %s", path.name, e)

    elif meta["type"] == "video":
        import subprocess, json, re
        try:
            cmd = [
                'ffprobe', '-v', 'quiet', '-print_format', 'json',
                '-show_format', '-show_streams', str(path)
            ]
            kwargs = {}
            if os.name == 'nt':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            result = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, check=True, **kwargs
            )
            data = json.loads(result.stdout)

            for stream in data.get('streams', []):
                if stream.get('codec_type') == 'video':
                    width = stream.get('width')
                    height = stream.get('height')
                    stream_tags = stream.get('tags', {})
                    if 'rotate' in stream_tags:
                        try:
                            rot = int(stream_tags['rotate'])
                            if rot in (90, 270):
                                width, height = height, width
                        except (ValueError, TypeError):
                            pass
                    if width and height:
                        meta["resolution"] = {"width": width, "height": height}
                    break

            format_tags = data.get('format', {}).get('tags', {})
            creation_time = format_tags.get('creation_time')
            if creation_time:
                parts = creation_time.split('T')
                if len(parts) >= 2:
                    meta["exifDate"] = parts[0]
                    meta["exifTime"] = parts[1].split('.')[0]

            loc = (format_tags.get('location')
                   or format_tags.get('location-eng')
                   or format_tags.get('com.apple.quicktime.location.ISO6709'))
            if loc:
                match = re.search(r'([+-]\d+\.?\d*)([+-]\d+\.?\d*)', str(loc))
                if match:
                    lat = float(match.group(1))
                    lon = float(match.group(2))
                    if lat != 0.0 or lon != 0.0:
                        meta["hasLocation"] = True
                        meta["location"] = {"lat": lat, "lon": lon}

            make = str(format_tags.get('com.apple.quicktime.make')
                       or format_tags.get('com.android.manufacturer') or '').strip()
            model = str(format_tags.get('com.apple.quicktime.model')
                        or format_tags.get('com.android.model') or '').strip()
            if make and model and make not in model:
                meta["device"] = f"{make} {model}"
            elif model:
                meta["device"] = model
            elif make:
                meta["device"] = make
        except Exception as e:
            logger.debug("Video metadata error for %s: %s", path.name, e)

    return meta
