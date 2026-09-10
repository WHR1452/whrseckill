"""
购物车视图。

身份识别（核心）：
- 已登录：按 ``request.user`` 定位购物车。
- 未登录：按请求头 ``X-Guest-Token``（或 body/query 的 ``guest_token``）定位匿名购物车。

所有「增删改查」接口对匿名开放（AllowAny），但通过 ``get_cart_for_request``
强制校验匿名请求必须携带有效访客令牌，且改/删只作用于「请求身份对应的购物车」，
避免越权操作他人购物车。
"""
from decimal import Decimal

from django.db import transaction
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from utils.response import success_response, error_response
from apps.products.models import Product
from .models import Cart, CartItem
from .serializers import CartSerializer, CartItemSerializer, CartItemCreateSerializer


def get_cart_for_request(request):
    """根据请求返回对应购物车；匿名且无令牌时返回 None。"""
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        return cart
    token = (
        request.headers.get('X-Guest-Token')
        or request.data.get('guest_token')
        or request.query_params.get('guest_token')
    )
    if not token:
        return None
    cart, _ = Cart.objects.get_or_create(guest_token=token)
    return cart


class CartView(APIView):
    """购物车列表 / 清空。"""

    permission_classes = (AllowAny,)

    def get(self, request):
        cart = get_cart_for_request(request)
        if not cart:
            # 匿名且无令牌：返回空购物车，避免 headers 缺失导致 400 影响角标展示。
            return success_response(data={
                'id': None,
                'items': [],
                'total_quantity': 0,
                'total_amount': '0.00',
            })
        return success_response(data=CartSerializer(cart).data)

    def delete(self, request):
        """清空当前购物车（保留购物车行本身，仅删明细）。"""
        cart = get_cart_for_request(request)
        if cart:
            cart.items.all().delete()
        return success_response(message='购物车已清空')


class CartItemCreateView(APIView):
    """添加商品到购物车。匿名需携带访客令牌。"""

    permission_classes = (AllowAny,)

    def post(self, request):
        cart = get_cart_for_request(request)
        if not cart:
            return error_response('缺少访客令牌，无法加入购物车', code=400)

        serializer = CartItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product_id = serializer.validated_data['product_id']
        qty = serializer.validated_data['quantity']
        product = Product.objects.get(pk=product_id)

        with transaction.atomic():
            item, created = CartItem.objects.get_or_create(
                cart=cart,
                product=product,
                defaults={'quantity': qty, 'selected': True},
            )
            if not created:
                # 已存在：数量累加（上限 99），不新增行。
                item.quantity = min(item.quantity + qty, 99)
                item.save(update_fields=['quantity'])

        # 返回整个购物车快照，前端可直接刷新角标与列表。
        return success_response(data=CartSerializer(cart).data, message='已加入购物车')


class CartItemDetailView(APIView):
    """修改（PATCH）/ 删除（DELETE）单条购物车明细。

    注意：PATCH 与 DELETE 共用同一 URL（items/<pk>/），必须放在同一个视图里，
    否则 Django URLconf 按注册顺序只匹配到第一个视图，未实现的 HTTP 方法会返回
    405「方法 XXX 不被允许」—— 这正是此前「去支付时 DELETE 不被允许」的根因。
    """

    permission_classes = (AllowAny,)

    def _get_item(self, request, pk):
        cart = get_cart_for_request(request)
        if not cart:
            return None, error_response('购物车不存在', code=400)
        try:
            return cart.items.get(pk=pk), None
        except CartItem.DoesNotExist:
            return None, error_response('购物车明细不存在', code=404)

    def patch(self, request, pk):
        item, err = self._get_item(request, pk)
        if err is not None:
            return err

        qty = request.data.get('quantity')
        try:
            qty = int(qty)
        except (TypeError, ValueError):
            return error_response('数量格式错误', code=400)

        if qty <= 0:
            item.delete()
            cart = item.cart
            return success_response(data=CartSerializer(cart).data, message='已移除')

        item.quantity = min(qty, 99)
        item.save(update_fields=['quantity'])
        return success_response(data=CartSerializer(item.cart).data)

    def delete(self, request, pk):
        item, err = self._get_item(request, pk)
        if err is not None:
            return err
        cart = item.cart
        item.delete()
        return success_response(data=CartSerializer(cart).data, message='已移除')


class CartMergeView(APIView):
    """登录后合并：把访客购物车并入当前用户购物车。"""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        guest_token = (
            request.data.get('guest_token')
            or request.headers.get('X-Guest-Token')
        )
        if not guest_token:
            return error_response('缺少访客令牌', code=400)

        # 访客购物车不存在（如已合并过/从未加购）：直接返回当前用户购物车，幂等。
        try:
            guest_cart = Cart.objects.get(guest_token=guest_token)
        except Cart.DoesNotExist:
            user_cart, _ = Cart.objects.get_or_create(user=request.user)
            return success_response(
                data=CartSerializer(user_cart).data,
                message='无访客购物车可合并',
            )

        user_cart, _ = Cart.objects.get_or_create(user=request.user)
        with transaction.atomic():
            for git in guest_cart.items.select_related('product').all():
                item, created = CartItem.objects.get_or_create(
                    cart=user_cart,
                    product=git.product,
                    defaults={'quantity': git.quantity, 'selected': git.selected},
                )
                if not created:
                    # 同商品：数量累加（上限 99）。
                    item.quantity = min(item.quantity + git.quantity, 99)
                    item.save(update_fields=['quantity'])
            # 合并完成：删除访客购物车（明细级联删除）。
            guest_cart.delete()

        return success_response(
            data=CartSerializer(user_cart).data,
            message='购物车已合并到账号',
        )
