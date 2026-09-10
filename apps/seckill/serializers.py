"""
秒杀序列化器。
"""
from rest_framework import serializers
from .models import SeckillActivity


class SeckillActivityListSerializer(serializers.ModelSerializer):
    """用于活动列表展示的序列化器。"""
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_image = serializers.ImageField(source='product.image', read_only=True)
    original_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True,
    )
    discount = serializers.FloatField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = SeckillActivity
        fields = (
            'id', 'title', 'product', 'product_name', 'product_image',
            'seckill_price', 'original_price', 'discount',
            'total_stock', 'available_stock',
            'start_time', 'end_time', 'limit_per_user',
            'status', 'is_active', 'description',
        )


class SeckillActivityDetailSerializer(serializers.ModelSerializer):
    """秒杀活动的完整详情序列化器。"""
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_image = serializers.ImageField(source='product.image', read_only=True)
    product_description = serializers.CharField(source='product.description', read_only=True)
    original_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True,
    )
    discount = serializers.FloatField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = SeckillActivity
        fields = (
            'id', 'title', 'product', 'product_name', 'product_image',
            'product_description', 'seckill_price', 'original_price',
            'discount', 'total_stock', 'available_stock',
            'start_time', 'end_time', 'limit_per_user',
            'status', 'is_active', 'description',
            'created_at', 'updated_at',
        )


class SeckillPurchaseSerializer(serializers.Serializer):
    """秒杀抢购请求的序列化器。"""
    activity_id = serializers.IntegerField()
    sign_token = serializers.CharField()
    # 可选幂等键：前端对一次抢购意图生成并复用（卡顿重试不会重复扣减/入队）。
    # 与 Lua 的 per-user 限购构成「服务端 + 业务」双重防重复提交。
    idempotency_key = serializers.CharField(
        required=False, max_length=128, allow_blank=True, default=''
    )
    # 风控：超频抢购时前端需携带验证码挑战答案（见 utils.risk）。
    captcha_token = serializers.CharField(
        required=False, max_length=256, allow_blank=True, default=''
    )
    captcha_answer = serializers.IntegerField(required=False, allow_null=True)


class SeckillActivityAdminSerializer(serializers.ModelSerializer):
    """用于管理秒杀活动的管理员序列化器。"""

    class Meta:
        model = SeckillActivity
        fields = '__all__'
        read_only_fields = ('available_stock', 'created_at', 'updated_at')
