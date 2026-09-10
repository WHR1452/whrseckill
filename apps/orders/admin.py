"""
订单模块后台管理配置。
"""
from django.contrib import admin
from .models import Order


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'order_no', 'order_type', 'user', 'product_name', 'unit_price',
        'quantity', 'total_amount', 'status', 'created_at', 'paid_at',
    )
    list_filter = ('status', 'created_at')
    search_fields = ('order_no', 'user__username', 'product_name')
    readonly_fields = ('order_no', 'created_at', 'updated_at')
    list_editable = ('status',)
    date_hierarchy = 'created_at'
