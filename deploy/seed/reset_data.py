"""
重置为纯净种子集（清理压测/调试残留）。

删除所有非种子商品、秒杀活动、订单、分类，仅保留 seed_data.py 定义的
24 个商品、6 个分类、12 个秒杀活动与 admin 账号。删除不可逆，仅在确认
需要清空残留时运行。

用法：
    python deploy/seed/reset_data.py
    # 随后执行 seed_data.py 重新填充并预热
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'whrseckill.settings')

import django
django.setup()

from apps.products.models import Product, Category
from apps.seckill.models import SeckillActivity
from apps.orders.models import Order

SEED_PRODUCT_SLUGS = {
    'flagship-5g-phone-pro', 'tw-earbuds-air', 'smart-watch-gt3', 'tablet-pad-11',
    'laptop-air-14', 'mech-keyboard-k8', 'monitor-27-4k', 'ssd-1tb',
    'sofa-nordic', 'pillow-memory', 'frypan-32', 'bedding-set',
    'serum-30ml', 'lipstick-gift', 'cleanser-amino', 'sunscreen-spf50',
    'nuts-gift', 'cherry-2kg', 'coffee-beans-1kg', 'tea-oil-1l',
    'hoodie-cotton', 'running-shoes', 'leather-bag', 'wool-scarf',
}
SEED_CAT_SLUGS = {
    'phone-digital', 'computer-office', 'home-living',
    'beauty', 'food-fresh', 'fashion',
}


def main():
    print('重置前：', '商品', Product.objects.count(),
          '| 活动', SeckillActivity.objects.count(),
          '| 订单', Order.objects.count(),
          '| 分类', Category.objects.count())

    n_act = SeckillActivity.objects.exclude(
        product__slug__in=SEED_PRODUCT_SLUGS).count()
    SeckillActivity.objects.exclude(
        product__slug__in=SEED_PRODUCT_SLUGS).delete()
    print(f'  - 删除非种子秒杀活动：{n_act}')

    n_ord = Order.objects.count()
    Order.objects.all().delete()
    print(f'  - 删除订单（全部为调试订单）：{n_ord}')

    n_prod = Product.objects.exclude(slug__in=SEED_PRODUCT_SLUGS).count()
    Product.objects.exclude(slug__in=SEED_PRODUCT_SLUGS).delete()
    print(f'  - 删除非种子商品：{n_prod}')

    n_cat = Category.objects.exclude(slug__in=SEED_CAT_SLUGS).count()
    Category.objects.exclude(slug__in=SEED_CAT_SLUGS).delete()
    print(f'  - 删除非种子分类：{n_cat}')

    print('重置后：', '商品', Product.objects.count(),
          '| 活动', SeckillActivity.objects.count(),
          '| 订单', Order.objects.count(),
          '| 分类', Category.objects.count())
    print('✔ 残留已清理，请运行 seed_data.py 重新填充并预热种子。')


if __name__ == '__main__':
    main()
