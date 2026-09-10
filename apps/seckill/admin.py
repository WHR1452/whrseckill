"""
秒杀模块后台管理配置。
"""
from django.contrib import admin
from .models import SeckillActivity


@admin.register(SeckillActivity)
class SeckillActivityAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'product', 'seckill_price', 'total_stock',
        'available_stock', 'start_time', 'end_time', 'status',
    )
    list_filter = ('status',)
    search_fields = ('title', 'product__name')
    list_editable = ('status',)
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('基本信息', {
            'fields': ('title', 'product', 'description', 'status')
        }),
        ('价格与库存', {
            'fields': ('seckill_price', 'total_stock', 'available_stock', 'limit_per_user')
        }),
        ('时间设置', {
            'fields': ('start_time', 'end_time')
        }),
    )
    actions = ['warm_up_selected']

    @admin.action(description='预热选中活动的库存到Redis')
    def warm_up_selected(self, request, queryset):
        from .services import SeckillService
        service = SeckillService()
        count = 0
        for activity in queryset.select_related('product'):
            if service.warm_up_activity(activity):
                count += 1
        self.message_user(request, f'成功预热 {count} 个活动的库存')
