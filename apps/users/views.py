"""
用户视图：注册、个人资料与平台钱包。
"""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from utils.response import success_response, created_response, error_response
from utils.risk import issue_captcha
from utils.throttling import LoginRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import (
    RegisterSerializer,
    UserSerializer,
    WalletTransactionSerializer,
)
from .models import WalletTransaction


class RegisterView(generics.CreateAPIView):
    """用户注册接口。"""
    serializer_class = RegisterSerializer
    permission_classes = (AllowAny,)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return created_response(
            data={'id': user.id, 'username': user.username},
            message='注册成功'
        )


class ProfileView(generics.RetrieveAPIView):
    """用户资料：仅支持查询（按产品范围移除更新）。"""
    serializer_class = UserSerializer
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        return self.request.user

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return success_response(data=serializer.data)


class PaymentMethodsView(APIView):
    """列出可用的支付方式。

    仅平台钱包（余额/平台资金）启用。第三方网关（支付宝、微信支付）也会返回
    但处于禁用状态——前端将它们显示为「暂不支持」，以便设计清晰且便于后续扩展。
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        methods = [
            {
                'method': 'balance',
                'name': '平台资金',
                'enabled': True,
                'description': '使用账户余额支付',
            },
            {
                'method': 'alipay',
                'name': '支付宝',
                'enabled': False,
                'description': '暂不支持',
            },
            {
                'method': 'wechat',
                'name': '微信支付',
                'enabled': False,
                'description': '暂不支持',
            },
        ]
        return success_response(data=methods)


class RechargeView(APIView):
    """为平台钱包充值（无真实网关——演示用充值）。"""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        raw = request.data.get('amount')
        try:
            amount = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            return error_response('充值金额格式错误', code=400)

        if amount <= 0:
            return error_response('充值金额必须大于 0', code=400)

        User = request.user.__class__
        with transaction.atomic():
            # 行锁保证余额的读取-修改-写入一致。
            user = User.objects.select_for_update().get(pk=request.user.pk)
            user.balance = Decimal(user.balance) + amount
            user.save(update_fields=['balance'])
            WalletTransaction.objects.create(
                user=user,
                tx_type=WalletTransaction.TxType.RECHARGE,
                amount=amount,
                balance_after=user.balance,
                remark='账户充值',
            )

        return success_response(
            data={'balance': str(user.balance)},
            message='充值成功',
        )


class TransactionListView(generics.ListAPIView):
    """列出当前用户的钱包交易（资金流水）。"""

    permission_classes = (IsAuthenticated,)
    serializer_class = WalletTransactionSerializer

    def get_queryset(self):
        return WalletTransaction.objects.filter(user=self.request.user)


class LoginTokenView(TokenObtainPairView):
    """登录接口：附加防爆破限流（5/min/IP），与全局匿名限流叠加。"""

    throttle_classes = (LoginRateThrottle,)  # 防爆破：5/min/IP


class CaptchaView(APIView):
    """签发安全验证挑战（算术验证码）。高频下单时前端调用以获取挑战。"""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        return success_response(data=issue_captcha())
