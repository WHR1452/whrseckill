"""
秒杀项目的核心单元测试。

这些测试使用 SimpleTestCase（无需数据库），覆盖纯逻辑与可 mock 的部分：
雪花 ID 生成、订单号格式，以及 HMAC 签名令牌流程（含基于 mock Redis 的
一次性令牌强制校验）。
"""
import hashlib
import hmac
import time
from unittest import mock

import pytest

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from utils import sign
from utils.snowflake import generate_snowflake_id


class SnowflakeTests(SimpleTestCase):
    def test_unique_ids(self):
        ids = [generate_snowflake_id() for _ in range(10000)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_monotonic_increasing(self):
        ids = [generate_snowflake_id() for _ in range(1000)]
        self.assertEqual(ids, sorted(ids))


class OrderNoTests(SimpleTestCase):
    def test_order_no_format(self):
        from apps.orders.models import Order
        order_no = Order.generate_order_no()
        self.assertTrue(order_no.startswith('SK'), order_no)
        self.assertTrue(order_no[2:].isdigit(), order_no)


class _FakeRedisConn:
    """签名令牌校验所用的 Redis 连接的内存假实现。"""

    def __init__(self):
        self.used = set()

    def set(self, key, value, nx=False, ex=None):
        if nx:
            if key in self.used:
                return None
            self.used.add(key)
            return True
        self.used.add(key)
        return True


class SignTokenTests(SimpleTestCase):
    def setUp(self):
        # mock 掉秒杀 Redis 连接，使测试无需依赖真实运行的 Redis。
        self._conn = _FakeRedisConn()
        patcher = mock.patch(
            'django_redis.get_redis_connection', return_value=self._conn
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_generate_and_verify(self):
        data = sign.generate_sign_token(1, 2)
        self.assertIn('token', data)
        self.assertTrue(sign.verify_sign_token(data['token'], 1, 2))

    def test_wrong_user_rejected(self):
        data = sign.generate_sign_token(1, 2)
        self.assertFalse(sign.verify_sign_token(data['token'], 2, 2))

    def test_tampered_token_rejected(self):
        data = sign.generate_sign_token(1, 2)
        parts = data['token'].split(':')
        parts[0] = '999'  # 篡改内嵌的 user id
        self.assertFalse(sign.verify_sign_token(':'.join(parts), 1, 2))

    def test_expired_token_rejected(self):
        old_ts = str(int(time.time()) - 1000)
        payload = f"1:2:{old_ts}:deadbeef"
        signature = hmac.new(
            settings.SECKILL_SIGN_SECRET.encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()
        token = f"{payload}:{signature}"
        self.assertFalse(sign.verify_sign_token(token, 1, 2))

    def test_single_use(self):
        data = sign.generate_sign_token(1, 2)
        # 首次使用成功，重放则被拒绝。
        self.assertTrue(sign.verify_sign_token(data['token'], 1, 2))
        self.assertFalse(sign.verify_sign_token(data['token'], 1, 2))


class TestDetailStockMissing(TestCase):
    """
    回归测试：活动进行中（IN_PROGRESS）但 Redis 缺 stock_key 时，详情页
    必须返回 DB 真实库存，绝不能误报 0（「已抢光」）。

    复现路径（修复前会失败）：
      - get_detail_snapshot 把 stock_key=None 当 stock=0
      - 旧逻辑 `if snapshot['stock'] > 0 or status == IN_PROGRESS` 强制采用 0
      - 前端 available_stock<=0 -> '已抢光'
    """

    def test_detail_redis_key_missing_returns_db_stock(self):
        from datetime import timedelta

        from django.test import RequestFactory
        from django.utils import timezone
        from rest_framework.request import Request

        from apps.products.models import Product
        from apps.seckill.models import SeckillActivity
        from apps.seckill.services import SeckillService
        from apps.seckill.views import SeckillActivityDetailView

        product = Product.objects.create(
            name='回归测试商品', slug='regress-stock-missing', original_price='10.00',
        )
        now = timezone.now()
        activity = SeckillActivity.objects.create(
            title='回归测试活动',
            product=product,
            seckill_price='5.00',
            total_stock=10,
            available_stock=7,  # DB 有 7 件库存
            start_time=now - timedelta(minutes=1),
            end_time=now + timedelta(minutes=10),
            status=SeckillActivity.StatusChoices.IN_PROGRESS,
            limit_per_user=1,
        )

        calls = {'n': 0}

        def fake_snapshot(self, activity_id, user_id=None):
            calls['n'] += 1
            if calls['n'] == 1:
                # 首次读取：Redis 缺 stock_key（未预热 / 重启丢失）
                return {'stock': 0, 'sold': 0, 'user_bought': 0, 'stock_present': False}
            # 自愈重建后：Redis 已有库存（等于 DB 值）
            return {'stock': 7, 'sold': 0, 'user_bought': 0, 'stock_present': True}

        request = RequestFactory().get('/')  # Django 的 WSGIRequest（匿名请求）
        drf_request = Request(request)  # 包装为 DRF Request（含 query_params / user）

        with mock.patch.object(SeckillService, 'get_detail_snapshot', side_effect=fake_snapshot), \
                mock.patch.object(SeckillService, 'warm_up_activity', return_value=True), \
                mock.patch('apps.seckill.views.cache') as mock_cache:
            mock_cache.get.return_value = None  # 隔离真实 Redis 缓存，强制走实时逻辑
            view = SeckillActivityDetailView()
            view.setup(drf_request, pk=activity.pk)
            view.format_kwarg = None  # 绕过未走 dispatch 时缺失的类属性
            resp = view.retrieve(drf_request, pk=activity.pk)

        # 详情接口统一包裹 {code,message,data}，库存字段在 data 内层。
        assert resp.data['data']['available_stock'] == 7, resp.data
        assert resp.data['data']['sold_count'] == 0


@pytest.mark.django_db
class TestSeckillWarmupRedis:
    """需要真实 Redis 的预热/限购/版本号/懒加载回归（CI 无 Redis 时跳过）。"""

    @pytest.fixture(autouse=True)
    def redis_or_skip(self):
        from apps.seckill.services import SeckillService

        svc = SeckillService()
        try:
            svc.conn.ping()
        except Exception:
            pytest.skip('Redis 不可用，跳过预热相关回归测试')
        yield

    def _make_activity(self, available=10, limit=2):
        from datetime import timedelta

        from django.utils import timezone

        from apps.products.models import Product
        from apps.seckill.models import SeckillActivity

        product = Product.objects.create(
            name='warmup', slug='warmup-test', original_price='10.00'
        )
        now = timezone.now()
        return SeckillActivity.objects.create(
            title='warmup',
            product=product,
            seckill_price='5.00',
            total_stock=10,
            available_stock=available,
            start_time=now - timedelta(minutes=1),
            end_time=now + timedelta(minutes=10),
            status=SeckillActivity.StatusChoices.IN_PROGRESS,
            limit_per_user=limit,
        )

    def test_hash_limit_and_deduct(self):
        from apps.seckill.services import (
            SeckillService,
            SUCCESS,
            LIMIT_REACHED,
        )

        svc = SeckillService()
        a = self._make_activity(available=10, limit=2)
        assert svc.warm_up_activity(a, force=True)
        # 用户 1 买 2 次成功，第 3 次超限
        assert svc.try_purchase(a.pk, 1, 2) == SUCCESS
        assert svc.try_purchase(a.pk, 1, 2) == SUCCESS
        assert svc.try_purchase(a.pk, 1, 2) == LIMIT_REACHED
        # 用户 2 买 1 次成功
        assert svc.try_purchase(a.pk, 2, 2) == SUCCESS
        # Hash 限购：field=user_id 记录已购数
        assert int(svc.conn.hget(f'seckill:limit:{a.pk}', '1')) == 2
        assert int(svc.conn.hget(f'seckill:limit:{a.pk}', '2')) == 1
        # 主库存：3 次成功扣减 10 -> 7
        assert int(svc.conn.get(f'seckill:stock:{a.pk}')) == 7

    def test_version_cas_skips_stale(self):
        from apps.seckill.models import SeckillActivity
        from apps.seckill.services import SeckillService

        svc = SeckillService()
        a = self._make_activity(available=10, limit=2)
        assert svc.warm_up_activity(a, force=True)
        # 后台把 DB 库存调整为 5 并自增版本号
        SeckillActivity.objects.filter(pk=a.pk).update(
            available_stock=5, stock_version=5
        )
        a.refresh_from_db()
        # force=False + db 版本更高 -> 覆盖为 5
        assert svc.warm_up_activity(a, force=False)
        assert int(svc.conn.get(f'seckill:stock:{a.pk}')) == 5
        # 陈旧的低版本预热不应覆盖最新库存
        SeckillActivity.objects.filter(pk=a.pk).update(available_stock=99)
        assert svc.warm_up_activity(a, force=False)
        assert int(svc.conn.get(f'seckill:stock:{a.pk}')) == 5

    def test_ensure_warmed_rebuilds(self):
        from apps.seckill.services import SeckillService, READY_KEY

        svc = SeckillService()
        a = self._make_activity(available=10, limit=2)
        assert svc.warm_up_activity(a, force=True)
        svc.cleanup_activity(a.pk)  # 模拟 Redis 重启清空
        assert not svc.conn.exists(READY_KEY.format(activity_id=a.pk))
        # 懒加载预热（带分布式锁）重建 ready 标记
        assert svc.ensure_warmed(a.pk) is True
        assert svc.conn.exists(READY_KEY.format(activity_id=a.pk))

    def test_unprepared_code(self):
        from apps.seckill.services import SeckillService, UNPREPARED

        svc = SeckillService()
        a = self._make_activity(available=10, limit=2)
        svc.cleanup_activity(a.pk)  # 未预热
        # 直接下单应返回 UNPREPARED（-4），而非 SOLD_OUT（误报抢光）
        assert svc.try_purchase(a.pk, 1, 2) == UNPREPARED
