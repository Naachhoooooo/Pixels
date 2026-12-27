import threading
import time
import socket
import secrets
import logging
from pathlib import Path
from flask import Flask, render_template

logger = logging.getLogger(__name__)

_APP_DIR = Path(__file__).parent


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


LOCAL_IP = get_local_ip()


def _read_env_value(key):
    env_path = _APP_DIR / '.env'
    if env_path.exists():
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line.startswith(f'{key}='):
                    return line.split('=', 1)[1].strip().strip("'\"")
    return None


def _get_or_create_secret_key():
    """Read SECRET_KEY from .env, or generate and persist one."""
    existing = _read_env_value('SECRET_KEY')
    if existing:
        return existing
    key = secrets.token_hex(32)
    env_path = _APP_DIR / '.env'
    with open(env_path, 'a', encoding='utf-8') as f:
        f.write(f"SECRET_KEY={key}\n")
    return key


def _cache_cleanup_worker(cache_dir):
    """Periodic cache cleanup — prunes only temp files and >24h video transcodes, preserving shared .jpg thumbnails."""
    while True:
        try:
            if cache_dir.exists():
                now = time.time()
                for f in cache_dir.iterdir():
                    if not f.is_file():
                        continue
                    try:
                        lname = f.name.lower()
                        if '.tmp.' in lname or (lname.endswith('.mp4') and now - f.stat().st_mtime > 86400):
                            f.unlink()
                    except OSError:
                        pass
        except Exception as e:
            logger.warning("Cache cleanup error: %s", e)
        time.sleep(300)


def create_app():
    app = Flask(__name__,
                template_folder=str(_APP_DIR / 'templates'),
                static_folder=str(_APP_DIR / 'static'))

    app.config['SECRET_KEY'] = _get_or_create_secret_key()
    app.config['PERMANENT_SESSION_LIFETIME'] = 86400 * 30
    app.config['PORT'] = int(_read_env_value('PORT') or 5000)

    from auth import auth_bp
    from api import api_bp
    from media import media_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(media_bp)

    from flask import request

    @app.route('/')
    def index():
        is_local = request.remote_addr in ('127.0.0.1', '::1', '::ffff:127.0.0.1')
        return render_template('index.html',
                               is_local=is_local,
                               local_ip=LOCAL_IP,
                               port=app.config['PORT'])

    from thumbnailer import CACHE_DIR
    cleanup_thread = threading.Thread(
        target=_cache_cleanup_worker, args=(CACHE_DIR,), daemon=True
    )
    cleanup_thread.start()

    return app
