"""
订单接口测试：幂等下单、超时关单回补、登录限流。
运行：pytest -q  （需可用 DB 与 Redis；见 pytest.ini）
"""
from rest_framework.test import APITestCase
from django.urls import reverse

from apps.users.models import User
from apps.products.models import Product, Category
from apps.orders.models import Order
from apps.orders.tasks import cancel_normal_order_timeout


class NormalOrderFlowTests(APITestCase):
    def setUp(self):
        self.category = Category.objects.create(name='cat', slug='cat')
        self.product = Product.objects.create(
            name='phone', slug='phone', original_price=100, stock=10,
            status='active', category=self.category,
        )
        self.user = User.objects.create_user(username='tester', password='pw123456')
        self.client.force_authenticate(self.user)
        self.url = reverse('order-normal-create')

    def test_idempotent_normal_order(self):
        """相同 idempotency_key 重复提交只建一单、只扣一次库存。"""
        payload = {'product_id': self.product.id, 'quantity': 1, 'idempotency_key': 'idem-001'}
        r1 = self.client.post(self.url, payload, format='json')
        self.assertEqual(r1.status_code, 200)
        order_no = r1.json()['data']['order_no']

        r2 = self.client.post(self.url, payload, format='json')
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['data']['order_no'], order_no)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 9)  # 仅扣一次
        # 幂等键已不落 MySQL（改用 Redis 守卫），断言「同一 idem_key 只建一单」：
        # 两次提交返回同一 order_no，且该用户+该商品下仅有 1 条订单。
        self.assertEqual(
            Order.objects.filter(user=self.user, product=self.product).count(), 1
        )

    def test_timeout_cancel_restores_stock(self):
        """超时关单应回补商品库存（下单扣 + 关单补，净零变化）。"""
        payload = {'product_id': self.product.id, 'quantity': 2}
        r = self.client.post(self.url, payload, format='json')
        self.assertEqual(r.status_code, 200)
        order_no = r.json()['data']['order_no']
        order = Order.objects.get(order_no=order_no)

        # 下单已扣库存，刷新内存对象后再读取基准值
        self.product.refresh_from_db()
        stock_after_create = self.product.stock  # 应为 10 - 2 = 8

        cancel_normal_order_timeout(order.pk)

        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.StatusChoices.CANCELLED_TIMEOUT)
        self.assertEqual(self.product.stock, stock_after_create + 2)  # 回补 2 -> 10


class LoginThrottleTests(APITestCase):
    def test_login_throttled(self):
        """登录接口限流 5/min/IP：连续请求应触发 429（稳健断言，避免缓存残留 flaky）。"""
        from django.core.cache import cache
        try:
            cache.delete_pattern('throttle_login_*')
        except Exception:
            pass
        url = reverse('token_obtain_pair')
        statuses = []
        for _ in range(8):
            r = self.client.post(url, {'username': 'x', 'password': 'y'}, format='json')
            statuses.append(r.status_code)
        # 限流生效：请求流中出现了 429
        self.assertIn(429, statuses)
        # 且首个请求未被限流（说明是限流而非全局故障）
        self.assertNotEqual(statuses[0], 429)
