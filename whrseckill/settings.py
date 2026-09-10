"""
WhrSeckill 项目 Django 配置（单文件，环境变量驱动）。

环境切换：
  - 开发环境：依赖 `.env` 文件（自动加载）。
  - 生产环境：设置 ENV_FILE=.env.prod（或在环境中导出相同变量）。
              `.env.prod` 的值会覆盖 `.env`。

关键环境变量：
  DEBUG, SECRET_KEY, ALLOWED_HOSTS, SECURE_SSL_REDIRECT, CORS_ALLOWED_ORIGINS
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent

# 先加载 `.env`（开发默认值），再通过 ENV_FILE 覆盖（如生产环境用 `.env.prod`）。
load_dotenv(BASE_DIR / '.env')
_env_file = os.getenv('ENV_FILE')
if _env_file:
    load_dotenv(BASE_DIR / _env_file, override=True)


def _env_bool(name, default='False'):
    return os.getenv(name, default).lower() in ('true', '1', 'yes')


def _env_list(name, default=''):
    return [x.strip() for x in os.getenv(name, default).split(',') if x.strip()]


# ---------------------------------------------------------------------------
# 核心安全配置
# ---------------------------------------------------------------------------
DEBUG = _env_bool('DEBUG', 'True')

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-change-me')
# 生产环境使用不安全默认密钥时立即报错
if not DEBUG and SECRET_KEY.startswith('django-insecure'):
    raise RuntimeError(
        'SECRET_KEY must be set to a real value in production (.env.prod).'
    )

ALLOWED_HOSTS = _env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1')

# 仅生产环境启用的安全加固
if not DEBUG:
    SECURE_SSL_REDIRECT = _env_bool('SECURE_SSL_REDIRECT', 'True')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


# ---------------------------------------------------------------------------
# 应用 / 中间件
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # 第三方库
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'drf_spectacular',

    # 本地应用
    'apps.users',
    'apps.products',
    'apps.seckill',
    'apps.orders',
    'apps.cart',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'whrseckill.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'whrseckill.wsgi.application'

# 自定义用户模型
AUTH_USER_MODEL = 'users.User'

# 密码验证
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# 国际化
LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

# 静态文件 / 媒体文件
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------------------------------------------------------------------------
# 数据库 - MySQL
# ---------------------------------------------------------------------------
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv('DB_NAME', 'whrseckill'),
        'USER': os.getenv('DB_USER', 'root'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', '127.0.0.1'),
        'PORT': os.getenv('DB_PORT', '3306'),
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        # 持久连接：避免每次请求重建 TCP + 认证开销。
        # None = 永不回收（由 MySQL wait_timeout 或 CONN_HEALTH_CHECKS 兜底断连检测）。
        'CONN_MAX_AGE': None,
        'CONN_HEALTH_CHECKS': True,
    }
}


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_PAGINATION_CLASS': 'utils.pagination.StandardPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'anon': '100/hour',
        'user': '1000/hour',
        'seckill': '5/second',
        'login': '5/minute',
    },
    'EXCEPTION_HANDLER': 'utils.exceptions.custom_exception_handler',
    # OpenAPI schema (drf-spectacular) —— 自动生成接口文档
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# JWT 配置
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=2),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}


# ---------------------------------------------------------------------------
# 跨域配置（CORS）
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = _env_list(
    'CORS_ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173'
)
CORS_ALLOW_CREDENTIALS = True
# 生产环境：前端域名经环境变量注入（nginx 反代场景填公网域名），
# 避免开发地址写死导致部署后 CORS 被拦截。
CSRF_TRUSTED_ORIGINS = _env_list('CSRF_TRUSTED_ORIGINS', '')


# ---------------------------------------------------------------------------
# Redis 缓存（默认 + 秒杀专用）
# ---------------------------------------------------------------------------
CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': os.getenv('DJANGO_REDIS_URL', 'redis://127.0.0.1:6379/0'),
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'DB': int(os.getenv('REDIS_CACHE_DB', '1')),
        },
    },
    # 秒杀专用 Redis（库存 / 限购 / Stream / 结果缓存），
    # 与通用缓存隔离，防止秒杀流量驱逐其他 key。
    'seckill': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': os.getenv(
            'SECKILL_REDIS_URL',
            os.getenv('DJANGO_REDIS_URL', 'redis://127.0.0.1:6379/0'),
        ),
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'DB': int(os.getenv('SECKILL_REDIS_DB', '5')),
        },
    },
}

SESSION_ENGINE = 'django.contrib.sessions.backends.cache'
SESSION_CACHE_ALIAS = 'default'


# ---------------------------------------------------------------------------
# Celery 异步任务
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://127.0.0.1:6379/3')
CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://127.0.0.1:6379/4')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 120
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# 可靠投递：任务完成后才 ACK，每次只预取一条。
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_REJECT_ON_WORKER_LOST = True

CELERY_BEAT_SCHEDULE = {
    # 普通订单超时未支付自动关单（补 beat 扫描）。
    'scan-expired-normal-orders': {
        'task': 'apps.orders.tasks.scan_expired_normal_orders',
        'schedule': 60.0,
    },
    # 库存对账（每 5 分钟）：比对 Redis stock_key 与 DB 有效库存
    # （DB available_stock 减去未同步订单数 stock_synced=False），发现漂移则 logger.warning。
    # 因库存扣减改为 sync_stock_and_sales 批量异步后，DB 不再是实时库存，
    # 对账需用 effective_db_stock 而非裸 available_stock，避免把正常的异步延迟误报为漂移。
    'reconcile-stock': {
        'task': 'apps.seckill.tasks.reconcile_stock',
        'schedule': 300.0,
    },
    # 扫描 seckill:restore_pending 集合，重试取消订单时失败的 Redis 库存回补。
    # 集合通常为空；仅 Redis 故障期间有积压。
    'retry-pending-redis-restore': {
        'task': 'apps.seckill.tasks.retry_pending_redis_restore',
        'schedule': 120.0,
    },
    # 批量同步库存扣减和销量累加（每 5 秒），替代 create_order 事务内逐单行锁。
    'sync-stock-and-sales': {
        'task': 'apps.seckill.tasks.sync_stock_and_sales',
        'schedule': 5.0,
    },
    # 预热即将开始的活动库存到 Redis：扫描 PUBLISHED 且 10 分钟内开始的活动，
    # 把 DB available_stock 写入 Redis stock_key。预热操作幂等（warmed_key 存在即跳过）。
    # 每分钟执行一次，保证活动到点前 Redis 已就绪，避免「活动开始但 Redis 无库存键」导致显示抢光。
    'warm-up-activities': {
        'task': 'apps.seckill.tasks.warm_up_activities',
        'schedule': 60.0,
    },
    # 按当前时间推进活动状态机：
    # 1) PUBLISHED→IN_PROGRESS：先成功预热 Redis 库存才切状态（预热失败则保持 PUBLISHED，下次重试）；
    # 2) IN_PROGRESS 期间 Redis 重启/key 过期丢库存时自动补预热，防止「有库存却显示抢光」+ 下单 Lua 返回 SOLD_OUT；
    # 3) 过期活动→ENDED。
    'update-activity-status': {
        'task': 'apps.seckill.tasks.update_activity_status',
        'schedule': 60.0,
    },
}


# ---------------------------------------------------------------------------
# 秒杀配置
# ---------------------------------------------------------------------------
SECKILL_SIGN_SECRET = os.getenv('SECKILL_SIGN_SECRET', 'change-me')
if not DEBUG and SECKILL_SIGN_SECRET in ('change-me', ''):
    raise RuntimeError(
        'SECKILL_SIGN_SECRET must be set in production (.env.prod).'
    )
SECKILL_ORDER_TIMEOUT = int(os.getenv('SECKILL_ORDER_TIMEOUT', '300'))
# 普通订单（非秒杀）未支付自动关单超时，与秒杀保持一致。
NORMAL_ORDER_TIMEOUT = int(os.getenv('NORMAL_ORDER_TIMEOUT', '300'))


# ---------------------------------------------------------------------------
# 邮件（SMTP）
# ---------------------------------------------------------------------------
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.getenv('DJANGO_EMAIL_HOST', 'smtp.qq.com')
EMAIL_PORT = int(os.getenv('DJANGO_EMAIL_PORT', '587'))
EMAIL_USE_SSL = _env_bool('DJANGO_EMAIL_SSL', 'True')
EMAIL_USE_TLS = _env_bool('DJANGO_EMAIL_TLS', 'False')
EMAIL_HOST_USER = os.getenv('DJANGO_EMAIL_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('DJANGO_EMAIL_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DJANGO_EMAIL_USER', 'noreply@whrseckill.com')
ADMIN_EMAIL = os.getenv('DJANGO_ADMIN_EMAIL', '')


# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------
# 确保日志目录存在（RotatingFileHandler 需要目录已存在）
os.makedirs(BASE_DIR / 'logs', exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {name} {module} {message}',
            'style': '{',
        },
        # 结构化 JSON 日志：便于 ELK/Loki 等采集
        'json': {
            '()': 'utils.log.JsonFormatter',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'json',
        },
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'whrseckill.log',
            'maxBytes': 10 * 1024 * 1024,
            'backupCount': 5,
            'formatter': 'json',
            'encoding': 'utf-8',
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': os.getenv('LOG_LEVEL', 'INFO'),
    },
    'loggers': {
        'django': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
        'apps': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
        'celery': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
        # 告警 logger：仅 WARNING 及以上，避免噪声
        'alerts': {'handlers': ['console', 'file'], 'level': 'WARNING', 'propagate': False},
    },
}

# drf-spectacular OpenAPI 文档配置（/api/schema/ 与 /api/schema/swagger-ui/）
SPECTACULAR_SETTINGS = {
    'TITLE': 'WhrSeckill API',
    'DESCRIPTION': '秒杀系统后台 API（认证、商品、秒杀、订单、钱包）',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
}
