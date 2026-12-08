"""Application settings, read from environment variables or backend/.env."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv():
    env = BASE_DIR / '.env'
    if not env.exists():
        return
    for line in env.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v.split(' #')[0].strip())


_load_dotenv()

DB_BACKEND = os.getenv('DB_BACKEND', 'mysql').lower()
# when MySQL / MongoDB cannot be used, fall back to the offline copies instead of failing (set STRICT_BACKENDS=1 to disable)
STRICT_BACKENDS = os.getenv('STRICT_BACKENDS', '0') == '1'
MYSQL = dict(host=os.getenv('MYSQL_HOST', '127.0.0.1'), port=int(os.getenv('MYSQL_PORT', '3306')),
             user=os.getenv('MYSQL_USER', 'root'), password=os.getenv('MYSQL_PASSWORD', ''),
             database=os.getenv('MYSQL_DATABASE', 'ewastetrace'))
DATA_DIR = Path(os.getenv('DATA_DIR', BASE_DIR / 'data'))
SQLITE_PATH = Path(os.getenv('SQLITE_PATH', DATA_DIR / 'ewastetrace.db'))

DOC_BACKEND = os.getenv('DOC_BACKEND', 'mongo').lower()
MONGO_URI = os.getenv('MONGO_URI', 'mongodb://127.0.0.1:27017')
MONGO_DATABASE = os.getenv('MONGO_DATABASE', 'ewastetrace')
FILESTORE_PATH = Path(os.getenv('FILESTORE_PATH', DATA_DIR / 'evidence_store.json'))

JWT_SECRET = os.getenv('JWT_SECRET', 'dev-only-secret-change-me')
JWT_EXPIRE_MINUTES = int(os.getenv('JWT_EXPIRE_MINUTES', '480'))
CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173').split(',') if o.strip()]
MAX_UPLOAD_BYTES = int(float(os.getenv('MAX_UPLOAD_MB', '10')) * 1024 * 1024)
TESSERACT_CMD = os.getenv('TESSERACT_CMD', '')
MODEL_DIR = Path(os.getenv('MODEL_DIR', BASE_DIR / 'models'))

# verification tolerances (must match the seed generator)
QTY_TOLERANCE_PCT = 1.0
MASS_BALANCE_TOLERANCE_PCT = 2.0
LOCKOUT_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
