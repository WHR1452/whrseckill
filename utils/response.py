"""
统一的 API 响应辅助函数。
"""
from rest_framework.response import Response
from rest_framework import status


def success_response(data=None, message='success', code=200):
    """返回标准化的成功响应。"""
    return Response({
        'code': code,
        'message': message,
        'data': data,
    }, status=status.HTTP_200_OK)


def created_response(data=None, message='created'):
    """返回标准化的已创建响应。"""
    return Response({
        'code': 201,
        'message': message,
        'data': data,
    }, status=status.HTTP_201_CREATED)


def error_response(message='error', code=400, data=None):
    """返回标准化的错误响应。"""
    http_status = status.HTTP_400_BAD_REQUEST
    if code == 401:
        http_status = status.HTTP_401_UNAUTHORIZED
    elif code == 403:
        http_status = status.HTTP_403_FORBIDDEN
    elif code == 404:
        http_status = status.HTTP_404_NOT_FOUND
    elif code == 429:
        http_status = status.HTTP_429_TOO_MANY_REQUESTS
    elif code >= 500:
        http_status = status.HTTP_500_INTERNAL_SERVER_ERROR

    return Response({
        'code': code,
        'message': message,
        'data': data,
    }, status=http_status)
