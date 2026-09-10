"""
商品视图：列表、详情、管理端增删改查。
"""
from django.core.cache import cache
from django.db.models import OuterRef, Subquery, Q
from django.utils import timezone
from datetime import timedelta
from rest_framework import viewsets, generics
from rest_framework.permissions import IsAuthenticatedOrReadOnly, IsAdminUser
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend

from apps.seckill.models import SeckillActivity
from utils.response import success_response
from utils.permissions import IsAdminUser as IsAdmin
from utils.cache import cached_hot_list
from .models import Category, Product
from .serializers import (
    CategorySerializer,
    ProductListSerializer,
    ProductDetailSerializer,
    ProductAdminSerializer,
)


class CategoryListView(generics.ListAPIView):
    """列出全部启用中的分类。"""
    serializer_class = CategorySerializer
    permission_classes = (IsAuthenticatedOrReadOnly,)
    queryset = Category.objects.filter(is_active=True)


class ProductPublicViewSet(viewsets.ReadOnlyModelViewSet):
    """公开商品接口：列表与详情。"""
    permission_classes = (IsAuthenticatedOrReadOnly,)
    lookup_field = 'slug'

    def get_queryset(self):
        now = timezone.now()
        window_end = now + timedelta(hours=24)
        # 仅「进行中」或「24 小时内即将开始」的秒杀活动才在商品列表挂出去秒杀入口，
        # 避免远期活动（例如 10 天后才开抢）也显示「去秒杀」按钮。
        upcoming_seckill = SeckillActivity.objects.filter(
            product=OuterRef('pk'),
        ).filter(
            Q(status=SeckillActivity.StatusChoices.IN_PROGRESS)
            | Q(
                status=SeckillActivity.StatusChoices.PUBLISHED,
                start_time__lte=window_end,
            )
        ).order_by('start_time')

        qs = (
            Product.objects
            .filter(status=Product.StatusChoices.ACTIVE)
            .select_related('category')
            .annotate(
                seckill_activity_id=Subquery(upcoming_seckill.values('pk')[:1]),
                seckill_price=Subquery(upcoming_seckill.values('seckill_price')[:1]),
            )
        )

        # 按分类筛选
        category = self.request.query_params.get('category')
        if category:
            qs = qs.filter(category__slug=category)

        # 按名称搜索
        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(name__icontains=search)

        # 按价格范围筛选（按 original_price，金额范围搜索）
        min_price = self.request.query_params.get('min_price')
        max_price = self.request.query_params.get('max_price')
        if min_price:
            try:
                qs = qs.filter(original_price__gte=float(min_price))
            except (TypeError, ValueError):
                pass
        if max_price:
            try:
                qs = qs.filter(original_price__lte=float(max_price))
            except (TypeError, ValueError):
                pass

        return qs

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return ProductListSerializer

    def list(self, request, *args, **kwargs):
        # 公开读路径：带三防（穿透/击穿/雪崩）的缓存读取（见 utils.cache）。
        cache_key = f"product:list:{request.META.get('QUERY_STRING', '')}"

        def generate():
            queryset = self.filter_queryset(self.get_queryset())
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data).data
            serializer = self.get_serializer(queryset, many=True)
            return success_response(data=serializer.data).data

        data = cached_hot_list(
            cache_key, generate, base_ttl=60, jitter=30, empty_ttl=60
        )
        # 缓存降级（如 Redis 不可用）：直接读 DB 返回，保证可用性。
        if data is None:
            return Response(generate())
        return Response(data)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return success_response(data=serializer.data)


class ProductAdminViewSet(viewsets.ModelViewSet):
    """管理端商品增删改查接口。"""
    permission_classes = (IsAdmin,)
    queryset = Product.objects.select_related('category').all()
    serializer_class = ProductAdminSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'category']

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return success_response(data=serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(data=serializer.data, message='商品创建成功')

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(data=serializer.data, message='商品更新成功')

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.delete()
        return success_response(message='商品删除成功')
