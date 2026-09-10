from django.apps import AppConfig
from django.utils import timezone


class SeckillConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.seckill'
    verbose_name = '秒杀管理'

    def ready(self):
        # 系统启动预热：将即将开始（未来 10 分钟内）与进行中的活动库存加载进
        # Redis，避免启动后首次访问因缺 key 被拒/重试。ensure_warmed 内部带分布
        # 式锁，多进程/多实例启动安全；Redis 暂不可用时不阻断应用启动。
        from datetime import timedelta

        from apps.seckill.models import SeckillActivity
        from apps.seckill.services import SeckillService

        try:
            now = timezone.now()
            qs = SeckillActivity.objects.filter(
                status__in=[
                    SeckillActivity.StatusChoices.PUBLISHED,
                    SeckillActivity.StatusChoices.IN_PROGRESS,
                ],
                end_time__gt=now,
                start_time__lte=now + timedelta(minutes=10),
            )
            service = SeckillService()
            for activity in qs:
                try:
                    service.ensure_warmed(activity.pk)
                except Exception:
                    pass
        except Exception:
            # 启动预热失败（DB 未迁移 / Redis 不可用等）不阻断应用启动。
            pass
