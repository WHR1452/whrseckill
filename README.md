# WHR Seckill · 高并发电商秒杀系统

> 一个基于 Django + Redis + Celery + Vue3 的高并发秒杀平台，重点解决**高并发下不超卖、不丢单、防刷**三大问题。

<p align="center">
  <img src="https://img.shields.io/badge/Django-4.2-092E20?style=flat-square&logo=django&logoColor=white" alt="Django">
  <img src="https://img.shields.io/badge/DRF-3.14-092E20?style=flat-square&logo=django&logoColor=white" alt="DRF">
  <img src="https://img.shields.io/badge/Redis-7-DC382D?style=flat-square&logo=redis&logoColor=white" alt="Redis">
  <img src="https://img.shields.io/badge/Celery-5.3-37814A?style=flat-square&logo=celery&logoColor=white" alt="Celery">
  <img src="https://img.shields.io/badge/MySQL-8.0-4479A1?style=flat-square&logo=mysql&logoColor=white" alt="MySQL">
  <img src="https://img.shields.io/badge/Vue-3.4-4FC08D?style=flat-square&logo=vuedotjs&logoColor=white" alt="Vue">
  <img src="https://img.shields.io/badge/Vite-5-646CFF?style=flat-square&logo=vite&logoColor=white" alt="Vite">
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="License">
</p>

---

## 项目亮点

- **原子防超卖**：Redis Lua 脚本把「查库存 → 查限购 → 扣库存 → 入队」四步合并为单条原子命令，杜绝并发竞态。
- **异步削峰**：扣库存成功后经 Redis Stream 队列异步建单，MySQL 只承接最终成交，扛住瞬时洪峰。
- **可靠消息**：Stream Consumer Group + XACK + XAUTOCLAIM，保证订单消息至少投递一次、不丢单。
- **幂等建单**：`order_no` 唯一键 + 数据库唯一约束（unique=True），消息重投也不重复下单。
- **订单闭环**：Celery 延迟任务实现「超时未支付自动取消」，配合事务 + 行锁安全回补库存。
- **多层防刷**：JWT 认证 + 接口限流（5 次/秒）+ HMAC 签名防重放 + 每人限购。
- **结果查询**：consumer 建单后将结果写入 Redis 缓存，前端以 `order_no` 短轮询 `GET /seckill/result/` 优先读缓存、回退查 DB，替代原 SSE 长连接，避免占用 Gunicorn 线程、压缩普通购物并发。
- **工程化**：雪花算法订单号、库存定时对账、分环境配置、Docker 一键部署、单元测试。

---

## 技术栈

| 层 | 技术 |
|----|------|
| Web 框架 | Django 4.2 + Django REST Framework |
| 认证 | SimpleJWT（双 token + 黑名单） |
| 缓存 / 库存 / 队列 | Redis 7（Lua 脚本、Stream、Pub/Sub） |
| 异步任务 | Celery 5.3 + Redis Broker + Flower 监控 |
| 数据库 | MySQL 8.0 |
| 前端 | Vue 3 + Pinia + Vue Router 4 + Element Plus + Axios + Vite |

---

## 架构图

```mermaid
flowchart LR
    subgraph Client["客户端"]
        FE[Vue3 前端]
    end

    subgraph Gateway["入口"]
        NG[Nginx 反代]
    end

    subgraph Backend["后端"]
        API[Django + DRF]
        SC[Seckill Consumer ×5]
        CW[Celery Worker]
        CB[Celery Beat]
    end

    subgraph Storage["存储"]
        R[(Redis)]
        M[(MySQL)]
    end

    FE -->|HTTP| NG
    NG -->|/api/ /admin/| API
    NG -->|/ 静态 / SPA| FE
    API -->|Lua 原子扣库存 + XADD| R
    R -->|Stream 订单队列| SC
    SC -->|幂等建单 bulk_create| M
    CB -->|定时 sync / 预热 / 对账| R
    CW -->|超时取消 / 库存回补| M
    SC -->|Pub-Sub 推送结果| R
    FE -->|轮询 GET /result/?order_no| NG
```

## 秒杀核心时序

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户
    participant F as 前端
    participant A as Django API
    participant R as Redis
    participant C as Celery
    participant M as MySQL

    U->>F: 点击「立即抢购」
    F->>A: GET /seckill/sign/{id} 获取签名 token
    A-->>F: 返回 HMAC 签名 token
    F->>A: POST /seckill/purchase/ 提交抢购
    A->>A: JWT 认证 + 限流 + 验签（一次性）
    A->>R: Lua 原子：扣库存 + 查限购 + XADD 入队
    R-->>A: 成功 / 售罄 / 限购
    A-->>F: 抢购成功，订单创建中
    F->>A: 轮询 GET /seckill/result/{id}/?order_no=<order_no>
    CB->>R: 定时触发消费 Stream
    C->>R: XREADGROUP 读取订单消息
    C->>M: 幂等建单（order_no 去重）
    C->>M: 写入 Order 行（建单成功，order_no 唯一）
    F->>A: 轮询命中 completed（DB 为真相源）
    A-->>F: 返回 order_no，跳转支付页
    F->>U: 跳转订单支付页
    C->>C: 5 分钟未支付 → 取消 + 回补库存
