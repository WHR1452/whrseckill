"""
DRF 自定义异常处理器。
"""
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework.exceptions import (
    AuthenticationFailed, NotAuthenticated, PermissionDenied,
    NotFound, Throttled, ValidationError,
)
import logging

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """自定义异常处理器，返回统一格式的响应。"""
    response = exception_handler(exc, context)

    if response is not None:
        # 确定错误码
        if isinstance(exc, (AuthenticationFailed, NotAuthenticated)):
            code = 401
        elif isinstance(exc, PermissionDenied):
            code = 403
        elif isinstance(exc, NotFound):
            code = 404
        elif isinstance(exc, Throttled):
            code = 429
        elif isinstance(exc, ValidationError):
            code = 400
        else:
            code = response.status_code

        # 提取错误信息
        if isinstance(response.data, dict):
            message = response.data.get('detail', str(response.data))
        elif isinstance(response.data, list):
            message = response.data[0] if response.data else 'error'
        else:
            message = str(response.data)

        response.data = {
            'code': code,
            'message': message,
            'data': None,
        }
    else:
        # 未捕获的异常，记录日志
        logger.exception(f"Unhandled exception: {exc}")
        response = Response({
            'code': 500,
            'message': '服务器内部错误',
            'data': None,
        }, status=500)

    return response
