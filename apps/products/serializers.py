"""
商品序列化器。
"""
from rest_framework import serializers
from .models import Category, Product


class CategorySerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = ('id', 'name', 'slug', 'description', 'sort_order', 'is_active', 'product_count')


class ProductListSerializer(serializers.ModelSerializer):
    """商品列表轻量序列化器。"""
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    seckill_activity_id = serializers.IntegerField(read_only=True, default=None)
    seckill_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True, default=None
    )

    class Meta:
        model = Product
        fields = (
            'id', 'name', 'slug', 'image', 'original_price',
            'category_name', 'status', 'stock', 'sales_count',
            'created_at', 'seckill_activity_id', 'seckill_price',
        )


class ProductDetailSerializer(serializers.ModelSerializer):
    """商品详情完整序列化器。"""
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    seckill_activities = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = (
            'id', 'name', 'slug', 'description', 'image',
            'original_price', 'category', 'category_name',
            'status', 'stock', 'sales_count',
            'created_at', 'updated_at', 'seckill_activities',
        )

    def get_seckill_activities(self, obj):
        """本商品正在进行或即将开始的秒杀活动，使商品详情页可展示购买入口。"""
        from apps.seckill.models import SeckillActivity
        activities = SeckillActivity.objects.filter(
            product=obj,
            status__in=[
                SeckillActivity.StatusChoices.PUBLISHED,
                SeckillActivity.StatusChoices.IN_PROGRESS,
            ],
        ).order_by('start_time')[:5]
        return [
            {
                'id': a.pk,
                'title': a.title,
                'seckill_price': str(a.seckill_price),
                'start_time': a.start_time.isoformat(),
                'end_time': a.end_time.isoformat(),
                'status': a.status,
                'available_stock': a.available_stock,
                'limit_per_user': a.limit_per_user,
            }
            for a in activities
        ]


class ProductAdminSerializer(serializers.ModelSerializer):
    """支持写入的管理端序列化器。"""

    class Meta:
        model = Product
        fields = '__all__'
        read_only_fields = ('sales_count', 'created_at', 'updated_at')
