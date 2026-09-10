"""
订单视图：列表、详情、创建（普通）、支付、取消。

秒杀订单由 Celery 异步创建；普通订单在此同步创建。两者共用同一个
``Order`` 模型，通过 ``order_type`` 区分。
"""
from django.contrib.auth import get_user_model
from django.db import transaction, IntegrityError
from django.db.models import Count, F, Q
from django.utils import timezone
import time
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.views import APIView
from django_redis import get_redis_connection

from utils.response import success_response, error_response
from utils.risk import check_purchase_rate, verify_captcha, reset_purchase_rate
from apps.seckill.tasks import restore_stock, retry_redis_restore
from apps.products.models import Product
from apps.users.models import WalletTransaction
from .models import Order
from .serializers import (
    OrderListSerializer,
    OrderDetailSerializer,
    NormalOrderCreateSerializer,
)


class OrderListView(generics.ListAPIView):
    """列出当前用户的订单（普通 + 秒杀）。"""
    permission_classes = (IsAuthenticated,)
    serializer_class = OrderListSerializer

    def get_queryset(self):
        qs = Order.objects.filter(user=self.request.user)

        order_type = self.request.query_params.get('order_type')
        if order_type in (Order.OrderType.NORMAL, Order.OrderType.SECKILL):
            qs = qs.filter(order_type=order_type)

        status = self.request.query_params.get('status')
        if status:
            # `cancelled` 是一个虚拟分组，涵盖两种取消原因。
            if status == 'cancelled':
                qs = qs.filter(
                    status__in=[
                        Order.StatusChoices.CANCELLED_TIMEOUT,
                        Order.StatusChoices.CANCELLED_USER,
                    ]
                )
            else:
                qs = qs.filter(status=status)

        return qs.select_related('activity', 'product')


class OrderStatusCountView(APIView):
    """返回当前用户各状态的订单数量（用于标签页角标）。"""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        counts = Order.objects.filter(user=request.user).aggregate(
            all=Count('id'),
            pending=Count('id', filter=Q(status=Order.StatusChoices.PENDING)),
            paid=Count('id', filter=Q(status=Order.StatusChoices.PAID)),
            cancelled=Count(
                'id',
                filter=Q(
                    status__in=[
                        Order.StatusChoices.CANCELLED_TIMEOUT,
                        Order.StatusChoices.CANCELLED_USER,
                    ]
                ),
            ),
        )
        return success_response(data=counts)


class OrderDetailView(generics.RetrieveAPIView):
    """按 order_no 获取订单详情。"""
    permission_classes = (IsAuthenticated,)
    serializer_class = OrderDetailSerializer
    lookup_field = 'order_no'
    lookup_url_kwarg = 'order_no'

    def get_queryset(self):
        return Order.objects.filter(
            user=self.request.user
        ).select_related('activity', 'product')

    def retrieve(self, request, *args, **kwargs):
        # 返回标准化信封（{code, message, data}），使前端与所有其他接口一致地
        # 读取 `res.data`。
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return success_response(data=serializer.data)


# ---------------------------------------------------------------------------
# 普通单幂等守卫：基于 Redis，避免幂等键落 MySQL。
# 受理时 SET seckill:idem_order:{idem_key} BUILDING NX ——
#   - 抢占成功('new')：负责建单，成功后覆盖为真实 order_no（保 TTL）。
#   - 抢占失败且值为 order_no('exists')：直接返回已建订单。
#   - 抢占失败且值为 BUILDING('building')：并发同 key 正在建单，短暂轮询等待。
# 建单失败（非命中）时 DEL 占位，允许同 key 顺序重试。
# ---------------------------------------------------------------------------
IDEM_ORDER_TTL = 60 * 60 * 24  # 幂等键有效期 24h


def _get_idem_conn():
    try:
        return get_redis_connection("default")
    except Exception:
        return None