```

---

## 快速开始

### 前置要求

- Python 3.11+
- Node.js 18+
- MySQL 8.0+
- Redis 7.0+

### 方式一：Docker 一键启动（推荐）

```bash
docker compose up -d --build
```

一条命令启动 MySQL、Redis、Web、Celery Worker、Celery Beat、Seckill Consumer（Stream 常驻消费者 5 实例）、Flower、前端、Nginx 九个服务。

- 前端页面：http://localhost
- 后端 API：http://localhost/api/v1/（经 Nginx 反代到 Gunicorn）
- Flower 监控：`docker compose run -p 127.0.0.1:5555:5555 flower`

### 方式二：本地手动启动

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv venv
venv\Scripts\activate          # Windows（Linux/macOS 用 source venv/bin/activate）
pip install -r requirements.txt

# 2. 配置环境变量
copy .env.example .env         # 修改数据库/Redis 连接

# 3. 初始化数据库
mysql -u root -p -e "CREATE DATABASE whrseckill CHARACTER SET utf8mb4;"
python manage.py migrate
python manage.py createsuperuser

# 4. 启动后端（三个终端）
python manage.py runserver
celery -A whrseckill worker -l info --concurrency=4
celery -A whrseckill beat -l info

# 5. 启动前端
cd frontend && npm install && npm run dev
```

---

## 项目结构

```
whrseckill/
├── apps/                        # 业务应用
│   ├── users/                   # 用户（注册/登录/资料）
│   ├── products/                # 商品（列表/详情/分类）
│   ├── seckill/                 # 秒杀核心
│   │   ├── services.py          # Redis 操作 + Lua 脚本 + Stream
│   │   ├── views.py             # 秒杀接口（签名/限流/扣库存/结果查询）
│   │   ├── tasks.py             # Celery 任务（建单/消费/取消/预热/对账）
│   │   └── models.py            # 秒杀活动模型
│   └── orders/                  # 订单（列表/支付/取消）
├── whrseckill/
│   ├── settings/                # 分环境配置（base/development/production）
│   └── celery.py                # Celery 配置
├── utils/                       # 通用工具（响应/分页/签名/限流/雪花算法）
├── utils/redis/seckill.lua            # Redis Lua 原子扣库存脚本
├── frontend/                    # Vue3 前端
├── scripts/                     # 辅助脚本（占位图生成等）
├── 00-study/                    # 技术栈学习手册
├── docker-compose.yml           # 一键部署
└── requirements.txt
```

---

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/auth/token/` | 登录获取 JWT |
| POST | `/api/v1/auth/token/refresh/` | 刷新 token |
| POST | `/api/v1/auth/register/` | 注册 |
| GET | `/api/v1/products/public/` | 商品列表 |
| GET | `/api/v1/products/public/{slug}/` | 商品详情（含秒杀活动） |
| GET | `/api/v1/seckill/activities/` | 秒杀活动列表 |
| GET | `/api/v1/seckill/activities/{id}/` | 活动详情（含实时库存） |
| GET | `/api/v1/seckill/sign/{id}/` | 获取签名 token |
| POST | `/api/v1/seckill/purchase/` | 提交秒杀请求 |
| GET | `/api/v1/seckill/result/{id}/` | 轮询订单结果（?order_no= 精确追踪） |
| GET | `/api/v1/orders/` | 我的订单 |
| POST | `/api/v1/orders/{order_no}/pay/` | 支付订单 |
| POST | `/api/v1/orders/{order_no}/cancel/` | 取消订单 |

统一响应格式：`{ "code": 200, "message": "success", "data": ... }`

---

## 关键设计说明

| 问题 | 解决方案 | 详见 |
|------|----------|------|
| 并发超卖 | Redis Lua 原子扣库存 + DB 乐观锁兜底 | `00-study/07-秒杀核心设计/02-防超卖与限购.md` |
| 流量洪峰 | Redis 挡在前面 + Stream 异步削峰 | `00-study/07-秒杀核心设计/01-高并发秒杀架构.md` |
| 丢单 / 重复 | Stream XACK 可靠投递 + order_no 幂等 | `00-study/04-Redis/04-Stream消息队列.md` |
| 库存回补竞态 | 事务 + 行锁 + 状态复检 | `00-study/06-MySQL/02-项目中的MySQL.md` |
| 恶意刷单 | 限流 + 签名 + 限购 | `00-study/07-秒杀核心设计/04-防刷与限流.md` |
| 库存漂移 | 定时对账任务 | `00-study/07-秒杀核心设计/03-幂等与最终一致性.md` |

---

## 测试

```bash
python manage.py test apps.seckill
```

覆盖雪花 ID 唯一性、订单号格式、签名 token 生成/校验/防重放等核心逻辑。

## 压测

使用 Locust 对 4 种链路进行梯度压测（100/200/400/600/800 并发，每轮 30s），跳过 Login 排除认证开销，库存 100 万 + 限购 10 万排除业务拒绝干扰。

| 场景 | 峰值 RPS | 最佳并发 | P50 | P95 | 失败率 |
|------|---------|---------|-----|-----|--------|
| 秒杀全链路（Sign→Purchase→Poll→建单完成） | **1,287** | 400 | 80ms | 230ms | 0% |
| 秒杀 Redis 减扣（Sign→Purchase，不轮询建单） | **1,127** | 100 | 31ms | 100ms | 0% |
| 混合链路（普通 + 秒杀 1:1 同时） | **787** | 200-400 | 56ms | 200ms | 3.5%-8.6% |
| 普通链路（浏览→加购→建单） | **627** | 400 | 140ms | 780ms | 14%-30% |

瓶颈分析：gunicorn 5 workers × 32 threads = 160 并发槽为系统天花板。秒杀链路经 Redis Lua 原子扣减 + Stream 异步建单，吞吐量远超普通链路的 DB 行锁同步写入。普通链路瓶颈在 AddToCart 的 `get_or_create` 行锁竞争。

详细数据与 CSV 明细见 `loadtest/results/`。

---

## License

MIT
