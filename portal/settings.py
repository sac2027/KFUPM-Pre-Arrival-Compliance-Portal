"""
Django settings for the KFUPM Pre-Arrival Compliance Portal.

Everything that differs between a laptop and the live server comes from environment variables (or, for local
development, a git-ignored `.env` file next to manage.py; see `.env.example`). docs/HANDOVER.md lists them all.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal `.env` reader (KEY=VALUE lines, # comments). Real environment variables always win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / '.env')


def env(name: str, default: str = '') -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    return env(name, '1' if default else '0').strip().lower() in {'1', 'true', 'yes', 'on'}


def env_list(name: str, default: str = '') -> list[str]:
    return [p.strip() for p in env(name, default).split(',') if p.strip()]


DEBUG = env_bool('DJANGO_DEBUG')

_DEV_ONLY_SECRET = 'insecure-local-development-key-never-use-in-production-0123456789'
SECRET_KEY = env('DJANGO_SECRET_KEY') or (_DEV_ONLY_SECRET if DEBUG else '')
if not SECRET_KEY:
    raise ImproperlyConfigured('Set DJANGO_SECRET_KEY (a long random string) when DJANGO_DEBUG is off.')

#: Signs the 30-minute sign-in tokens and salts the hashed IP addresses used for throttling.
SESSION_SECRET = env('SESSION_SECRET') or SECRET_KEY

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1]' if DEBUG else '')
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'portal',
    'roster',
    'records',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Serves the Vite build in dist/ (index, /assets, /fonts, /brand) with the rules from public/_headers.
    'portal.static.SiteFilesMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'portal.urls'
WSGI_APPLICATION = 'portal.wsgi.application'
APPEND_SLASH = False

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# Two databases, as before: the roster (who may sign) and the records (who signed). SQLite by default; point
# them at PostgreSQL in production by replacing these two entries (standard Django settings).
DATA_DIR = Path(env('DATA_DIR', str(BASE_DIR / 'var')))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASES = {
    'default': {  # records: submissions, sessions, throttle counters, outbox, and Django's own admin tables
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': env('RECORDS_DB_PATH', str(DATA_DIR / 'records.sqlite3')),
        'OPTIONS': {'timeout': 20},
    },
    'roster': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': env('ROSTER_DB_PATH', str(DATA_DIR / 'roster.sqlite3')),
        'OPTIONS': {'timeout': 20},
    },
}
DATABASE_ROUTERS = ['portal.routers.RosterRouter']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 12}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-gb'
TIME_ZONE = 'Asia/Riyadh'
USE_I18N = True
USE_TZ = True

# The single-page app built by Vite (`npm run build`). Its files keep their root paths (/assets, /fonts, /brand).
FRONTEND_DIST = Path(env('FRONTEND_DIST', str(BASE_DIR / 'dist')))
#: Security headers and caching for the app, in the Netlify/Cloudflare `_headers` format (one source of truth).
SITE_HEADERS_FILE = BASE_DIR / 'public' / '_headers'
#: The nationality list shared with the browser.
COUNTRIES_FILE = BASE_DIR / 'src' / 'data' / 'countries.ts'

# Django admin's own CSS and JavaScript (`manage.py collectstatic`).
STATIC_URL = '/static/'
STATIC_ROOT = DATA_DIR / 'static'
WHITENOISE_ROOT = FRONTEND_DIST
WHITENOISE_MAX_AGE = 0  # files without a _headers rule revalidate every time, like the HTML; the rest: portal/static.py

#: Signed declarations and signature images. Never served directly: only through the authenticated API.
DOCUMENTS_ROOT = Path(env('DOCUMENTS_ROOT', str(DATA_DIR / 'documents')))
DOCUMENTS_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage', 'OPTIONS': {'location': DOCUMENTS_ROOT, 'base_url': None}},
    'documents': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
        'OPTIONS': {'location': DOCUMENTS_ROOT, 'base_url': None, 'allow_overwrite': True, 'file_permissions_mode': 0o600, 'directory_permissions_mode': 0o700},
    },
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage' if not DEBUG else 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

# Request bodies: the signature JSON is capped at 3 MB and the PDF at 8 MB by the API itself (with a clear message);
# Django's own ceiling sits just above so those checks run first.
DATA_UPLOAD_MAX_MEMORY_SIZE = 9 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE

# --- Email ----------------------------------------------------------------------------------------------------
#: log (write to the outbox table: development and tests), resend (Resend HTTP API) or smtp (Django's mail settings below).
EMAIL_MODE = env('EMAIL_MODE', 'log')
EMAIL_FROM = env('EMAIL_FROM', 'KFUPM Student Affairs <onboarding@resend.dev>')
EMAIL_REPLY_TO = env('EMAIL_REPLY_TO', 'eyadsalem139@gmail.com')
EMAIL_BCC = env('EMAIL_BCC')
RESEND_API_KEY = env('RESEND_API_KEY')
EMAIL_HOST = env('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(env('EMAIL_PORT', '25'))
EMAIL_HOST_USER = env('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD')
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS')
EMAIL_USE_SSL = env_bool('EMAIL_USE_SSL')
EMAIL_TIMEOUT = 20

# --- Sign-in ----------------------------------------------------------------------------------------------------
#: The request header carrying the student's real IP when a trusted reverse proxy sits in front (for example
#: HTTP_X_FORWARDED_FOR behind nginx, HTTP_CF_CONNECTING_IP behind Cloudflare). Empty: the TCP peer address.
CLIENT_IP_HEADER = env('CLIENT_IP_HEADER')

# --- Hardening ----------------------------------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'no-referrer'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG and env_bool('DJANGO_SECURE_COOKIES', True)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = env_bool('DJANGO_SSL_REDIRECT')
SECURE_HSTS_SECONDS = int(env('DJANGO_HSTS_SECONDS', '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True  # as public/_headers does for the page
if env('DJANGO_SECURE_PROXY_SSL_HEADER'):
    SECURE_PROXY_SSL_HEADER = (env('DJANGO_SECURE_PROXY_SSL_HEADER'), 'https')

#: Where the staff admin lives. Change it to something less guessable in production if you like.
ADMIN_URL = env('DJANGO_ADMIN_URL', 'admin/')

# Errors are logged by message only: never a request body, which can carry a passport number or a signature.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': 'WARNING'},
    'loggers': {
        'portal': {'level': 'INFO'},
        'records': {'level': 'INFO'},
        # Refused sign-ins and expired sessions are normal traffic, not warnings; real errors still log.
        'django.request': {'level': 'ERROR'},
    },
}
