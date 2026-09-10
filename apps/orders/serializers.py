"""
订单序列化器。
"""
from rest_framework import serializers
from .models import Order


class OrderListSerializer(serializers.ModelSerializer):
    """订单列表序列化器。"""
    order_type_display = serializers.CharField(source='get_order_type_display', read_only=True)
    activity_title = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            'id', 'order_no', 'order_type', 'order_type_display',
            'product_name', 'product_image',
            'unit_price', 'quantity', 'total_amount',
            'status', 'activity_title',
            'created_at', 'paid_at',
        )

    def get_activity_title(self, obj):
        return obj.activity.title if obj.activity_id else ''


class OrderDetailSerializer(serializers.ModelSerializer):
    """订单完整详情序列化器（普通或秒杀）。"""
    order_type_display = serializers.CharField(source='get_order_type_display', read_only=True)
    activity_title = serializers.SerializerMethodField()
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Order
        fields = (
            'id', 'order_no', 'order_type', 'order_type_display',
            'user', 'username',
            'activity', 'activity_title',
            'product', 'product_name', 'product_image',
            'unit_price', 'quantity', 'total_amount',
            'status', 'payment_method',
            'created_at', 'updated_at', 'paid_at',
        )
        read_only_fields = fields

    def get_activity_title(self, obj):
        return obj.activity.title if obj.activity_id else ''


class NormalOrderCreateSerializer(serializers.Serializer):
    """校验普通（非秒杀）购买请求。"""
    product_id = serializers.IntegerField(required=True)
    quantity = serializers.IntegerField(required=False, min_value=1, default=1)
    # 幂等键（与秒杀侧字段名统一为 idempotency_key）：前端对一次购买意图
    # 生成并复用（卡顿重试不会重复下单）。该值不写入 MySQL（Order 模型已无幂等键列），
    # 而是作为 Redis 幂等守卫键 seckill:idem_order:{idempotency_key}（NX 占位 + 建单成功后覆盖为 order_no）。不传则为普通下单（无守卫）。
    idempotency_key = serializers.CharField(
        required=False,
        max_length=128,
        allow_blank=True,
        default='',
    )
    # 风控：超频下单时前端需携带验证码挑战答案（见 utils.risk）。
    captcha_token = serializers.CharField(
        required=False, max_length=256, allow_blank=True, default=''
    )
    captcha_answer = serializers.IntegerField(required=False, allow_null=True)
