import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.getenv("DJANGO_ENV_FILE", BASE_DIR / ".env")).expanduser()
load_dotenv(ENV_FILE)


def csv_environment(name, default=""):
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY or SECRET_KEY.startswith("replace-"):
    raise RuntimeError(
        "DJANGO_SECRET_KEY is missing or still a placeholder. Copy .env.example "
        "to .env and set a private secret key."
    )

DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() in {"true", "1", "yes"}
ALLOWED_HOSTS = csv_environment("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

if not DEBUG and (not DB_PASSWORD or DB_PASSWORD.startswith("replace-")):
    raise RuntimeError("Set a private DB_PASSWORD outside development.")

if not DEBUG and any(origin == "*" for origin in csv_environment("CORS_ALLOWED_ORIGINS")):
    raise RuntimeError("CORS_ALLOWED_ORIGINS must not contain '*' outside development.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "apps.accounts.apps.AccountsConfig",
    "apps.training.apps.TrainingConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "digitaldreamerinfotech"),
        "USER": os.getenv("DB_USER", "postgres"),
        "PASSWORD": DB_PASSWORD,
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"connect_timeout": 5},
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ["v1"],
    "VERSION_PARAM": "version",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/hour",
        "user": "1200/day",
        "account_register": "5/hour",
        "account_login": "10/hour",
        "quotation_requests": "5/hour",
    },
}

CORS_DEFAULT = (
    "http://127.0.0.1:4173,http://localhost:4173" if DEBUG else ""
)
CORS_ALLOWED_ORIGINS = csv_environment("CORS_ALLOWED_ORIGINS", CORS_DEFAULT)
CSRF_TRUSTED_ORIGINS = csv_environment(
    "CSRF_TRUSTED_ORIGINS",
    CORS_DEFAULT,
)
if not DEBUG and any(
    not origin.startswith("https://") for origin in CORS_ALLOWED_ORIGINS
):
    raise RuntimeError("Production CORS origins must use HTTPS.")
if not DEBUG and any(
    not origin.startswith("https://") for origin in CSRF_TRUSTED_ORIGINS
):
    raise RuntimeError("Production CSRF trusted origins must use HTTPS.")
CORS_ALLOW_CREDENTIALS = True

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_REFERRER_POLICY = "same-origin"
