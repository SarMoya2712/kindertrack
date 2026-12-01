import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=False)
class Config:
    SECRET_KEY = os.getenv('SECRET_KEY')
    DATA_DIR = Path(os.getenv('DATA_DIR') or os.getenv('RAILWAY_VOLUME_MOUNT_PATH') or ROOT / 'instance')
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'hide_parameters': True,
        'connect_args': {'connect_timeout': 5}, 'pool_timeout': 10}
    TIMEZONE = 'Asia/Tashkent'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_REFRESH_EACH_REQUEST = False
    SESSION_COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'true').lower() == 'true'
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    MAX_FORM_MEMORY_SIZE = 128 * 1024
    MAX_FORM_PARTS = 128
    TRUSTED_HOSTS = [host.strip() for host in os.getenv('TRUSTED_HOSTS', '').split(',') if host.strip()] or None
    MAX_CONTENT_LENGTH = 102 * 1024 * 1024
