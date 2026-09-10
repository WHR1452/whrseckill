"""
用户序列化器：注册、登录、个人资料与钱包。
"""
from rest_framework import serializers
from django.contrib.auth import get_user_model

from .models import WalletTransaction

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    """用户注册序列化器。"""
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={'input_type': 'password'},
    )
    password_confirm = serializers.CharField(
        write_only=True,
        style={'input_type': 'password'},
    )

    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'phone', 'password', 'password_confirm')

    def validate(self, attrs):
        if attrs['password'] != attrs.pop('password_confirm'):
            raise serializers.ValidationError({'password_confirm': '两次密码不一致'})
        return attrs

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError('用户名已存在')
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    """用户资料序列化器。"""

    class Meta:
        model = User
        fields = (
            'id', 'username', 'email', 'phone', 'avatar',
            'balance', 'seckill_count', 'date_joined', 'last_login',
        )
        read_only_fields = ('id', 'balance', 'seckill_count', 'date_joined', 'last_login')


class WalletTransactionSerializer(serializers.ModelSerializer):
    """资金流水记录序列化器。"""
    tx_type_display = serializers.CharField(source='get_tx_type_display', read_only=True)
    order_no = serializers.CharField(source='order.order_no', read_only=True)

    class Meta:
        model = WalletTransaction
        fields = (
            'id', 'tx_type', 'tx_type_display', 'amount',
            'balance_after', 'remark', 'order_no', 'created_at',
        )
        read_only_fields = fields
