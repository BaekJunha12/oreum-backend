"""
Oreum(오름) 백엔드 설정.

아무 설정 없이 켜도 로컬에서 돌아가도록 기본값을 넣어 두었어요.
배포할 때 바꿔야 하는 값은 환경 변수로 받아요 (README의 "환경 변수" 표).
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_list(name, default=''):
    """'a,b,c' 형태의 환경 변수를 리스트로 (빈 칸은 버림)."""
    return [v.strip() for v in os.environ.get(name, default).split(',') if v.strip()]


# 배포할 때는 반드시 DJANGO_SECRET_KEY 를 따로 정해 주세요.
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-local-only-do-not-use-in-production')
DEBUG = os.environ.get('DJANGO_DEBUG', '1') == '1'
ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS')  # 비어 있고 DEBUG 이면 localhost · 127.0.0.1 만 허용

# Vercel 에서 돌 때(VERCEL=1): Vercel 이 넣어 주는 배포 주소를 자동으로 허용해요 (docs/deploy/vercel.md)
ON_VERCEL = os.environ.get('VERCEL') == '1'
VERCEL_HOSTS = [os.environ.get(k, '') for k in ('VERCEL_URL', 'VERCEL_BRANCH_URL', 'VERCEL_PROJECT_PRODUCTION_URL')]
ALLOWED_HOSTS += [h for h in VERCEL_HOSTS if h and h not in ALLOWED_HOSTS]
# /admin 로그인 폼(CSRF)이 https 배포 주소에서도 통과하게
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS') + [f'https://{h}' for h in ALLOWED_HOSTS if h and h[0] not in '.*']
if ON_VERCEL:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')  # Vercel 앞단이 https 를 받아서 넘겨줘요
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True  # /admin 쿠키는 https 로만 (Vercel 은 https 로만 서비스해요)


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework.authtoken',
    'accounts',
    'workspaces',
    'projects',
    'plans',
    'handoffs',
    'notifications',
    'rooms',
]

MIDDLEWARE = [
    'config.cors.CorsMiddleware',  # 맨 앞: 브라우저의 사전 확인(OPTIONS)에 바로 답함
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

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

WSGI_APPLICATION = 'config.wsgi.application'


# 데이터베이스: 기본은 SQLite 파일(backend/db.sqlite3). DB_ENGINE=mysql 이면 MySQL. DATABASE_URL 이 있으면 그 DB(Postgres).
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {'transaction_mode': 'IMMEDIATE', 'timeout': 20},
    }
}
if os.environ.get('DB_ENGINE') == 'mysql':
    DATABASES['default'] = {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.environ.get('DB_NAME', 'oreum'),
        'USER': os.environ.get('DB_USER', 'root'),
        'PASSWORD': os.environ.get('DB_PASSWORD', 'pw'),
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '3306'),
        'OPTIONS': {'charset': 'utf8mb4'},
    }
if os.environ.get('DATABASE_URL'):
    # Vercel · Neon 같은 외부 DB: postgres://사용자:비밀번호@호스트/DB이름?sslmode=require
    # 서버리스는 요청마다 함수가 뜨고 꺼지니 연결을 오래 붙잡지 않아요(conn_max_age=0). 연결 수는 DB 쪽 풀러(-pooler 주소)가 맡아요
    import dj_database_url

    DATABASES['default'] = dj_database_url.parse(os.environ['DATABASE_URL'], conn_max_age=0, conn_health_checks=True)


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# 한국어 · 한국 시간. DB에는 UTC로 저장되고, 화면에 보일 때 한국 시간으로 바뀌어요.
LANGUAGE_CODE = 'ko-kr'
TIME_ZONE = 'Asia/Seoul'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
# collectstatic 이 /admin 화면용 파일을 모으는 곳. Vercel 은 이 값이 있으면 빌드 때 모아서 CDN 으로 보내 줘요
STATIC_ROOT = BASE_DIR / 'staticfiles'
# 올린 기획안 파일을 두는 곳 (backend/media/, git 에는 안 올라가요). 공개 주소로 열어 주지 않아요
MEDIA_ROOT = BASE_DIR / 'media'
if ON_VERCEL:
    # Vercel 함수는 /tmp 말고는 쓸 수 없어요. /tmp 는 함수가 꺼지면 지워지지만, 기획안 글자는 업로드 때 DB(text_content)에 남아요
    MEDIA_ROOT = Path('/tmp/oreum-media')
if os.environ.get('STORAGE_BUCKET'):
    # 파일을 오래 보관하려면 S3 호환 저장소(AWS S3 · Cloudflare R2 등)를 써요. 버킷은 비공개로 두세요
    STORAGES = {
        'default': {
            'BACKEND': 'storages.backends.s3.S3Storage',
            'OPTIONS': {
                'bucket_name': os.environ['STORAGE_BUCKET'],
                'endpoint_url': os.environ.get('STORAGE_ENDPOINT_URL') or None,  # R2: https://<계정 id>.r2.cloudflarestorage.com
                'access_key': os.environ.get('STORAGE_ACCESS_KEY_ID'),
                'secret_key': os.environ.get('STORAGE_SECRET_ACCESS_KEY'),
                'region_name': os.environ.get('STORAGE_REGION') or None,
                'default_acl': None,  # 공개 주소로 열지 않아요
                'file_overwrite': False,
            },
        },
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    }
TEST_RUNNER = 'config.test_runner.BackendDiscoverRunner'  # 저장소 맨 위에서 실행해도 테스트를 찾게
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
AUTH_USER_MODEL = 'accounts.User'

# 프론트(main2)가 부르는 주소는 끝에 / 가 없어요 (/auth/login). 주소도 그대로 맞춥니다.
APPEND_SLASH = False


REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'accounts.authentication.BearerTokenAuthentication',  # 프론트: Authorization: Bearer <토큰>
        'rest_framework.authentication.SessionAuthentication',  # /admin 로그인한 채 브라우저로 /api 를 열어 볼 때
    ],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    # 오류는 항상 { "message": "보여 줄 문구" } — 프론트가 이 문구를 그대로 알림에 띄워요
    'EXCEPTION_HANDLER': 'config.errors.exception_handler',
}



# 구글 로그인: Google Cloud 의 OAuth 클라이언트 ID (프론트와 같은 값). 비어 있으면 POST /api/auth/google 이 501
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')

# 이 API를 브라우저에서 불러도 되는 프론트 주소 (config/cors.py)
CORS_ALLOWED_ORIGINS = env_list('CORS_ALLOWED_ORIGINS', 'http://localhost:5183,http://127.0.0.1:5183')
