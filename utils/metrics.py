"""
Prometheus 指标暴露。

业务关键事件（秒杀建单、熔断、库存漂移/补偿）在对应代码处 inc 计数；
/metrics 端点返回 Prometheus 文本格式。多 gunicorn worker 场景请在环境变量
设置 PROMETHEUS_MULTIPROC_DIR（见 docker-compose 注释），以聚合各进程指标。
"""
import os

from django.http import HttpResponse
from prometheus_client import (
    Counter,
    CollectorRegistry,
    generate_latest,
    CONTENT_TYPE_LATEST,
    multiprocess,
)

SECKILL_ORDERS = Counter('seckill_orders_total', '成功创建的秒杀订单总数')
SECKILL_CIRCUIT_OPEN = Counter('seckill_circuit_open_total', '秒杀熔断器打开次数')
STOCK_DRIFT = Counter('stock_drift_total', '库存漂移(Redis已扣/DB无库存)检测次数')
STOCK_COMPENSATED = Counter('stock_compensated_total', '库存补偿(回补Redis)次数')


def inc_seckill_order():
    SECKILL_ORDERS.inc()


def inc_circuit_open():
    SECKILL_CIRCUIT_OPEN.inc()


def inc_stock_drift():
    STOCK_DRIFT.inc()


def inc_stock_compensated():
    STOCK_COMPENSATED.inc()


def metrics_view(request):
    """Prometheus /metrics 端点。"""
    if os.environ.get('PROMETHEUS_MULTIPROC_DIR'):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        data = generate_latest(registry)
    else:
        data = generate_latest()
    return HttpResponse(data, content_type=CONTENT_TYPE_LATEST)
