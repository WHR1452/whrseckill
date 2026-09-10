"""
秒杀视图：活动列表、详情、带完整防护的抢购。

防护层：
1. 限流（SeckillRateThrottle —— 每用户 5 次/秒）
2. API 签名校验（HMAC 令牌）
3. Redis Lua 原子库存扣减
4. 经由 Celery 队列的异步建单
5. 重复抢购拦截
"""
import json
import logging
import time
from datetime import datetime

from django.core.cache import cache
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from utils.response import success_response, error_response
from utils.throttling import SeckillRateThrottle
from utils.permissions import HasSeckillPermission
from utils.sign import generate_sign_token, verify_sign_token
from utils.cache import cached_hot_list
from utils.circuit_breaker import CircuitBreaker
from utils.alerts import alert
from utils.metrics import inc_circuit_open
from utils.risk import (
    check_purchase_rate,
    verify_captcha,
    reset_purchase_rate,
)
from .models import SeckillActivity
from .services import SeckillService, SUCCESS, SOLD_OUT, LIMIT_REACHED, UNPREPARED
from .serializers import (
    SeckillActivityListSerializer,
    SeckillActivityDetailSerializer,
    SeckillPurchaseSerializer,
    SeckillActivityAdminSerializer,
)

logger = logging.getLogger(__name__)

# 秒杀下单链路熔断器：连续失败达阈值后短期熔断，返回友好提示而非雪崩。
SECKILL_BREAKER = CircuitBreaker('seckill-purchase', failure_threshold=5, cooldown=30)


class SeckillActivityListView(generics.ListAPIView):
    """
    列出秒杀活动。
    支持按状态与时间筛选。
    """
    # 浏览活动列表允许匿名（与商品一致：未登录可看，下单仍需登录鉴权）。
    permission_classes = (IsAuthenticatedOrReadOnly,)
    serializer_class = SeckillActivityListSerializer

    def get_queryset(self):
        qs = SeckillActivity.objects.filter(
            status__in=[
                SeckillActivity.StatusChoices.PUBLISHED,
                SeckillActivity.StatusChoices.IN_PROGRESS,
            ]
        ).select_related('product')

        # 筛选：即将开始、进行中、全部
        filter_type = self.request.query_params.get('filter', 'all')
        now = timezone.now()
        if filter_type == 'upcoming':
            qs = qs.filter(start_time__gt=now)
        elif filter_type == 'ongoing':
            qs = qs.filter(start_time__lte=now, end_time__gte=now)

        return qs

    def list(self, request, *args, **kwargs):
        # 热点读路径：带三防（穿透/击穿/雪崩）的缓存读取（见 utils.cache）。
        cache_key = f"seckill:list:{request.META.get('QUERY_STRING', '')}"

        def generate():
            queryset = self.get_queryset()
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data).data
            serializer = self.get_serializer(queryset, many=True)
            return success_response(data=serializer.data).data

        data = cached_hot_list(
            cache_key, generate, base_ttl=5, jitter=5, empty_ttl=30
        )
        # 缓存降级（如 Redis 不可用）：直接读 DB 返回，保证可用性。
        if data is None:
            return Response(generate())
        return Response(data)


