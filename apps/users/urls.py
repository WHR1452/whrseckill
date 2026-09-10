"""
用户模块 URL 配置。
"""
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    RegisterView,
    ProfileView,
    PaymentMethodsView,
    RechargeView,
    TransactionListView,
    CaptchaView,
    LoginTokenView,
)

urlpatterns = [
    # JWT 认证（登录 / 刷新）
    path('token/', LoginTokenView.as_view(), name='token_obtain_pair'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # 注册
    path('register/', RegisterView.as_view(), name='register'),

    # 个人资料
    path('profile/', ProfileView.as_view(), name='profile'),

    # 平台钱包
    path('payment-methods/', PaymentMethodsView.as_view(), name='payment-methods'),
    path('recharge/', RechargeView.as_view(), name='recharge'),
    path('transactions/', TransactionListView.as_view(), name='transactions'),
    path('captcha/', CaptchaView.as_view(), name='captcha'),
]
