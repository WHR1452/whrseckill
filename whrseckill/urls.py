"""
WhrSeckill 项目 URL 配置。
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from utils.metrics import metrics_view
from utils.health import health_view

urlpatterns = [
    path('admin/', admin.site.urls),

    # API 文档（OpenAPI / Swagger UI）
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/schema/swagger-ui/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),

    # 监控指标（Prometheus 抓取）
    path('metrics/', metrics_view, name='metrics'),

    # 健康检查（Docker / K8s 探针，轻量不依赖 DB/Redis）
    path('health/', health_view, name='health'),

    # API v1
    path('api/v1/auth/', include('apps.users.urls')),
    # 用户钱包/资金相关接口（支付、充值、流水）前端统一走 /users/ 前缀
    path('api/v1/users/', include('apps.users.urls')),
    path('api/v1/products/', include('apps.products.urls')),
    path('api/v1/seckill/', include('apps.seckill.urls')),
    path('api/v1/orders/', include('apps.orders.urls')),
    path('api/v1/cart/', include('apps.cart.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
