"""
常驻 Redis Stream 消费者：支持单进程和多进程模式。

单进程模式（向后兼容）：
    python manage.py run_stream_consumer

多进程模式（各绑一个 CPU 核心）：
    python manage.py run_stream_consumer --instances=5 --cpuset-start=7

docker-compose 示例：
    seckill-consumer:
      build: .
      cpuset: "7-11"
      entrypoint: ["python", "manage.py", "run_stream_consumer", "--instances=5", "--cpuset-start=7"]
      restart: always

多进程模式下，每个子进程：
    1. 绑定到独立的 CPU 核心（os.sched_setaffinity）
    2. 从 Redis worker_id 池领取独立的雪花 worker_id（防止订单号碰撞）
    3. 运行独立的 while True 消费循环
    4. Redis Consumer Group 自动将消息分发到不同 consumer
"""
import logging
import os
import signal
import socket
import sys
import threading
import time

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = '常驻消费 Redis Stream 中的秒杀订单（支持多实例，SIGTERM 优雅退出）'

    def add_arguments(self, parser):
        parser.add_argument(
            '--block', type=int, default=1000,
            help='XREADGROUP BLOCK 毫秒数（默认 1000）',
        )
        parser.add_argument(
            '--count', type=int, default=500,
            help='每次 XREADGROUP 最大条数（默认 500）',
        )
        parser.add_argument(
            '--reclaim-count', type=int, default=100,
            help='每次 XAUTOCLAIM 最大条数（默认 100）',
        )
        parser.add_argument(
            '--instances', type=int, default=1,
            help='消费者实例数（默认 1，多实例时各绑独立核心）',
        )
        parser.add_argument(
            '--cpuset-start', type=int, default=None,
            help='多实例时起始 CPU 核心号（如 7，则实例 0/1/2 分别绑 7/8/9）',
        )

    def handle(self, *args, **options):
        self._block_ms = options['block']
        self._count = options['count']
        self._reclaim_count = options['reclaim_count']
        self._instances = options['instances']
        self._cpuset_start = options['cpuset_start']

        if self._instances > 1:
            self._run_multi_instance()
        else:
            self._run_single_instance()

    # ------------------------------------------------------------------
    # 单实例模式（向后兼容）
    # ------------------------------------------------------------------

    def _run_single_instance(self):
        self._shutdown = threading.Event()
        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT, self._handle_signal)

        self._init_snowflake()
        self._ensure_stream_group()

        consumer = f'{socket.gethostname()}-{os.getpid()}'
        self.stdout.write(
            f'Stream consumer started: {consumer} '
            f'(block={self._block_ms}ms, count={self._count})'
        )
        logger.info('Stream 消费者已启动: %s', consumer)

        self._run_loop(consumer)

        self.stdout.write('Stream consumer stopped.')
        logger.info('Stream 消费者已停止: %s', consumer)

    # ------------------------------------------------------------------
    # 多实例模式：fork N 个子进程，各绑一个 CPU 核心
    # ------------------------------------------------------------------

    def _run_multi_instance(self):
        if self._cpuset_start is None:
            self.stderr.write(
                '多实例模式需要 --cpuset-start 参数指定起始 CPU 核心'
            )
            sys.exit(1)

        self.stdout.write(
            f'Starting {self._instances} consumer instances on cores '
            f'{self._cpuset_start}-{self._cpuset_start + self._instances - 1}'
        )

        # 确保 stream + consumer group 存在（父进程执行一次）
        self._ensure_stream_group()

        # 存储子进程 PID
        self._children = {}
        self._shutdown = False

        # 注册信号处理
        signal.signal(signal.SIGTERM, self._handle_signal_parent)
        signal.signal(signal.SIGINT, self._handle_signal_parent)
        signal.signal(signal.SIGCHLD, self._handle_sigchld)

        # Fork 子进程
        for i in range(self._instances):
            pid = os.fork()
            if pid == 0:
                # 子进程
                self._run_child_process(i)
                os._exit(0)
            else:
                # 父进程
                core = self._cpuset_start + i
                self._children[pid] = {'index': i, 'core': core}
                self.stdout.write(
                    f'Forked consumer-{i} (pid={pid}) on core {core}'
                )

        # 父进程：监控子进程
        self._monitor_children()

    def _run_child_process(self, index: int):
        """子进程入口：绑定核心、领取 worker_id、运行消费循环。"""
        # 重置信号处理（子进程继承父进程的信号处理器）
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)

        # 1. 绑定 CPU 核心
        core = self._cpuset_start + index
        try:
            os.sched_setaffinity(0, {core})
            self.stdout.write(f'Consumer-{index} pinned to core {core}')
        except (AttributeError, OSError) as e:
            # Windows 或无权限时跳过
            self.stdout.write(f'Consumer-{index} cannot pin to core {core}: {e}')

        # 2. 关闭继承的 DB 和 Redis 连接（fork 后子进程共享父进程连接会导致错误）
        #    Django 会在下次查询时自动创建新连接
        from django.db import connections
        for conn in connections.all():
            conn.close()

        # 关闭 Redis 连接（SeckillService 内部使用 django-redis）
        from django.core.cache import caches
        try:
            cache = caches['default']
            if hasattr(cache, 'close'):
                cache.close()
        except Exception:
            pass
        self.stdout.write(f'Consumer-{index} closed inherited DB/Redis connections')

        # 3. 领取独立的雪花 worker_id（每个子进程一个，防止订单号碰撞）
        self._init_snowflake()

        # 4. 运行消费循环
        self._shutdown = threading.Event()
        signal.signal(signal.SIGTERM, lambda s, f: self._shutdown.set())
        signal.signal(signal.SIGINT, lambda s, f: self._shutdown.set())

        consumer = f'{socket.gethostname()}-{os.getpid()}'
        self.stdout.write(
            f'Consumer-{index} started: {consumer} on core {core}'
        )
        logger.info('消费者-%d 已启动: %s 绑定核心 %d', index, consumer, core)

        self._run_loop(consumer)

        self.stdout.write(f'Consumer-{index} stopped.')
        logger.info('消费者-%d 已停止', index)

    def _monitor_children(self):
        """父进程：监控子进程，任一子进程退出则终止全部。"""
        while not self._shutdown:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
                if pid > 0:
                    # 子进程退出
                    exit_code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1
                    child_info = self._children.pop(pid, {})
                    self.stderr.write(
                        f'Consumer-{child_info.get("index", "?")} (pid={pid}) '
                        f'exited with code {exit_code}'
                    )
                    # 任一子进程异常退出，终止全部
                    if exit_code != 0 or self._children:
                        self._terminate_all_children()
                        break
                else:
                    time.sleep(0.5)
            except ChildProcessError:
                # 所有子进程已退出
                break

    def _terminate_all_children(self):
        """终止所有子进程。"""
        for pid in list(self._children.keys()):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

        # 等待子进程退出
        for pid in list(self._children.keys()):
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass

        self._children.clear()

    def _handle_signal_parent(self, signum, frame):
        """父进程信号处理：转发 SIGTERM 给所有子进程。"""
        sig_name = signal.Signals(signum).name
        self.stdout.write(f'Parent received {sig_name}, shutting down all consumers...')
        logger.info('父进程收到 %s 信号，正在关闭', sig_name)
        self._shutdown = True
        self._terminate_all_children()

    def _handle_sigchld(self, signum, frame):
        """SIGCHLD 处理：子进程状态变化时唤醒 waitpid。"""
        pass

    # ------------------------------------------------------------------
    # 消费循环（单实例和多实例共用）
    # ------------------------------------------------------------------

    def _run_loop(self, consumer: str):
        from apps.seckill.services import SeckillService
        from apps.seckill.tasks import _process_stream_batch

        service = SeckillService()
        backoff = 1

        while not self._shutdown.is_set():
            try:
                processed = 0

                # 1. 新消息
                entries = service.consume_stream(
                    consumer, count=self._count, block=self._block_ms
                )
                if entries:
                    processed += _process_stream_batch(service, entries)

                # 2. 崩溃恢复
                stale = service.reclaim_pending(consumer, count=self._reclaim_count)
                if stale:
                    processed += _process_stream_batch(service, stale)

                if processed == 0 and not self._shutdown.is_set():
                    time.sleep(0.1)

                backoff = 1

            except ConnectionError as e:
                logger.warning('Redis 连接断开: %s — %ds 后重连', e, backoff)
                if self._shutdown.wait(backoff):
                    break
                backoff = min(backoff * 2, 30)
                try:
                    service = SeckillService()
                except Exception:
                    pass

            except Exception:
                logger.exception('消费循环异常 — %ds 后重试', backoff)
                if self._shutdown.wait(backoff):
                    break
                backoff = min(backoff * 2, 30)

    # ------------------------------------------------------------------
    # 初始化辅助
    # ------------------------------------------------------------------

    def _init_snowflake(self):
        """从 Redis worker_id 池领取独立的雪花 worker_id。"""
        import utils.snowflake as sf
        logical = sf.allocate_worker_id()
        sf.rebuild_generator(logical)
        sf.start_heartbeat(logical)
        logger.info('[stream-consumer] pid=%d 分配雪花 worker_id=%s', os.getpid(), logical)

    def _ensure_stream_group(self):
        from apps.seckill.services import SeckillService, ORDER_STREAM, ORDER_GROUP
        service = SeckillService()
        service.ensure_stream_group()
        logger.info('Stream 消费组已就绪: %s / %s', ORDER_STREAM, ORDER_GROUP)
