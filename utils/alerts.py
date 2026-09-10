"""
统一告警入口。

关键事件（超卖漂移、熔断触发、库存回补等）调用 ``alert`` 汇聚到 ``alerts``
logger，当前打到控制台 + 文件；后续可平滑接入 Sentry / 企业微信 Webhook /
邮件等（只需替换本模块实现，业务代码无需改动）。
"""
import logging

logger = logging.getLogger('alerts')


def alert(level: str, title: str, detail: str = '', **extra) -> None:
    """
    发送一条告警。

    :param level: debug/info/warning/error/critical
    :param title: 简短标题（如 'stock_drift'）
    :param detail: 详细描述
    :param extra: 附加结构化字段
    """
    msg = f'[{title}] {detail}'.strip()
    if extra:
        msg += f' | {extra}'
    getattr(logger, level, logger.warning)(msg)
