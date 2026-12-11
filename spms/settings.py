"""
Django settings for spms project.

智慧停车管理系统（SPMS）全局配置：
- Django 4.2+（本机实装 5.0.14）/ MySQL 8.0
- 中文（zh-hans）、东八区
- 自定义用户模型 app01.User（区分管理员 / 收费员）
- 识别阈值、计费默认值集中在配置项，禁止散落在视图中
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# 基础配置：敏感项从环境变量读取，代码里只保留开箱即用的开发默认值
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get(
    "SPMS_SECRET_KEY",
    "django-insecure-spms-dev-only-7q#2m!x9v$k&5r_0t8p@3n6b1c4z",
)

# 本机私有配置（数据库口令等），文件不入库；缺失时按空口令处理，由环境变量兜底
try:
    from .local_settings import DB_PASSWORD as LOCAL_DB_PASSWORD  # noqa: F401
except ImportError:
    LOCAL_DB_PASSWORD = ""

DEBUG = os.environ.get("SPMS_DEBUG", "1") == "1"

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("SPMS_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "app01.apps.App01Config",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # 登录拦截：未登录访问业务页面统一跳转登录页
    "app01.middleware.auth.AuthMiddleware",
    # Ajax 兜底：把意外异常转成 {"status": false}，前端永远拿不到 500 页面
    "app01.middleware.ajax.AjaxExceptionMiddleware",
]

ROOT_URLCONF = "spms.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "app01.utils.context_processors.site_context",
            ],
        },
    },
]

WSGI_APPLICATION = "spms.wsgi.application"

# ---------------------------------------------------------------------------
# 数据库：默认 MySQL 8.0；换机器时用环境变量覆盖即可，无需改代码
# 需要临时用 SQLite 演示时：SPMS_DB_ENGINE=sqlite
# ---------------------------------------------------------------------------
DB_ENGINE = os.environ.get("SPMS_DB_ENGINE", "mysql").lower()

if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("SPMS_DB_NAME", "spms"),
            "USER": os.environ.get("SPMS_DB_USER", "root"),
            "PASSWORD": os.environ.get("SPMS_DB_PASSWORD") or LOCAL_DB_PASSWORD,
            "HOST": os.environ.get("SPMS_DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("SPMS_DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
            },
        }
    }

AUTH_USER_MODEL = "app01.User"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 6}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# 国际化
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# 静态文件与媒体文件（抓拍图、车辆照片）
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

# 上传大小上限（抓拍图 + 车辆照片，8MB 足够 4K 单帧）
DATA_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024

# ---------------------------------------------------------------------------
# 业务参数（需求 §5.6：阈值与规则必须集中配置，不能写死在视图里）
# ---------------------------------------------------------------------------
# 车牌识别置信度阈值：低于该值提示收费员人工确认
PLATE_CONFIDENCE_THRESHOLD = float(os.environ.get("SPMS_PLATE_THRESHOLD", "0.70"))

# 参考老师教程的三级判定：>= high 直接放行，between 仍需人工确认，< low 建议重拍
# （本系统只用 PLATE_CONFIDENCE_THRESHOLD 决定是否要人确认，high/low 仅用于界面提示分级）
PLATE_HIGH_CONFIDENCE = float(os.environ.get("SPMS_PLATE_HIGH", "0.90"))
PLATE_LOW_CONFIDENCE = float(os.environ.get("SPMS_PLATE_LOW", "0.60"))

# 车牌框最小宽度（像素）：太小的框多为误检，先过滤；若全被过滤则保留最大的一块
PLATE_MIN_BOX_WIDTH = int(os.environ.get("SPMS_PLATE_MIN_BOX", "80"))

# 同车牌重复请求的幂等窗口（秒）
PLATE_IDEMPOTENT_SECONDS = int(os.environ.get("SPMS_PLATE_IDEMPOTENT", "60"))

# 在场超过多少小时视为异常（超时未出场）
OVERTIME_HOURS = int(os.environ.get("SPMS_OVERTIME_HOURS", "24"))

# 识别模型目录（hyperlpr3 权重已本地化，断网可用）
PLATE_MODEL_DIR = os.environ.get("SPMS_PLATE_MODEL_DIR", str(BASE_DIR / "models" / "hyperlpr3"))

# 单次识别最多处理的像素长边（避免超大图拖慢 CPU 推理）
PLATE_MAX_IMAGE_SIDE = int(os.environ.get("SPMS_PLATE_MAX_SIDE", "1920"))

# 计费兜底默认值：数据库中 BillingRule 未配置时使用
DEFAULT_BILLING_RULE = {
    "free_minutes": 15,
    "unit_minutes": 15,
    "first_period_minutes": 60,
    "first_period_price": 5.00,
    "extra_hour_price": 2.00,
    "daily_cap": 30.00,
}

# 本地缓存：用于 60 秒幂等窗口（单进程 LocMemCache 即可，无需 Redis）
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "spms-idempotent",
    }
}

# ---------------------------------------------------------------------------
# 安全响应头
# ---------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "SAMEORIGIN"  # 摄像头页面无需被外部站点嵌套，保持默认防护
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # 前端 Ajax 从 cookie 读取 csrftoken 放进请求头
SECURE_REFERRER_POLICY = "same-origin"

# ---------------------------------------------------------------------------
# 日志：INFO 落文件，ERROR 单独一份
# ---------------------------------------------------------------------------
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "[{asctime}] {levelname} {name}:{lineno} {message}", "style": "{"},
        "simple": {"format": "[{levelname}] {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple", "level": "INFO"},
        "file_all": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": LOG_DIR / "spms.log",
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "formatter": "verbose",
            "level": "INFO",
            "encoding": "utf-8",
        },
        "file_error": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": LOG_DIR / "error.log",
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "formatter": "verbose",
            "level": "ERROR",
            "encoding": "utf-8",
        },
    },
    "loggers": {
        "django": {"handlers": ["console", "file_all", "file_error"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["file_error", "console"], "level": "ERROR", "propagate": False},
        "spms": {"handlers": ["console", "file_all", "file_error"], "level": "INFO", "propagate": False},
    },
}
