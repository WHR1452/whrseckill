"""
种子数据脚本（独立运行版，置于 deploy/seed/）。

将分类、商品、秒杀活动与管理员账号填充进数据库，并对秒杀活动调用
SeckillService.warm_up_activity(force=True) 把库存预热到 Redis，确保 seed
后无需等待 Celery Beat 即可直接秒杀。

用法：
    # 本地（项目根目录，venv 已激活，MySQL/Redis 已运行）
    python deploy/seed/seed_data.py

    # Docker 容器（backend service 名）
    docker compose exec backend python deploy/seed/seed_data.py

特性：
    - 幂等：重复执行不会重复创建，会按 slug / 用户名更新已有记录。
    - 管理员账号、口令可通过环境变量覆盖（见下方常量）。

环境变量（均可选）：
    SECKILL_SEED_ADMIN_USERNAME   默认 admin
    SECKILL_SEED_ADMIN_EMAIL      默认 admin@whrseckill.com
    SECKILL_SEED_ADMIN_PASSWORD   默认 Admin@123456
"""
import os
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

# 将项目根目录加入 sys.path（deploy/seed/seed_data.py -> 上两级为项目根）
BASE_DIR = Path(__file__).resolve().parent.parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'whrseckill.settings')

import django
django.setup()

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.products.models import Category, Product
from apps.seckill.models import SeckillActivity


# ---- 管理员默认值（可被环境变量覆盖）----
ADMIN_USERNAME = os.getenv('SECKILL_SEED_ADMIN_USERNAME', 'admin')
ADMIN_EMAIL = os.getenv('SECKILL_SEED_ADMIN_EMAIL', 'admin@whrseckill.com')
ADMIN_PASSWORD = os.getenv('SECKILL_SEED_ADMIN_PASSWORD', 'Admin@123456')

# ------------------------------------------------------------------
# 分类数据：(名称, slug, 描述)
# ------------------------------------------------------------------
CATEGORIES = [
    ('手机数码', 'phone-digital', '智能手机、平板、智能穿戴等数码产品'),
    ('电脑办公', 'computer-office', '笔记本、台式机、外设与办公设备'),
    ('家居家装', 'home-living', '家具、厨具、家纺与家居好物'),
    ('美妆护肤', 'beauty', '护肤、彩妆、香氛与个人护理'),
    ('食品生鲜', 'food-fresh', '零食、生鲜、饮料与滋补品'),
    ('服饰鞋包', 'fashion', '男女服饰、鞋靴、箱包与配饰'),
]

