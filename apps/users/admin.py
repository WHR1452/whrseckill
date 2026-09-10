"""
用户模块后台管理配置。
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth import get_user_model

User = get_user_model()


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'phone', 'is_staff', 'is_blocked', 'seckill_count')
    list_filter = ('is_staff', 'is_blocked', 'is_active')
    search_fields = ('username', 'email', 'phone')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('秒杀信息', {'fields': ('phone', 'avatar', 'seckill_count', 'is_blocked')}),
    )
