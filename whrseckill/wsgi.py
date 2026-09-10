"""
WhrSeckill 项目 WSGI 配置。
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'whrseckill.settings')

application = get_wsgi_application()