# ------------------------------------------------------------------
# 商品数据：(名称, slug, 分类slug, 原价, 库存, 描述)
# slug 必须为 ASCII（SlugField 限制），故使用英文短标识。
# ------------------------------------------------------------------
PRODUCTS = [
    # 手机数码
    ('旗舰5G手机 Pro', 'flagship-5g-phone-pro', 'phone-digital', '3999.00', 300,
     '骁龙旗舰芯，2K 直屏，5000mAh 长续航。'),
    ('真无线降噪耳机 Air', 'tw-earbuds-air', 'phone-digital', '899.00', 500,
     '主动降噪，30h 续航，低延迟游戏模式。'),
    ('智能手表 GT3', 'smart-watch-gt3', 'phone-digital', '1299.00', 200,
     '全天候血氧心率监测，AMOLED 大屏。'),
    ('平板电脑 Pad 11', 'tablet-pad-11', 'phone-digital', '2499.00', 150,
     '11 寸 144Hz 高刷，办公娱乐两用。'),
    # 电脑办公
    ('轻薄笔记本 Air 14', 'laptop-air-14', 'computer-office', '5299.00', 120,
     '14 寸 2.8K 屏，1.2kg 轻盈机身。'),
    ('机械键盘 K8', 'mech-keyboard-k8', 'computer-office', '399.00', 400,
     '热插拔轴体，RGB 背光，三模连接。'),
    ('高清显示器 27 寸', 'monitor-27-4k', 'computer-office', '1599.00', 180,
     '4K 分辨率，Type-C 一线连，护眼不闪。'),
    ('固态硬盘 1TB', 'ssd-1tb', 'computer-office', '599.00', 600,
     'NVMe 协议，顺序读取 3500MB/s。'),
    # 家居家装
    ('北欧布艺沙发', 'sofa-nordic', 'home-living', '2999.00', 80,
     '三人位科技布，拆洗方便，小户型友好。'),
    ('记忆棉枕头', 'pillow-memory', 'home-living', '129.00', 800,
     '慢回弹护颈，透气枕套可水洗。'),
    ('不粘炒锅 32cm', 'frypan-32', 'home-living', '199.00', 500,
     '麦饭石涂层，少油不粘，电磁炉通用。'),
    ('全棉四件套', 'bedding-set', 'home-living', '359.00', 300,
     '60 支长绒棉，亲肤裸睡级体验。'),
    # 美妆护肤
    ('保湿精华液 30ml', 'serum-30ml', 'beauty', '459.00', 400,
     '玻尿酸 + 烟酰胺，深层补水提亮。'),
    ('口红礼盒', 'lipstick-gift', 'beauty', '299.00', 350,
     '6 色哑光丝绒，礼盒装送人体面。'),
    ('氨基酸洗面奶', 'cleanser-amino', 'beauty', '89.00', 700,
     '温和洁面，敏感肌可用，泡沫绵密。'),
    ('防晒霜 SPF50', 'sunscreen-spf50', 'beauty', '139.00', 600,
     '清爽不油腻，全波段防护，户外必备。'),
    # 食品生鲜
    ('坚果零食大礼包', 'nuts-gift', 'food-fresh', '159.00', 900,
     '每日坚果 30 袋，营养丰富解馋。'),
    ('进口车厘子 2kg', 'cherry-2kg', 'food-fresh', '199.00', 250,
     'JJ 级大果，顺丰冷链，新鲜直达。'),
    ('精选咖啡豆 1kg', 'coffee-beans-1kg', 'food-fresh', '169.00', 400,
     '中度烘焙，坚果巧克力风味，现磨现享。'),
    ('有机山茶油 1L', 'tea-oil-1l', 'food-fresh', '119.00', 500,
     '物理压榨，零反式脂肪酸，烹饪凉拌皆宜。'),
    # 服饰鞋包
    ('纯棉卫衣', 'hoodie-cotton', 'fashion', '199.00', 600,
     '380g 重磅纯棉，宽松版型，男女同款。'),
    ('运动跑鞋', 'running-shoes', 'fashion', '499.00', 350,
     '回弹中底，透气网面，日常通勤跑步。'),
    ('真皮单肩包', 'leather-bag', 'fashion', '699.00', 150,
     '头层牛皮，大容量通勤，质感高级。'),
    ('羊毛围巾', 'wool-scarf', 'fashion', '159.00', 450,
     '100% 羊毛，亲肤保暖，秋冬搭配神器。'),
]

# ------------------------------------------------------------------
# 秒杀活动配置
# 每项：(商品slug, 折扣系数, 总库存, 每人限购, 时段类型)
#   时段类型：'active'  进行中（start=now-1h, end=now+23h, status=IN_PROGRESS）
#            'upcoming' 即将开始（start=now+10min, end=now+2h, status=PUBLISHED）
#            'ended'    已结束（start=now-48h, end=now-24h, status=ENDED）
# active / upcoming 的活动会在创建后预热到 Redis；ended 不预热。
# ------------------------------------------------------------------
SECKILLS = [
    ('flagship-5g-phone-pro', 0.55, 100, 1, 'active'),
    ('tw-earbuds-air', 0.45, 200, 2, 'active'),
    ('laptop-air-14', 0.60, 60, 1, 'active'),
    ('sofa-nordic', 0.50, 50, 1, 'active'),
    ('pillow-memory', 0.40, 300, 3, 'active'),
    ('serum-30ml', 0.50, 150, 2, 'active'),
    ('nuts-gift', 0.35, 400, 5, 'active'),
    ('hoodie-cotton', 0.50, 250, 2, 'active'),
    # 即将开始
    ('smart-watch-gt3', 0.55, 120, 1, 'upcoming'),
    ('cherry-2kg', 0.60, 100, 2, 'upcoming'),
    # 已结束
    ('frypan-32', 0.45, 80, 1, 'ended'),
    ('cleanser-amino', 0.40, 200, 3, 'ended'),
]


def seed_categories():
    print('填充商品分类 ...')
    for idx, (name, slug, desc) in enumerate(CATEGORIES, start=1):
        _, created = Category.objects.update_or_create(
            slug=slug,
            defaults={
                'name': name,
                'description': desc,
                'sort_order': idx,
                'is_active': True,
            },
        )
        print(f"  - {'创建' if created else '更新'} 分类：{name} ({slug})")
    print(f'  分类共 {Category.objects.count()} 个')


