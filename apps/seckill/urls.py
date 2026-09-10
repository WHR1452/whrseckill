"""
秒杀 URL 配置。
"""
from django.urls import path

from .views import (
    SeckillActivityListView,
    SeckillActivityDetailView,
    SeckillSignView,
    SeckillPurchaseView,
    SeckillResultView,
    SeckillActivityAdminViewSet,
    SeckillActivityAdminDetailView,
    SeckillWarmUpView,
)

urlpatterns = [
    # 公开接口
    path('activities/', SeckillActivityListView.as_view(), name='seckill-list'),
    path('activities/<int:pk>/', SeckillActivityDetailView.as_view(), name='seckill-detail'),

    # 抢购流程
    path('sign/<int:activity_id>/', SeckillSignView.as_view(), name='seckill-sign'),
    path('purchase/', SeckillPurchaseView.as_view(), name='seckill-purchase'),
    path('result/<int:activity_id>/', SeckillResultView.as_view(), name='seckill-result'),

    # 管理端接口
    path('admin/activities/', SeckillActivityAdminViewSet.as_view(), name='seckill-admin-list'),
    path('admin/activities/<int:pk>/', SeckillActivityAdminDetailView.as_view(), name='seckill-admin-detail'),
    path('admin/warmup/<int:activity_id>/', SeckillWarmUpView.as_view(), name='seckill-warmup'),
]
