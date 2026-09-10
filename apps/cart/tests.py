"""
购物车模块测试：匿名加购、列表、明细删除、登录合并。

运行：pytest -q  （需可用 DB 与 Redis，见 pytest.ini 与 CI workflow）
"""
from rest_framework.test import APITestCase
from django.urls import reverse

from apps.users.models import User
from apps.products.models import Product, Category
from apps.cart.models import Cart


class CartAnonTests(APITestCase):
    """匿名（访客）购物车：必须携带 X-Guest-Token，否则拒绝。"""

    def setUp(self):
        self.category = Category.objects.create(name='cat', slug='cat')
        self.product = Product.objects.create(
            name='phone', slug='phone', original_price=100, stock=10,
            status='active', category=self.category,
        )
        self.guest = 'test-guest-token-001'
        self.add_url = reverse('cart-item-add')
        self.list_url = reverse('cart')

    def test_anon_add_requires_token(self):
        """无访客令牌的匿名加购应被拒绝（400）。"""
        r = self.client.post(self.add_url, {'product_id': self.product.id, 'quantity': 1}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_anon_add_and_list(self):
        """携带令牌可加购并能在列表中看到。"""
        r = self.client.post(
            self.add_url,
            {'product_id': self.product.id, 'quantity': 2},
            format='json', HTTP_X_GUEST_TOKEN=self.guest,
        )
        self.assertEqual(r.status_code, 200)
        item_id = r.data['data']['items'][0]['id']

        r = self.client.get(self.list_url, HTTP_X_GUEST_TOKEN=self.guest)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['data']['total_quantity'], 2)
        self.assertEqual(r.data['data']['items'][0]['id'], item_id)

    def test_delete_item_returns_200_not_405(self):
        """回归：items/<pk>/ 必须同时支持 PATCH 与 DELETE。

        修复前该路径被两个视图重复注册，URLconf 只命中 PATCH 视图，
        DELETE 请求返回 405「方法 DELETE 不被允许」，导致去支付后无法清购物车。
        """
        r = self.client.post(
            self.add_url,
            {'product_id': self.product.id, 'quantity': 1},
            format='json', HTTP_X_GUEST_TOKEN=self.guest,
        )
        item_id = r.data['data']['items'][0]['id']

        # PATCH 改数量
        r = self.client.patch(
            reverse('cart-item-detail', args=[item_id]),
            {'quantity': 3}, format='json', HTTP_X_GUEST_TOKEN=self.guest,
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['data']['items'][0]['quantity'], 3)

        # DELETE 删除明细（修复前此处 405）
        r = self.client.delete(
            reverse('cart-item-detail', args=[item_id]),
            HTTP_X_GUEST_TOKEN=self.guest,
        )
        self.assertEqual(r.status_code, 200, 'DELETE 应返回 200，而非 405')
        self.assertEqual(r.data['data']['total_quantity'], 0)


class CartMergeTests(APITestCase):
    """登录后把访客购物车合并进账号（核心需求回归）。"""

    def setUp(self):
        self.category = Category.objects.create(name='cat2', slug='cat2')
        self.product = Product.objects.create(
            name='phone2', slug='phone2', original_price=100, stock=10,
            status='active', category=self.category,
        )
        self.guest = 'test-guest-token-merge-001'

    def _login(self, username, password):
        User.objects.create_user(username=username, password=password)
        r = self.client.post(
            reverse('token_obtain_pair'),
            {'username': username, 'password': password}, format='json',
        )
        self.assertEqual(r.status_code, 200)
        token = r.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

    def test_anon_cart_merges_into_account_on_login(self):
        """匿名加购 -> 登录 -> 合并：账号车含该商品，访客车被删除。"""
        # 1) 匿名加购
        r = self.client.post(
            reverse('cart-item-add'),
            {'product_id': self.product.id, 'quantity': 2},
            format='json', HTTP_X_GUEST_TOKEN=self.guest,
        )
        self.assertEqual(r.status_code, 200)

        # 2) 登录（拿 token，后续请求带 Authorization）
        self._login('cart_merge_user', 'Test@123456')

        # 登录前账号车应为空
        r = self.client.get(reverse('cart'))
        self.assertEqual(r.data['data']['total_quantity'], 0)

        # 3) 合并
        r = self.client.post(reverse('cart-merge'), {'guest_token': self.guest}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['data']['total_quantity'], 2)
        self.assertEqual(r.data['data']['items'][0]['product']['id'], self.product.id)

        # 4) 访客购物车应已删除（合并幂等前提）
        self.assertIsNone(Cart.objects.filter(guest_token=self.guest).first())

        # 5) 重复合并幂等：不再有访客车可合并，不应报错
        r = self.client.post(reverse('cart-merge'), {'guest_token': self.guest}, format='json')
        self.assertEqual(r.status_code, 200)
