# ============================================================
#  WhrSeckill Gunicorn 生产配置
#  文档：https://docs.gunicorn.org/en/stable/settings.html
# ============================================================
import multiprocessing
import os

# --- 基础配置 ---
bind = "0.0.0.0:8000"
# 单 worker：避免多进程下雪花 worker_id 碰撞（backend 用 SNOWFLAKE_WORKER_ID=1）；
# 普通订单号依赖雪花算法，多 worker 需各配不同 worker_id，这里统一单进程。
# 默认 4 worker × 8 线程 = 32 并发；可按宿主机 CPU 通过 GUNICORN_WORKERS / GUNICORN_THREADS 调整。
workers = int(os.environ.get("GUNICORN_WORKERS", 4))
# gthread：基于线程的 worker，适合存在 Redis / 秒杀 Lua 等 IO 密集接口。
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", 8))
timeout = 120
graceful_timeout = 30
# 与 nginx upstream keepalive 配合：worker 侧长连接保活时长。
# 过短（如 5）会导致 nginx 复用已被 gunicorn 关闭的连接 -> RST -> 502；
# 调大到 120 与 nginx keepalive 连接池协同（环境变量 GUNICORN_KEEPALIVE 可覆盖）。
keepalive = int(os.environ.get("GUNICORN_KEEPALIVE", "120"))

# --- 进程管理 ---
# 工作进程处理 N 请求后重启（防止内存泄漏）。
# 压测/高并发下若设过小会频繁重启 worker，nginx 反代撞上重启中的 worker 连接被拒 → 大量 502；
# 故默认 0（禁用自动重启，压测推荐）。生产防内存泄漏可设较大值如 10000（环境变量 GUNICORN_MAX_REQUESTS 覆盖）。
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "0"))
max_requests_jitter = 500      # 随机偏移，避免所有进程同时重启
preload_app = True            # 预加载应用，减少内存占用

# --- 日志 ---
accesslog = "-"               # 输出到 stdout（Docker 日志收集）
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")

# --- 安全 ---
limit_request_line = 8190
limit_request_fields = 100
limit_request_field_size = 8190

# --- 进程名 ---
proc_name = "whrseckill"

# --- 启动后钩子 ---
def when_ready(server):
    """服务就绪"""
    server.log.info("Server is ready. PID: %s", os.getpid())


def post_fork(server, worker):
    """每个 worker 进程 fork 后从 Redis worker_id 注册表领取全局唯一逻辑 id 并重建雪花生成器。

    为什么不能只改环境变量：preload_app=True 时 utils.snowflake._generator 已在 master
    进程用默认 SNOWFLAKE_WORKER_ID=1 建好，fork() 后所有子进程继承的是同一份 worker_id=1
    的生成器实例；post_fork 里再改 os.environ 来不及生效。因此这里直接在子进程内
    从注册表领取唯一逻辑 id 并 new 一个 SnowflakeIdGenerator 覆盖继承来的实例。

    注册表方案（见 utils.snowflake.allocate_worker_id）用 Redis SET NX EX 抢槽 +
    心跳续租，保证所有 gunicorn/celery 建单进程在 10bit 逻辑命名空间（1024 槽）内
    全局唯一，从根本上消除 worker_id 碰撞导致的 order_no 唯一键冲突。
    """
    import utils.snowflake as sf
    logical = sf.allocate_worker_id()
    sf.rebuild_generator(logical)
    sf.start_heartbeat(logical)
    # 自检：生成一个 ID 回解码，确认本 worker 的生成器确用专属 datacenter/worker（而非继承的 1）
    probe = sf._generator.next_id()
    probe_dc = (probe >> 17) & 0x1F
    probe_wid = (probe >> 12) & 0x1F
    server.log.info(
        "worker pid=%s logical_id=%s datacenter_id=%s worker_id=%s",
        worker.pid, logical, probe_dc, probe_wid,
    )