def _claim_idem_order(idem_key):
    """抢占普通单幂等键。返回 (status, order_no)。
    status: 'new' 首次占用 / 'exists' 已建单(order_no) / 'building' 建单中。
    Redis 不可用时降级为 'new'（放行，依赖行锁；幂等键不落库故无兜底冲突）。"""
    conn = _get_idem_conn()
    if conn is None:
        return 'new', None
    key = f"seckill:idem_order:{idem_key}"
    if conn.set(key, "BUILDING", nx=True, ex=IDEM_ORDER_TTL):
        return 'new', None
    val = conn.get(key)
    if isinstance(val, bytes):
        val = val.decode()
    if val == "BUILDING":
        return 'building', None
    return 'exists', val


def _finish_idem_order(idem_key, order_no):
    """建单成功后把占位 BUILDING 覆盖为真实 order_no（仅当仍存在占位）。"""
    conn = _get_idem_conn()
    if conn is None:
        return
    key = f"seckill:idem_order:{idem_key}"
    try:
        conn.set(key, order_no, xx=True, ex=IDEM_ORDER_TTL)
    except Exception:
        pass


def _release_idem_order(idem_key):
    """建单失败（非幂等命中）时释放占位，允许同 key 顺序重试。"""
    conn = _get_idem_conn()
    if conn is None:
        return
    key = f"seckill:idem_order:{idem_key}"
    try:
        conn.delete(key)
    except Exception:
        pass


def _wait_idem_order(idem_key, user, timeout=0.5):
    """并发同 key 建单中：轮询等待其完成，返回已建订单或 None。"""
    conn = _get_idem_conn()
    if conn is None:
        return None
    key = f"seckill:idem_order:{idem_key}"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        val = conn.get(key)
        if isinstance(val, bytes):
            val = val.decode()
        if val and val != "BUILDING":
            return Order.objects.filter(order_no=val, user=user).first()
        if val is None:
            # 占位被释放（首建单失败）：不再等待，交由调用方重试。
            return None
        time.sleep(0.05)
    return None