class SeckillActivityDetailView(generics.RetrieveAPIView):
    """
    获取秒杀活动详情，库存实时来自 Redis。
    """
    # 浏览活动详情允许匿名；视图内部已对匿名用户跳过 user_purchase_count 等私有字段。
    permission_classes = (IsAuthenticatedOrReadOnly,)
    serializer_class = SeckillActivityDetailSerializer
    queryset = SeckillActivity.objects.select_related('product').all()

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()

        # 短缓存（2s）：详情页库存非强实时场景可接受，进一步降 Redis 读压力。
        # 缓存降级（Redis 不可用）直接跳过，保证详情页始终可用。
        cache_key = f"seckill:detail:{instance.pk}"
        try:
            cached = cache.get(cache_key)
        except Exception:
            cached = None
        if cached is not None:
            # 缓存命中：下方 cache.set 存的是裸 serializer.data（未经 success_response 包裹）。
            # 必须与缓存未命中路径（success_response(data=data)）保持一致的
            # {code, message, data} 包裹结构，否则前端在 2s 缓存窗口内刷新会拿到
            # 裸对象、解析失败导致详情页空白。
            return success_response(data=cached)

        serializer = self.get_serializer(instance)
        data = serializer.data

        # 在单次 Redis pipeline 中读取实时库存 + 已售 + 用户已购数量
        # （此前是三次独立的往返请求）。
        service = SeckillService()
        user_id = request.user.pk if request.user.is_authenticated else None
        total = getattr(instance, 'total_stock', None)
        try:
            snapshot = service.get_detail_snapshot(instance.pk, user_id)
            if snapshot['stock_present']:
                # Redis 持有可信库存（含真售罄 stock=0），直接用。
                data['available_stock'] = snapshot['stock']
                data['sold_count'] = snapshot['sold']
            elif instance.available_stock > 0:
                # Redis 缺库存键（未预热 / Redis 重启 / key 过期）：绝不能当
                # 售罄。懒加载预热（分布式锁保证唯一拉取者从 DB 拉取），否则
                # 即便前端显示有货，下单 Lua 仍会因 Redis 无 stock_key 返回
                # UNPREPARED，功能完全不可用。
                try:
                    service.ensure_warmed(instance.pk)
                    rebuilt = service.get_detail_snapshot(instance.pk, user_id)
                    data['available_stock'] = rebuilt['stock']
                    data['sold_count'] = rebuilt['sold']
                except Exception:
                    logger.warning(f'秒杀详情 Redis 懒加载预热失败，降级 DB：activity={instance.pk}')
                    data['available_stock'] = instance.available_stock
                    data['sold_count'] = (total - instance.available_stock) if total else 0
            else:
                # DB 也无库存：降级 DB 真实库存（真实售罄）。
                data['available_stock'] = instance.available_stock
                data['sold_count'] = (total - instance.available_stock) if total else 0
            if request.user.is_authenticated:
                data['user_purchase_count'] = snapshot['user_bought']
        except Exception:
            # Redis 完全不可用：降级到 DB 库存，保证详情页可用（数值略滞后但安全）。
            logger.warning(f'秒杀详情 Redis 读取失败，降级 DB：activity={instance.pk}')
            data['available_stock'] = instance.available_stock
            data['sold_count'] = (total - instance.available_stock) if total else 0
            if request.user.is_authenticated:
                # 降级路径下无法安全读取 Redis，用户已购数回退为 0（不影响下单）。
                data['user_purchase_count'] = 0

        # 服务器时间（毫秒），用于客户端对倒计时进行时钟校准。
        data['server_time'] = int(timezone.now().timestamp() * 1000)

        try:
            cache.set(cache_key, data, timeout=2)
        except Exception:
            pass

        return success_response(data=data)


class SeckillSignView(APIView):
    """
    秒杀开始前获取签名令牌。
    客户端必须先调用本接口，再将令牌带入抢购请求。
    """
    permission_classes = (IsAuthenticated,)

    def get(self, request, activity_id):
        user = request.user

        if not user.is_active_for_seckill:
            return error_response('您的账号已被限制', code=403)

        try:
            activity = SeckillActivity.objects.get(pk=activity_id)
        except SeckillActivity.DoesNotExist:
            return error_response('活动不存在', code=404)

        if activity.status not in [
            SeckillActivity.StatusChoices.PUBLISHED,
            SeckillActivity.StatusChoices.IN_PROGRESS,
        ]:
            return error_response('活动未开始或已结束', code=400)

        token_data = generate_sign_token(user.pk, activity.pk)
        return success_response(data=token_data)


