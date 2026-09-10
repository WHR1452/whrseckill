"""
WhrSeckill 项目 ASGI 配置。
"""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'whrseckill.settings')

application = get_asgi_application()
