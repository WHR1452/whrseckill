"""
购物车序列化器。
"""
from decimal import Decimal

from rest_framework import serializers

from .models import Cart, CartItem
from apps.products.models import Product


class CartItemProductSerializer(serializers.ModelSerializer):
    """购物车明细里的商品快照（精简字段）。"""

    class Meta:
        model = Product
        fields = ('id', 'name', 'slug', 'image', 'original_price', 'stock', 'status')


class CartItemSerializer(serializers.ModelSerializer):
    """购物车明细（带商品快照与小计）。"""

    product = CartItemProductSerializer(read_only=True)
    subtotal = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ('id', 'product', 'quantity', 'selected', 'subtotal', 'created_at')
        read_only_fields = ('id', 'product', 'subtotal', 'created_at')

    def get_subtotal(self, obj):
        return str((obj.product.original_price * obj.quantity).quantize(Decimal('0.01')))


class CartItemCreateSerializer(serializers.Serializer):
    """添加购物车明细的入参。"""

    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, max_value=99, default=1)

    def validate_product_id(self, value):
        # 仅允许加入「上架中」的商品。
        if not Product.objects.filter(pk=value, status=Product.StatusChoices.ACTIVE).exists():
            raise serializers.ValidationError('商品不存在或已下架')
        return value


class CartSerializer(serializers.ModelSerializer):
    """购物车整体（明细列表 + 数量/金额汇总）。"""

    items = CartItemSerializer(many=True, read_only=True)
    total_quantity = serializers.SerializerMethodField()
    total_amount = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ('id', 'items', 'total_quantity', 'total_amount', 'updated_at')

    def get_total_quantity(self, obj):
        return sum(i.quantity for i in obj.items.all())

    def get_total_amount(self, obj):
        return str(
            sum(
                (i.product.original_price * i.quantity for i in obj.items.all()),
                Decimal('0.00'),
            ).quantize(Decimal('0.01'))
        )