class SeckillPurchaseView(APIView):
    """
    秒杀抢购主入口。

    流程：
    1. 校验 API 签名（防篡改）
    2. 检查活动状态与时间窗口
    3. 通过 Redis Lua 原子扣减库存
    4. 推入 Celery 队列进行异步建单
    5. 返回队列位置 / 下单结果
    """
    permission_classes = (IsAuthenticated, HasSeckillPermission)
    throttle_classes = (SeckillRateThrottle,)  # 防刷：5/秒/用户

    def post(self, request):
        serializer = SeckillPurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        activity_id = serializer.validated_data['activity_id']
        sign_token = serializer.validated_data['sign_token']
        # 幂等键：空字符串表示未启用幂等（仍由 Lua per-user 限购兜底）。
        idem_key = serializer.validated_data.get('idempotency_key') or None
        user = request.user
        # 下单意图唯一标识：入队时即用「雪花订单号」作为全局唯一柄，
        # 同时充当 Stream 消息去重键、建单幂等键、前端轮询柄——order_no
        # 走 unique 约束天然幂等。
        # 幂等守卫（idem_key）已拦截重复提交，故同一受理只会入队一次，
        # order_no 不会被重复生成；取消后再次购买生成全新 order_no。
        from apps.orders.models import Order
        order_no = Order.generate_order_no('SK')

        # 1. 验证签名
        if not verify_sign_token(sign_token, user.pk, activity_id):
            return error_response('签名验证失败，请刷新页面重试', code=403)

        # 2. 检查用户状态
        if not user.is_active_for_seckill:
            return error_response('您的账号已被限制', code=403)

        # 2.5 风控：高频/异常下单频率滑窗；超阈值要求安全验证（验证码）。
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

        # 3. 解析活动信息。优先使用预热时写入的 Redis 缓存，
        #    以避免在这条热点路径上访问 DB；回退到 DB。
        service = SeckillService()
        info = service.get_activity_info(activity_id)
        if info:
            start_time = datetime.fromisoformat(info['start_time'])
            end_time = datetime.fromisoformat(info['end_time'])
            limit_per_user = int(info['limit_per_user'])
        else:
            try:
                activity = SeckillActivity.objects.get(pk=activity_id)
            except SeckillActivity.DoesNotExist:
                return error_response('活动不存在', code=404)
            start_time = activity.start_time
            end_time = activity.end_time
            limit_per_user = activity.limit_per_user

        # 4. 检查活动时间
        now = timezone.now()
        if now < start_time:
            return error_response('活动尚未开始', code=400)
        if now > end_time:
            return error_response('活动已结束', code=400)

        # 5. 通过单个 Redis Lua 脚本原子扣减库存并入队
        # 幂等守卫：同一 idem_key 在 5 分钟窗口内只允许一次真正下单。
        # 卡顿重试携带相同 key 会被直接拦截并返回「已接收」，前端继续走短轮询
        # 等待首次下单结果，避免重复扣减/重复入队。
        if idem_key:
            guard_key = f'seckill:idem:{idem_key}'
            if not service.conn.set(guard_key, '1', nx=True, ex=300):
                return success_response(
                    data={
                        'activity_id': activity_id,
                        'message': '请求已接收，正在创建订单...',
                        'queue': True,
                    },
                    message='重复提交已拦截（幂等守卫）',
                )

        # 熔断：Redis/秒杀链路连续故障达阈值后短期拒绝，避免雪崩。
        if not SECKILL_BREAKER.allow():
            if idem_key:
                service.conn.delete(guard_key)
            alert('warning', 'seckill_circuit_open',
                  f'activity={activity_id} user={user.pk}')
            inc_circuit_open()
            return error_response('秒杀服务暂不可用，请稍后再试', code=503)

        result = service.try_purchase(activity_id, user.pk, limit_per_user, order_no)

        if result == UNPREPARED:
            # 库存键未预热（Redis 重启 / 尚未加载）：触发懒加载预热，客户端稍后重试，
            # 而非当作「已抢光」。幂等键已建立时需释放，允许后续重试。
            if idem_key:
                service.conn.delete(guard_key)
            service.ensure_warmed(activity_id)
            return error_response('活动预热中，请稍后重试', code=409)
        if result == SOLD_OUT:
            if idem_key:
                service.conn.delete(guard_key)  # 真售罄，释放 key 允许后续重试
            return error_response('商品已抢光', code=400)
        if result == LIMIT_REACHED:
            if idem_key:
                service.conn.delete(guard_key)
            return error_response(f'每人限购{limit_per_user}件，您已达到上限', code=400)
        if result != SUCCESS:
            # SYSTEM_ERROR（Redis 故障）—— 切勿当作「已售罄」上报。
            # 记录失败，连续多次触发熔断；瞬时故障释放 key 允许重试。
            SECKILL_BREAKER.record_failure()
            if idem_key:
                service.conn.delete(guard_key)
            return error_response('系统繁忙，请稍后重试', code=500)
        # 成功扣减：记录成功，逐步闭合熔断器。
        SECKILL_BREAKER.record_success()

        # 订单请求已原子入队。建单由 seckill-consumer 进程持续消费 Stream，
        # create_order 按 order_no 幂等，消费周期内必达。
        
        # 上文已原子完成库存扣减并下发订单请求。        
        # 返回 order_no 作为前端轮询建单结果的精确追踪柄（即本次受理全局唯一 ID）。
        return success_response(
            data={
                'activity_id': activity_id,
                'order_no': order_no,
                'message': '抢购成功，正在创建订单...',
                'queue': True,
            },
            message='抢购成功'
        )


