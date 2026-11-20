import sys
import logging
from pathlib import Path

_APP_DIR = Path(__file__).parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from __init__ import create_app, LOCAL_IP

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(name)s] %(levelname)s: %(message)s'
)

app = create_app()

if __name__ == '__main__':
    port = app.config.get('PORT', 5000)

    print(f"\n=========================================")
    print(f"  Folderizer Web Server")
    print(f"=========================================")
    print(f"  Local Access:   http://localhost:{port}")
    print(f"  Network Access: http://{LOCAL_IP}:{port}")
    print(f"=========================================\n")

    import webbrowser
    from threading import Timer
    Timer(1.0, lambda: webbrowser.open(f"http://localhost:{port}")).start()

    from waitress import serve
    serve(app, host='0.0.0.0', port=port, threads=8)
