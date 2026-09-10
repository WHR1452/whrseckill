"""
购物车 URL 配置。
"""
from django.urls import path

from .views import (
    CartView,
    CartItemCreateView,
    CartItemDetailView,
    CartMergeView,
)

urlpatterns = [
    # GET 列表 / DELETE 清空
    path('', CartView.as_view(), name='cart'),
    # POST 添加明细
    path('items/', CartItemCreateView.as_view(), name='cart-item-add'),
    # PATCH 改数量 / DELETE 删除明细（同一视图，必须只有一个注册，否则 405）
    path('items/<int:pk>/', CartItemDetailView.as_view(), name='cart-item-detail'),
    # POST 登录后合并访客购物车
    path('merge/', CartMergeView.as_view(), name='cart-merge'),
]