class NormalOrderCreateView(APIView):
    """
    创建普通（非秒杀）订单，按商品原价购买。

    此路径为同步、简单的流程：验证商品、在行锁下扣减数据库库存，并创建订单。
    不涉及 Redis 库存操作、签名或异步队列——秒杀只是商品可选的一种折扣状态。
    幂等性由 Redis 键（seckill:idem_order:{idem_key}）守卫，而非数据库列（旧的唯一幂等列已被移除）。
    """
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = NormalOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product_id = serializer.validated_data['product_id']
        quantity = serializer.validated_data['quantity']
        # 幂等键：空字符串表示非幂等下单（由前端保证重试安全）。
        # 来自前端 idempotency_key 字段（与秒杀侧统一）；不写入 MySQL，改用 Redis
        # 守卫 seckill:idem_order:{idem_key}（NX 占位 + 建单后覆盖 order_no）。
        idem_key = serializer.validated_data.get('idempotency_key') or None
        user = request.user

        # 幂等守卫（Redis，不进 MySQL）：相同 idem_key 直接返回已建订单，
        # 避免卡顿重试 / 双重点击重复下单。并发同 key 由 NX 占位串行化。
        claimed = False
        if idem_key:
            status, order_no = _claim_idem_order(idem_key)
            if status == 'exists':
                existing = Order.objects.filter(
                    order_no=order_no, user=user
                ).first()
                if existing:
                    return success_response(
                        data=OrderDetailSerializer(existing).data,
                        message='订单已存在（幂等返回）',
                    )
            elif status == 'building':
                # 并发同 key 正在建单：短暂轮询等待其完成（普通单建单 < 数百 ms）。
                existing = _wait_idem_order(idem_key, user)
                if existing:
                    return success_response(
                        data=OrderDetailSerializer(existing).data,
                        message='订单已存在（幂等返回）',
                    )
                # 超时：首建单可能失败释放占位，或竞态未读到。释放后重抢占，
                # 回到 'new' 由本次负责建单；极端仍 'building' 也放行。
                _release_idem_order(idem_key)
                status, order_no = _claim_idem_order(idem_key)
                if status == 'exists':
                    existing = Order.objects.filter(
                        order_no=order_no, user=user
                    ).first()
                    if existing:
                        return success_response(
                            data=OrderDetailSerializer(existing).data,
                            message='订单已存在（幂等返回）',
                        )
            # status == 'new'：本次负责建单
            claimed = True

        # 风控：高频/异常下单频率滑窗；超阈值要求安全验证（验证码）。
        # 设备指纹来自 X-Device-Id 请求头（前端生成并持久化）。
        device_id = request.headers.get('X-Device-Id', '')
        captcha_token = serializer.validated_data.get('captcha_token') or None
        captcha_answer = serializer.validated_data.get('captcha_answer')
        if captcha_token and captcha_answer is not None:
            if verify_captcha(captcha_token, captcha_answer):
                reset_purchase_rate(user.pk, device_id)
            else:
                return error_response('验证码错误，请重试', code=400)
        elif not check_purchase_rate(user.pk, device_id):
            return error_response(
                '操作过于频繁，请完成安全验证后再试',
                code=429,
                data={'require_captcha': True},
            )

        try:
            product = Product.objects.get(
                pk=product_id, status=Product.StatusChoices.ACTIVE
            )
        except Product.DoesNotExist:
            if claimed:
                _release_idem_order(idem_key)
            return error_response('商品不存在或已下架', code=404)

        if product.stock <= 0:
            if claimed:
                _release_idem_order(idem_key)
            return error_response('商品暂时缺货', code=400)

        try:
            order_no = None
            with transaction.atomic():
                # 行锁保证同一商品不会被两个请求超卖。
                product = Product.objects.select_for_update().get(pk=product_id)

                if product.stock < quantity:
                    # 库存不足：本次受理不会建单，释放占位允许同 key 顺序重试。
                    if claimed:
                        _release_idem_order(idem_key)
                    return error_response('库存不足', code=400)

                Product.objects.filter(pk=product_id).update(
                    stock=F('stock') - quantity,
                    sales_count=F('sales_count') + quantity,
                )

                # 建单前生成 order_no（覆盖 save() 自动生成），保证与 Redis
                # 占位守卫写入的 order_no 一致，幂等返回必命中。
                order_no = Order.generate_order_no('NO')
                order = Order.objects.create(
                    order_type=Order.OrderType.NORMAL,
                    user=user,
                    product=product,
                    product_name=product.name,
                    product_image=product.image.name if product.image else '',
                    unit_price=product.original_price,
                    quantity=quantity,
                    total_amount=product.original_price * quantity,
                    status=Order.StatusChoices.PENDING,
                    # 幂等键：并发重复提交时因 unique 约束抛 IntegrityError，
                    # 在 except 中回滚本次扣减并返回已存在的订单。
                    order_no=order_no,
                )
        except IntegrityError:
            # 并发极端：order_no 唯一约束冲突（理论上 Redis NX 已拦截同 key，
            # 但跨 key 雪花碰撞等极小概率）。回查已存在订单返回，避免重复扣减。
            if claimed:
                _release_idem_order(idem_key)
            if order_no:
                existing = Order.objects.filter(order_no=order_no).first()
                if existing:
                    if idem_key:
                        _finish_idem_order(idem_key, existing.order_no)
                    return success_response(
                        data=OrderDetailSerializer(existing).data,
                        message='订单已存在（幂等返回）',
                    )
            return error_response('下单冲突，请稍后重试', code=409)

        # 建单成功：把 Redis 占位 BUILDING 覆盖为真实 order_no（保 TTL）。
        if idem_key and order_no:
            _finish_idem_order(idem_key, order_no)

        return success_response(
            data=OrderDetailSerializer(order).data,
            message='下单成功',
        )


