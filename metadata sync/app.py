import os
import sys
import threading
import webbrowser
import logging
import pillow_heif
from flask import Flask

from exif_service import check_exiftool
from api_routes import api_bp

class CustomFormatter(logging.Formatter):
    grey = "\x1b[38;20m"
    blue = "\x1b[34;20m"
    yellow = "\x1b[33;20m"
    red = "\x1b[31;20m"
    reset = "\x1b[0m"
    fmt = "%(asctime)s | %(levelname)-7s | %(message)s"

    FORMATS = {
        logging.DEBUG: grey + fmt + reset,
        logging.INFO: blue + fmt + reset,
        logging.WARNING: yellow + fmt + reset,
        logging.ERROR: red + fmt + reset,
        logging.CRITICAL: red + "\x1b[1m" + fmt + reset
    }

    def format(self, record):
        log_fmt = self.FORMATS.get(record.levelno)
        formatter = logging.Formatter(log_fmt, datefmt="%H:%M:%S")
        return formatter.format(record)

logger = logging.getLogger()
logger.setLevel(logging.INFO)
ch = logging.StreamHandler()
ch.setFormatter(CustomFormatter())
# clear old handlers
logger.handlers = []
logger.addHandler(ch)

# Silence noisy Werkzeug request logs
logging.getLogger('werkzeug').setLevel(logging.ERROR)

pillow_heif.register_heif_opener()

if getattr(sys, 'frozen', False):
    app_root = sys._MEIPASS
else:
    app_root = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__, 
    static_folder=os.path.join(app_root, 'static'), 
    template_folder=os.path.join(app_root, 'templates')
)

# Register Blueprints
app.register_blueprint(api_bp)

@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store,no-cache,must-revalidate,max-age=0"
    response.headers["Pragma"]  = "no-cache"
    response.headers["Expires"] = "0"
    return response

import webview

if __name__ == "__main__":
    logger.info("Metadata Sync Started")
    if not check_exiftool():
        sys.exit(1)
        
    logger.info("Starting native window via PyWebView...")
    
    # Create the native window hosting the Flask app
    webview.create_window(
        title="Metadata Sync",
        url=app,
        width=1100,
        height=750,
        min_size=(900, 600),
        background_color="#000000",
        text_select=True,
    )
    
    # Start the webview (this blocks until the window is closed)
    webview.start(debug=False)
