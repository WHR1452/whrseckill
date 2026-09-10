"""
WhrSeckill Celery 应用配置。
"""
import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'whrseckill.settings')

app = Celery('whrseckill')

# 从 Django settings 加载配置，namespace=CELERY 表示所有 Celery 相关配置需以 CELERY_ 为前缀
app.config_from_object('django.conf:settings', namespace='CELERY')

# 持久化 beat 调度文件到 logs/celerybeat/，避免散落项目根目录。
# dev 与 Docker 均相对各自工作目录解析；compose 中 beat 启动已 mkdir -p 该目录。
app.conf.beat_schedule_filename = 'logs/celerybeat/celerybeat-schedule'

# 自动发现所有已安装应用中的 tasks 模块
app.autodiscover_tasks()