class OrderPayView(APIView):
    """
    使用平台钱包（余额 / 平台资金）支付订单。

    余额在行锁下原子扣减，并写入一条对应的资金流水记录
    （``WalletTransaction``，type=PAYMENT）。第三方支付网关目前暂不在范围内。
    """
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_no):
        method = request.data.get('method', 'balance')
        if method != 'balance':
            return error_response('当前仅支持平台资金支付', code=400)

        try:
            order = Order.objects.get(order_no=order_no, user=request.user)
        except Order.DoesNotExist:
            return error_response('订单不存在', code=404)

        if not order.is_payable:
            status_display = dict(Order.StatusChoices.choices).get(order.status, order.status)
            return error_response(f'订单状态为{status_display}，无法支付', code=400)

        User = get_user_model()
        with transaction.atomic():
            # 行锁保证余额读-改-写的并发安全
            user = User.objects.select_for_update().get(pk=request.user.pk)

            if user.balance < order.total_amount:
                return error_response('账户余额不足，请先充值', code=400)

            user.balance = user.balance - order.total_amount
            user.save(update_fields=['balance'])

            order.status = Order.StatusChoices.PAID
            order.paid_at = timezone.now()
            order.payment_method = '平台资金'
            order.save(update_fields=['status', 'paid_at', 'payment_method', 'updated_at'])

            WalletTransaction.objects.create(
                user=user,
                order=order,
                tx_type=WalletTransaction.TxType.PAYMENT,
                amount=-order.total_amount,
                balance_after=user.balance,
                remark=f'支付订单 {order.order_no}',
            )

            # 仅将秒杀订单计入用户的秒杀统计。
            if order.order_type == Order.OrderType.SECKILL:
                user.seckill_count = F('seckill_count') + 1
                user.save(update_fields=['seckill_count'])

        return success_response(
            data=OrderDetailSerializer(order).data,
            message='支付成功'
        )


class OrderCancelView(APIView):
    """取消待支付订单并回补库存（并发安全）。"""
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_no):
        try:
            order = Order.objects.get(order_no=order_no, user=request.user)
        except Order.DoesNotExist:
            return error_response('订单不存在', code=404)

        is_seckill = order.order_type == Order.OrderType.SECKILL and order.activity_id

        # 行锁 + 事务 + 状态复核，避免与超时取消任务产生竞争导致重复回补库存。
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)

            if order.status != Order.StatusChoices.PENDING:
                return error_response('订单状态不允许取消', code=400)

            order.status = Order.StatusChoices.CANCELLED_USER
            order.save(update_fields=['status', 'updated_at'])

            # DB 库存回补在事务内；Redis 回补见事务外。
            if is_seckill:
                restore_stock(order.activity_id, order.user_id)
            elif order.product_id:
                Product.objects.filter(pk=order.product_id).update(
                    stock=F('stock') + order.quantity
                )

        # 事务外回补 Redis 库存（秒杀路径），避免事务内网络 IO 。
        # restore_limit=False：永久限额 —— 取消不恢复购买权，仅归还库存与已售。
        if is_seckill:
            from apps.seckill.services import SeckillService
            service = SeckillService()
            try:
                service.restore_deduct_with_tracking(
                    order.pk, order.activity_id, order.user_id
                )
            except Exception as redis_err:
                # Redis 不可用：加入待回补集合 + 派补偿任务异步重试。
                try:
                    service.mark_restore_pending(order.pk)
                except Exception:
                    pass
                import logging
                logging.getLogger(__name__).warning(
                    f"Redis restore_deduct 失败 (order={order.order_no}): {redis_err}; "
                    f"已派 retry_redis_restore 异步重试"
                )
                retry_redis_restore.delay(order.pk)

        return success_response(message='订单已取消')


class OrderAdminListView(generics.ListAPIView):
    """管理员：列出全部订单（支持筛选）。"""
    permission_classes = (IsAdminUser,)
    serializer_class = OrderDetailSerializer
    queryset = Order.objects.select_related('user', 'activity', 'product').all()

    def get_queryset(self):
        qs = super().get_queryset()
        status = self.request.query_params.get('status')
        if status:
            # `cancelled` 是一个虚拟分组，涵盖两种取消原因。
            if status == 'cancelled':
                qs = qs.filter(
                    status__in=[
                        Order.StatusChoices.CANCELLED_TIMEOUT,
                        Order.StatusChoices.CANCELLED_USER,
                    ]
                )
            else:
                qs = qs.filter(status=status)
        order_type = self.request.query_params.get('order_type')
        if order_type in (Order.OrderType.NORMAL, Order.OrderType.SECKILL):
            qs = qs.filter(order_type=order_type)
        activity_id = self.request.query_params.get('activity_id')
        if activity_id:
            qs = qs.filter(activity_id=activity_id)
        return qs
