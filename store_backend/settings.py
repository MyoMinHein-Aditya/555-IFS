"""
Django settings for store_backend project.
Configured via environment variables with safe development defaults.
"""

import os
from pathlib import Path
from core.env import env_bool, env_int, env_list, env_str, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

DEBUG = env_bool('DJANGO_DEBUG', True)

SECRET_KEY = env_str('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'django-dev-only-insecure-fallback-change-in-production'
    else:
        raise RuntimeError('DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is False.')

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', ['localhost', '127.0.0.1', 'testserver'] if DEBUG else [])
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS', [])
CORS_ALLOWED_ORIGINS = env_list('CORS_ALLOWED_ORIGINS', [])
STORE_BASE_URL = env_str('STORE_BASE_URL', 'http://127.0.0.1:8000')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'core',
    'accounts',
    'shop',
    'orders',
    'payments',
    'shipping',
    'returns',
    'notifications',
    'analytics',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'core.middleware.ApiExceptionAndSecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'store_backend.urls'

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

WSGI_APPLICATION = 'store_backend.wsgi.application'

DB_ENGINE = env_str('DB_ENGINE', '').lower()
if DB_ENGINE in ('postgres', 'postgresql', 'django.db.backends.postgresql'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': env_str('DB_NAME', '555_fashion_store'),
            'USER': env_str('DB_USER', 'postgres'),
            'PASSWORD': env_str('DB_PASSWORD', ''),
            'HOST': env_str('DB_HOST', '127.0.0.1'),
            'PORT': env_str('DB_PORT', '5432'),
            'CONN_MAX_AGE': 60,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'OPTIONS': {'timeout': 20},
        }
    }

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': '555-store-cache',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = env_str('TIME_ZONE', 'Asia/Yangon')
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Security & Session Cookies
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# Auth & Token Policies
AUTH_ACCESS_TOKEN_MINUTES = env_int('AUTH_ACCESS_TOKEN_MINUTES', 60)
AUTH_REFRESH_TOKEN_DAYS = env_int('AUTH_REFRESH_TOKEN_DAYS', 14)
AUTH_MAX_LOGIN_ATTEMPTS = env_int('AUTH_MAX_LOGIN_ATTEMPTS', 5)
AUTH_LOCKOUT_MINUTES = env_int('AUTH_LOCKOUT_MINUTES', 15)

# Viber Bot Configuration
VIBER_ENABLED = env_bool('VIBER_ENABLED', False)
VIBER_BOT_TOKEN = env_str('VIBER_BOT_TOKEN', '')
VIBER_MANAGER_USER_ID = env_str('VIBER_MANAGER_USER_ID', '')
VIBER_WEBHOOK_SECRET = env_str('VIBER_WEBHOOK_SECRET', '')
VIBER_SENDER_NAME = env_str('VIBER_SENDER_NAME', '555 Store Bot')
VIBER_API_BASE_URL = env_str('VIBER_API_BASE_URL', 'https://chatapi.viber.com/pa')

# Ninja Van Myanmar Configuration
NINJAVAN_MODE = env_str('NINJAVAN_MODE', 'MANUAL').upper()
NINJAVAN_COUNTRY_CODE = env_str('NINJAVAN_COUNTRY_CODE', 'MM')
NINJAVAN_BASE_URL = env_str('NINJAVAN_BASE_URL', 'https://api.ninjavan.co/mm')
NINJAVAN_CLIENT_ID = env_str('NINJAVAN_CLIENT_ID', '')
NINJAVAN_CLIENT_SECRET = env_str('NINJAVAN_CLIENT_SECRET', '')
NINJAVAN_WEBHOOK_SECRET = env_str('NINJAVAN_WEBHOOK_SECRET', '')

# Email Configuration
EMAIL_BACKEND = env_str('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = env_str('EMAIL_HOST', '')
EMAIL_PORT = env_int('EMAIL_PORT', 587)
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
EMAIL_HOST_USER = env_str('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = env_str('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = env_str('DEFAULT_FROM_EMAIL', 'noreply@555fashionstore.mm')

# Structured Logging with Secret Redaction
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'redact_secrets': {
            '()': 'core.logging_utils.SensitiveDataFilter',
        },
    },
    'formatters': {
        'structured': {
            'format': '%(asctime)s %(levelname)s [%(name)s] %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['redact_secrets'],
            'formatter': 'structured',
        },
    },
    'loggers': {
        'django': {'handlers': ['console'], 'level': 'INFO'},
        'store': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
    },
}
