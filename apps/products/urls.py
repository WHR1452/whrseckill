"""
商品模块 URL 配置。
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CategoryListView, ProductPublicViewSet, ProductAdminViewSet

router = DefaultRouter()
router.register('public', ProductPublicViewSet, basename='product-public')
router.register('admin', ProductAdminViewSet, basename='product-admin')

urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='category-list'),
    path('', include(router.urls)),
]
