"""
订单模块 URL 配置。
"""
from django.urls import path

from .views import (
    OrderListView,
    OrderDetailView,
    NormalOrderCreateView,
    OrderPayView,
    OrderCancelView,
    OrderStatusCountView,
    OrderAdminListView,
)

urlpatterns = [
    # 用户端接口
    path('', OrderListView.as_view(), name='order-list'),
    path('normal/', NormalOrderCreateView.as_view(), name='order-normal-create'),
    path('counts/', OrderStatusCountView.as_view(), name='order-status-counts'),
    path('<str:order_no>/', OrderDetailView.as_view(), name='order-detail'),
    path('<str:order_no>/pay/', OrderPayView.as_view(), name='order-pay'),
    path('<str:order_no>/cancel/', OrderCancelView.as_view(), name='order-cancel'),

    # 管理端接口
    path('admin/all/', OrderAdminListView.as_view(), name='order-admin-list'),
]