def seed_products():
    print('填充商品 ...')
    cat_cache = {c.slug: c for c in Category.objects.all()}
    for name, slug, cat_slug, price, stock, desc in PRODUCTS:
        category = cat_cache.get(cat_slug)
        _, created = Product.objects.update_or_create(
            slug=slug,
            defaults={
                'name': name,
                'description': desc,
                'original_price': price,
                'category': category,
                'status': Product.StatusChoices.ACTIVE,
                'stock': stock,
                'sales_count': 0,
            },
        )
        print(f"  - {'创建' if created else '更新'} 商品：{name} ¥{price} 库存{stock}")
    print(f'  商品共 {Product.objects.count()} 个')


def seed_admin():
    print('填充管理员账号 ...')
    User = get_user_model()
    if User.objects.filter(username=ADMIN_USERNAME).exists():
        print(f'  管理员 {ADMIN_USERNAME} 已存在，跳过创建')
        return
    User.objects.create_superuser(
        username=ADMIN_USERNAME,
        email=ADMIN_EMAIL,
        password=ADMIN_PASSWORD,
    )
    print(f'  已创建管理员：{ADMIN_USERNAME} / {ADMIN_EMAIL}')
    print(f'  默认口令为 {ADMIN_PASSWORD}，生产环境请务必修改！')


def seed_seckill_activities():
    print('填充秒杀活动并预热 ...')
    now = timezone.now()
    product_cache = {p.slug: p for p in Product.objects.all()}
    service = None
    try:
        from apps.seckill.services import SeckillService
        service = SeckillService()
    except Exception as exc:  # noqa: BLE001
        print(f'  无法初始化 SeckillService：{exc}（跳过预热）')

    for (prod_slug, discount, total_stock, limit, timing) in SECKILLS:
        product = product_cache.get(prod_slug)
        if product is None:
            print(f'  跳过：未找到商品 {prod_slug}')
            continue

        seckill_price = round(product.original_price * Decimal(str(discount)), 2)
        if timing == 'active':
            start = now - timedelta(hours=1)
            end = now + timedelta(hours=23)
            status = SeckillActivity.StatusChoices.IN_PROGRESS
        elif timing == 'upcoming':
            start = now + timedelta(minutes=10)
            end = now + timedelta(hours=2)
            status = SeckillActivity.StatusChoices.PUBLISHED
        else:  # ended
            start = now - timedelta(hours=48)
            end = now - timedelta(hours=24)
            status = SeckillActivity.StatusChoices.ENDED

        title = f'限时秒杀 | {product.name}'
        activity, created = SeckillActivity.objects.update_or_create(
            product=product,
            defaults={
                'title': title,
                'seckill_price': seckill_price,
                'total_stock': total_stock,
                'available_stock': total_stock,
                'limit_per_user': limit,
                'start_time': start,
                'end_time': end,
                'status': status,
                'description': f'精选好物 {product.name}，限时特惠 {int(discount * 100)} 折！',
            },
        )
        print(
            f"  - {'创建' if created else '更新'} 秒杀：{title} ¥{seckill_price} "
            f'库存{total_stock} 限购{limit} [{timing}]'
        )

        # 进行中 / 即将开始的活动预热到 Redis，已结束不预热
        if service is not None and timing in ('active', 'upcoming'):
            try:
                ok = service.warm_up_activity(activity, force=True)
                if ok:
                    print(f'      ↳ Redis 预热成功（库存 {total_stock}）')
                else:
                    print('      ↳ Redis 预热失败，请检查 Redis 连接')
            except Exception as exc:  # noqa: BLE001
                print(f'      ↳ 预热异常：{exc}')

    print(f'  秒杀活动共 {SeckillActivity.objects.count()} 个')


def main():
    print('开始填充种子数据 ...')

    # 幂等守卫：若库内已存在分类数据，视为已初始化，跳过整个种子导入，
    # 避免容器（docker compose up）每次重启都重复把秒杀库存/活动时间窗
    # 重置成「相对当前时刻」，从而打乱用户已秒杀的进度。
    # 需要强制重写（清库后重新灌入）请设置环境变量 SECKILL_SEED_FORCE=1。
    if not os.getenv('SECKILL_SEED_FORCE') and Category.objects.exists():
        print(
            '检测到已有分类数据，跳过种子导入。'
            '（如需强制重写请设置 SECKILL_SEED_FORCE=1 后重新运行本命令）'
        )
        return

    seed_categories()
    seed_products()
    seed_admin()
    seed_seckill_activities()
    print('✔ 种子数据填充完成。')
    print(
        '提示：秒杀活动库存已预热到 Redis；若 Redis 当时不可用，'
        '请确认 Redis 运行后重新执行本命令（幂等）。'
    )


if __name__ == '__main__':
    main()