class SeckillResultView(APIView):
    """
    轮询秒杀结果。
    客户端在抢购后轮询本接口，以确认订单是否已创建。
    优先读 Redis 结果缓存（consumer 建单后 SET），缓存未命中再回退查 MySQL。
    """
    permission_classes = (IsAuthenticated,)

    def get(self, request, activity_id):
        order_no = request.query_params.get('order_no')
        if not order_no:
            # order_no 是本次受理的全局唯一 ID，也是本接口查询建单结果的唯一依据。
            # 正常流程前端必传（POST /purchase/ 返回值透传），缺失即调用方错误，
            return error_response('缺少 order_no 参数', code=400)

        service = SeckillService()

        # ── 快速路径：Redis 结果缓存命中 ──
        cached = service.get_result(order_no)
        if cached is not None:
            return success_response(data=cached)

        # ── 慢路径：缓存未命中，回退查 MySQL ──
        # 可能原因：Redis 重启丢失 / key 过期 / consumer 尚未建单
        from apps.orders.models import Order
        order = Order.objects.filter(
            order_no=order_no, user=request.user
        ).first()
        if order is not None:
            # 补偿写入缓存，后续轮询走快速路径
            service.set_result(
                order_no=order.order_no,
                status='completed',
                order_status=order.status,
                stock_synced=order.stock_synced,
            )
            return success_response(data={
                'status': 'completed',
                'order_id': order.order_no,
                'order_status': order.status,
                'stock_synced': order.stock_synced,
            })

        # 未建成：用限购计数区分「受理在途」与「从未受理」
        if service.get_user_purchase_count(activity_id, request.user.pk) > 0:
            return success_response(data={
                'status': 'processing',
                'message': '订单创建中，请稍候...',
            })
        return success_response(data={
            'status': 'none',
            'message': '暂无秒杀记录',
        })


class SeckillActivityAdminViewSet(generics.ListCreateAPIView):
    """管理端：列出并创建秒杀活动。"""
    permission_classes = (IsAdminUser,)
    serializer_class = SeckillActivityAdminSerializer
    queryset = SeckillActivity.objects.select_related('product').all()

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return success_response(data=serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        activity = serializer.save()
        return success_response(
            data=SeckillActivityDetailSerializer(activity).data,
            message='秒杀活动创建成功'
        )


class SeckillActivityAdminDetailView(generics.RetrieveUpdateDestroyAPIView):
    """管理端：检索、更新、删除秒杀活动。"""
    permission_classes = (IsAdminUser,)
    serializer_class = SeckillActivityAdminSerializer
    queryset = SeckillActivity.objects.select_related('product').all()

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return success_response(data=serializer.data)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(data=serializer.data, message='活动更新成功')

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.delete()
        return success_response(message='活动删除成功')


class SeckillWarmUpView(APIView):
    """
    管理端：手动预热某个秒杀活动（将库存加载进 Redis）。
    通常由 Celery Beat 自动完成，但本接口允许手动触发。
    """
    permission_classes = (IsAdminUser,)

    def post(self, request, activity_id):
        try:
            activity = SeckillActivity.objects.select_related('product').get(pk=activity_id)
        except SeckillActivity.DoesNotExist:
            return error_response('活动不存在', code=404)

        service = SeckillService()
        # 手动运维触发：用于紧急修复，强制重建 Redis 库存（忽略版本号保护）。
        success = service.warm_up_activity(activity, force=True)

        if success:
            # 若活动为草稿，则将其状态更新为已发布
            if activity.status == SeckillActivity.StatusChoices.DRAFT:
                activity.status = SeckillActivity.StatusChoices.PUBLISHED
                activity.save(update_fields=['status'])

            return success_response(
                data={'stock': activity.available_stock},
                message='库存预热成功'
            )
        return error_response('库存预热失败，请检查Redis连接', code=500)
