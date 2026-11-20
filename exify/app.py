"""
╔══════════════════════════════════════════════════════════════════╗
║   EXIFY                                                         ║
║   Native Windows Application powered by PyWebView               ║
║                                                                  ║
║   Provides a premium interactive UI for:                         ║
║     • Folder EXIF Verification                                   ║
║     • Single-file EXIF Reading & Writing                         ║
║     • EXIF Date Synchronization between files                    ║
╚══════════════════════════════════════════════════════════════════╝
"""

import os
import sys
import json
import threading
import webview

# Ensure the editor directory is on sys.path for sibling imports
if getattr(sys, 'frozen', False):
    # If the application is run as a bundle, the PyInstaller bootloader
    # extends the sys module by a flag frozen=True and sets the app 
    # path into variable _MEIPASS'.
    SCRIPT_DIR = sys._MEIPASS
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import exif_writer
import exif_syncer
import folder_exif_verify
import contact_sheet


class ExifEditorAPI:
    """
    Python API exposed to the JavaScript frontend via pywebview.api.
    Every public method here becomes callable as window.pywebview.api.<method>().
    All methods return JSON-serializable dicts for the frontend to consume.
    """

    # ── Health Check ────────────────────────────────────────────────────────

    def check_exiftool(self) -> dict:
        return exif_writer.check_exiftool()

    # ── Folder Verification ──────────────────────────────────────────────────

    def verify_folder(self, folder_path: str) -> dict:
        return folder_exif_verify.verify_folder(folder_path)

    def verify_manifest(self, folder_path: str) -> dict:
        try:
            import sys
            import os
            engine_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'engine'))
            if engine_dir not in sys.path:
                sys.path.insert(0, engine_dir)
            import folder_verification
            
            manifest_path = os.path.join(folder_path, "manifest.json")
            if not os.path.exists(manifest_path):
                return {"error": "manifest.json not found in this folder"}
                
            # Run fast verification against manifest
            tracker = folder_verification.ManifestTracker(manifest_path)
            # The backend script normally generates HTML, but we just need a success code here
            # Or we can just call run_verification to regenerate the html report
            out_html = os.path.join(folder_path, "verification_report.html")
            folder_verification.run_verification(folder_path, manifest_path, out_html)
            
            return {"message": "Verified against manifest.json successfully"}
        except Exception as e:
            return {"error": str(e)}

    # ── EXIF Read / Write ────────────────────────────────────────────────────

    def read_exif(self, filepath: str) -> dict:
        return exif_writer.read_exif(filepath)

    def write_exif(self, filepath: str, date_str: str) -> dict:
        return exif_writer.write_exif(filepath, date_str)

    def rename_from_exif(self, filepath: str, preserve_tags: bool = False) -> dict:
        return exif_writer.rename_from_exif(filepath, preserve_tags)
        
    def parse_date_from_filename(self, filepath: str) -> dict:
        return exif_writer.parse_date_from_filename(filepath)

    # ── EXIF Sync ────────────────────────────────────────────────────────────

    def sync_exif(self, source: str, target: str) -> dict:
        return exif_syncer.sync_exif(source, target)

    # ── AI Tools ─────────────────────────────────────────────────────────────

    def create_contact_sheet(
        self,
        folder_path: str,
        exif_data: list = None,
        filter_date: str = None,
        start_time: str = None,
        end_time: str = None,
        outliers_only: bool = False
    ) -> dict:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                contact_sheet.create_contact_sheet,
                folder_path,
                exif_data or [],
                filter_date,
                start_time,
                end_time,
                outliers_only
            )
            return future.result()

    def clean_exports(self) -> dict:
        """Deletes all files in the exports directory."""
        import sys
        if getattr(sys, 'frozen', False):
            app_root = os.path.dirname(sys.executable)
        else:
            app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        exports_dir = os.path.join(app_root, "exports")
        contact_sheet.clean_exports_folder(exports_dir)
        return {"ok": True, "message": "Exports folder cleaned successfully"}

    def get_thumbnail_b64(self, filepath: str) -> str:
        """Returns a base64 encoded thumbnail for the UI."""
        import base64
        import io
        thumb = contact_sheet.get_thumbnail(filepath, size=(200, 200))
        if thumb:
            buf = io.BytesIO()
            thumb.save(buf, format='JPEG', quality=75)
            return base64.b64encode(buf.getvalue()).decode('utf-8')
        return ""

    def open_in_browser(self, url: str):
        import webbrowser
        webbrowser.open(url)
        
    def open_file(self, filepath: str):
        """Opens a local file in the default Windows viewer."""
        import os
        try:
            os.startfile(filepath)
        except Exception:
            pass

    def test_random_folder(self) -> str:
        """Returns a random folder containing a moderate amount of media files."""
        import os
        import random
        base_dir = r"D:\RClone - Active\Personal"
        best_fallback = ""
        try:
            subdirs = [os.path.join(base_dir, d) for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]
            for _ in range(50):
                if not subdirs: break
                chosen_dir = random.choice(subdirs)
                try:
                    subsubdirs = [os.path.join(chosen_dir, d) for d in os.listdir(chosen_dir) if os.path.isdir(os.path.join(chosen_dir, d))]
                    if subsubdirs:
                        chosen_dir = random.choice(subsubdirs)
                    files = [f for f in os.listdir(chosen_dir) if os.path.isfile(os.path.join(chosen_dir, f))]
                    media_files = [f for f in files if f.lower().endswith(('.jpg', '.jpeg', '.png', '.mp4', '.mov', '.heic', '.webp'))]
                    count = len(media_files)
                    if 10 <= count <= 50:
                        return chosen_dir
                    elif count > 0:
                        best_fallback = chosen_dir
                except PermissionError:
                    continue
        except Exception:
            pass
        return best_fallback


def main():
    api = ExifEditorAPI()

    html_path = os.path.join(SCRIPT_DIR, "index.html")

    webview.create_window(
        title="Exify",
        url=html_path,
        js_api=api,
        width=1100,
        height=750,
        min_size=(900, 600),
        background_color="#000000",
        text_select=True,
    )

    try:
        webview.start(debug=False, http_server=True)
    finally:
        if hasattr(exif_writer, "cleanup_et"):
            try:
                exif_writer.cleanup_et()
            except Exception:
                pass

if __name__ == "__main__":
    main()

