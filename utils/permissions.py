"""
秒杀项目的自定义权限。
"""
from rest_framework import permissions


class IsAdminUser(permissions.BasePermission):
    """仅允许管理员/员工用户。"""

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
        )


class IsOwnerOrReadOnly(permissions.BasePermission):
    """对象级权限：仅所有者可编辑。"""

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return obj.user == request.user


class HasSeckillPermission(permissions.BasePermission):
    """检查用户是否被允许参与秒杀。"""
    message = '您暂无参与秒杀活动的权限'

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
        )
