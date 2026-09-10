"""
轻量级健康检查端点（用于 Docker healthcheck）。

设计原则：仅验证 Django 应用进程已就绪、能正常响应 HTTP，
不依赖数据库 / Redis / 第三方库，避免产生「假阳性不健康」
（例如 /metrics/ 依赖 prometheus_client、或 DB 抖动导致 5xx）。
"""
from django.http import JsonResponse


def health_view(request):
    """返回 200 + {"status": "ok"}，供 compose / k8s 探针使用。"""
    return JsonResponse({"status": "ok"})
