# WhrSeckill API 接口文档

> 项目：秒杀系统（Django 5 + DRF + SimpleJWT + Celery + Redis Stream + MySQL）
> 版本：v1（前缀 `/api/v1/`）

---

## 1. 基础信息

| 项 | 值 |
| --- | --- |
| API 基址 | `http://<host>/api/v1/` |
| 接口文档（Swagger UI） | `GET /api/schema/swagger-ui/` |
| OpenAPI Schema（JSON） | `GET /api/schema/` |
| 监控指标（Prometheus） | `GET /metrics/` |
| 内容类型 | `application/json`（购物车匿名令牌为自定义请求头） |
| 时间格式 | ISO 8601（`2026-08-27T10:00:00+08:00`），时区 `Asia/Shanghai` |

> 说明：除静态资源外，所有接口均返回 JSON。金额类字段（`original_price`、`seckill_price`、`unit_price`、`total_amount`、`balance`、`amount` 等）在 JSON 中一律为**字符串**（DRF 对 `Decimal` 的序列化约定），前端请按字符串或 `Number()` 处理。

---

## 2. 认证机制（JWT）

本项目使用 `djangorestframework-simplejwt`，默认认证类为 `JWTAuthentication`，请求头格式：

```
Authorization: Bearer <access_token>
```

### Token 时效（settings.SIMPLE_JWT）

| Token | 有效期 | 说明 |
| --- | --- | --- |
| access | 2 小时 | 访问令牌，过期需 refresh |
| refresh | 7 天 | 刷新令牌，`ROTATE_REFRESH_TOKENS=True`（刷新后旧 refresh 加入黑名单） |

### 登录 / 刷新（重要：非包裹结构）

`POST /api/v1/auth/token/` 与 `POST /api/v1/auth/token/refresh/` 返回的是 **simplejwt 原生结构**，**不带** `{code,message,data}` 包裹（其余业务接口均为包裹结构，见第 3 节）。

**登录请求**
```http
POST /api/v1/auth/token/
Content-Type: application/json

{ "username": "alice", "password": "alice1234" }
```

**登录响应（HTTP 200）**
```json
{
  "access": "<jwt-access-token>",
  "refresh": "<jwt-refresh-token>"
}
```

**刷新请求**
```http
POST /api/v1/auth/token/refresh/
Content-Type: application/json

{ "refresh": "<jwt-refresh-token>" }
```

**刷新响应（HTTP 200）**
```json
{
  "access": "<新的 access>",
  "refresh": "<新的 refresh>（开启旋转后一并返回）"
}
```

> 路由说明：用户模块（`apps.users.urls`）被同时挂载到 `/api/v1/auth/` 与 `/api/v1/users/` 两个前缀下，二者**等价**。下文统一以 `/api/v1/auth/...` 或 `/api/v1/users/...` 书写，可互换。

---

## 3. 统一响应格式

### 3.1 成功响应

业务成功一律使用 `success_response`（或 `created_response`），结构：

```json
{
  "code": 200,
  "message": "success",
  "data": { }
}
```

- 创建类接口 `code=201`，`message="created"`。
- 列表/分页接口 `data` 内嵌 `results` 与 `pagination`（见 3.3）。
- 空数据（如匿名空购物车）`data` 为具体对象（非 `null`），便于前端直接渲染。

### 3.2 错误响应

业务错误使用 `error_response`，结构（注意 **HTTP 状态码随错误类型变化**）：

```json
{
  "code": 400,
  "message": "库存不足",
  "data": null
}
```

框架异常（校验失败、未认证、越权等）由 `utils.exceptions.custom_exception_handler` 统一转换，同样为 `{code, message, data:null}`。

### 3.3 分页响应

列表接口使用 `utils.pagination.StandardPagination`（`page_size=20`，可通过 `page_size` 覆盖，最大 100）：

```json
{
  "code": 200,
  "message": "success",
  "data": {
    "results": [ { }, { } ],
    "pagination": {
      "total": 24,
      "page": 1,
      "page_size": 20,
      "total_pages": 2
    }
  }
}
```

分页查询参数：`page`（页码，从 1 起）、`page_size`（每页条数，1–100，默认 20）。

### 3.4 错误码表

| HTTP | code | 触发场景 |
| --- | --- | --- |
| 400 | 400 | 参数校验失败 / 业务拒绝（库存不足、验证码错误、活动未开始等） |
| 401 | 401 | 未携带或令牌失效（`Authorization` 缺失/过期） |
| 403 | 403 | 无权限（非 staff 访问 admin、签名失败、账号被限制秒杀） |
| 404 | 404 | 资源不存在 |
| 409 | 409 | 并发下单冲突（唯一约束冲突，已回滚扣减） |
| 429 | 429 | 触发限流（见第 5 节）或风控要求安全验证（`data.require_captcha=true`） |
| 500 | 500 | 服务器内部错误（如 Redis 不可用导致扣减失败） |
| 503 | 503 | 秒杀链路熔断（连续故障） |

---

## 4. 权限模型

| 权限类 | 含义 | 适用接口 |
| --- | --- | --- |
| `AllowAny` | 匿名可访问 | 注册、登录、购物车全部（匿名需带 `X-Guest-Token`） |
| `IsAuthenticated` | 必须登录 | 个人资料、钱包、订单、秒杀下单/结果、购物车合并 |
| `IsAuthenticatedOrReadOnly` | 匿名只读、写需登录 | 商品列表/详情、秒杀活动列表/详情 |
| `HasSeckillPermission` | 登录且账号未被封禁 | 秒杀下单（叠加在 `IsAuthenticated` 上） |
| `IsAdminUser` | `is_staff=True` | 全部 `*admin*` 管理端点 |

---

## 5. 限流（Throttle）

全局默认（`REST_FRAMEWORK.DEFAULT_THROTTLE_RATES`）：

| 范围 | 速率 | 适用 |
| --- | --- | --- |
| anon | 100/hour | 匿名请求（如商品/秒杀浏览） |
| user | 1000/hour | 已登录用户全部请求 |
| seckill | 5/second | 仅 `POST /api/v1/seckill/purchase/`（每用户） |
| login | 5/minute | 仅登录接口（防爆破，叠加在 anon 之上） |

超出限流返回 HTTP 429（包裹结构，`code=429`）。风控超频下单会返回 `data: {"require_captcha": true}`，前端需先 `GET /captcha/` 取挑战并作答后重试。

---

## 6. 接口详情

### 6.1 认证与用户（`/api/v1/auth/` 或 `/api/v1/users/`）

#### 6.1.1 注册
```
POST /api/v1/auth/register/        权限：AllowAny
```
请求体：
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| username | string | 是 | 唯一，已存在返回 400 |
| email | string | 否 | |
| phone | string | 否 | |
| password | string | 是 | 至少 8 位（write_only） |
| password_confirm | string | 是 | 须与 password 一致 |

响应（HTTP 201，包裹）：
```json
{ "code": 201, "message": "注册成功", "data": { "id": 12, "username": "alice" } }
```

#### 6.1.2 登录
```
POST /api/v1/auth/token/          权限：AllowAny  限流：login 5/minute
```
请求体：`{ "username": "...", "password": "..." }`
响应：**原生结构** `{ "access": "...", "refresh": "..." }`（见第 2 节）。

#### 6.1.3 刷新令牌
```
POST /api/v1/auth/token/refresh/   权限：AllowAny
```
请求体：`{ "refresh": "..." }` → 响应 `{ "access": "...", "refresh": "..." }`

#### 6.1.4 个人资料
```
GET /api/v1/auth/profile/          权限：IsAuthenticated
```
响应 `data` 字段（UserSerializer）：
`id, username, email, phone, avatar, balance(字符串), seckill_count, date_joined, last_login`
（`balance`、`seckill_count`、`date_joined`、`last_login` 只读）

#### 6.1.5 支付方式列表
```
GET /api/v1/auth/payment-methods/  权限：IsAuthenticated
```
响应 `data` 为数组，示例：
```json
[
  { "method": "balance", "name": "平台资金", "enabled": true, "description": "使用账户余额支付" },
  { "method": "alipay", "name": "支付宝", "enabled": false, "description": "暂不支持" },
  { "method": "wechat", "name": "微信支付", "enabled": false, "description": "暂不支持" }
]
```
> 当前仅 `balance`（平台资金）可用，下单支付 `method` 只能传 `"balance"`。

#### 6.1.6 充值
```
POST /api/v1/auth/recharge/        权限：IsAuthenticated
```
请求体：`{ "amount": "100.00" }`（`amount` 为正数）
响应 `data`: `{ "balance": "100.00" }`

#### 6.1.7 资金流水
```
GET /api/v1/auth/transactions/     权限：IsAuthenticated
```
分页，响应 `data.results` 每条（WalletTransactionSerializer）：
`id, tx_type(recharge/payment/refund), tx_type_display, amount(字符串，正为收入负为支出), balance_after(字符串), remark, order_no(关联订单号), created_at`

#### 6.1.8 安全验证挑战（验证码）
```
GET /api/v1/auth/captcha/          权限：IsAuthenticated
```
响应 `data`：`{ "token": "<签名挑战串>", "question": "3 + 7 = ?" }`
校验时把 `token` + 用户输入答案传回下单接口（`captcha_token` + `captcha_answer`）。

---

### 6.2 商品（`/api/v1/products/`）

#### 6.2.1 分类列表
```
GET /api/v1/products/categories/   权限：IsAuthenticatedOrReadOnly
```
响应 `data`（数组，非分页）：每个分类 `id, name, slug, description, sort_order, is_active, product_count`

#### 6.2.2 商品列表（公开）
```
GET /api/v1/products/public/       权限：IsAuthenticatedOrReadOnly  分页
```
查询参数：
| 参数 | 说明 |
| --- | --- |
| category | 分类 slug（精确匹配） |
| search | 商品名模糊匹配 |
| min_price / max_price | 按 `original_price` 区间筛选（字符串数字） |
| page / page_size | 分页 |

列表项字段（ProductListSerializer）：
`id, name, slug, image, original_price(字符串), category_name, status(active/inactive/draft), stock, sales_count, created_at, seckill_activity_id(可空), seckill_price(可空字符串)`
> `seckill_activity_id` / `seckill_price` 仅当该商品存在「进行中或 24h 内开抢」的秒杀活动时填充，供前端展示「去秒杀」入口。

#### 6.2.3 商品详情（公开）
```
GET /api/v1/products/public/<slug>/   权限：IsAuthenticatedOrReadOnly
```
响应 `data`（ProductDetailSerializer）：
`id, name, slug, description, image, original_price, category(分类id), category_name, status, stock, sales_count, created_at, updated_at, seckill_activities(数组，见下)`
`seckill_activities` 元素：`{ id, title, seckill_price, start_time, end_time, status, available_stock, limit_per_user }`（仅 PUBLISHED / IN_PROGRESS 活动，最多 5 条）。

#### 6.2.4 商品管理（admin）
```
GET    /api/v1/products/admin/        列表（分页，filter: status, category）
POST   /api/v1/products/admin/        创建
GET    /api/v1/products/admin/<pk>/   详情
PATCH  /api/v1/products/admin/<pk>/   局部更新
PUT    /api/v1/products/admin/<pk>/   全量更新
DELETE /api/v1/products/admin/<pk>/   删除
权限：IsAdminUser
```
请求/响应使用 `ProductAdminSerializer`（`fields='__all__'`），可写字段含：`name, slug, description, image, original_price, category, status, stock`（`sales_count`、`created_at`、`updated_at` 只读）。
创建/更新成功响应 `code=200/201`，`message` 为「商品创建成功 / 商品更新成功」。

---

### 6.3 秒杀（`/api/v1/seckill/`）

#### 6.3.1 秒杀活动列表（公开）
```
GET /api/v1/seckill/activities/       权限：IsAuthenticatedOrReadOnly  分页
```
查询参数：`filter=upcoming|ongoing|all`（默认 all）
列表项字段（SeckillActivityListSerializer）：
`id, title, product(商品id), product_name, product_image, seckill_price(字符串), original_price(字符串), discount(浮点折扣百分比), total_stock, available_stock, start_time, end_time, limit_per_user, status(draft/published/in_progress/ended/cancelled), is_active(布尔), description`
> 列表接口带 Redis 缓存（热点读，三防：穿透/击穿/雪崩），TTL 5s±抖动。

#### 6.3.2 秒杀活动详情（公开，实时库存）
```
GET /api/v1/seckill/activities/<pk>/  权限：IsAuthenticatedOrReadOnly
```
响应 `data`（SeckillActivityDetailSerializer）在列表字段基础上增加 `product_description, created_at, updated_at`，并注入实时字段：
- `available_stock`、`sold_count`：来自 Redis 实时库存（缺 key 时懒加载预热，再降级 DB）
- `user_purchase_count`：仅登录用户返回（已购件数）
- `server_time`：毫秒时间戳，供前端倒计时校准

> 详情接口带 2s 短缓存；缓存命中与未命中**均返回统一 `{code,message,data}` 包裹**，避免前端解析偶发空白。

#### 6.3.3 获取下单签名
```
GET /api/v1/seckill/sign/<activity_id>/   权限：IsAuthenticated
```
前置条件：账号 `is_active_for_seckill` 为真（未封禁）；活动状态为 `published` 或 `in_progress`。
响应 `data`：`{ "token": "<hmac签名串>", "timestamp": "<秒级时间戳>", "nonce": "<随机串>" }`
> `token` 为 HMAC 一次性签名（5 分钟内有效、防重放，使用后自动失效），下单时作为 `sign_token` 传入。每次调用生成随机 `nonce`，使同一账号同秒的并发请求获得唯一签名。

#### 6.3.4 秒杀下单
```
POST /api/v1/seckill/purchase/       权限：IsAuthenticated + HasSeckillPermission  限流：seckill 5/second
```
请求体：
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| activity_id | int | 是 | 活动 id |
| sign_token | string | 是 | 来自 6.3.3 的 `token` |
| idempotency_key | string | 否 | 幂等键（≤128），卡顿重试复用可防重复扣减；5 分钟窗口内同键仅受理一次 |
| captcha_token | string | 否 | 风控超频时必填 |
| captcha_answer | int | 否 | 验证码答案 |

业务校验顺序：签名校验 → 账号状态 → 风控频率 → 活动时间窗 → Redis Lua 原子扣减（含 Stream 入队）→ seckill-consumer 进程异步建单。
成功响应（HTTP 200，包裹）：
```json
{
  "code": 200,
  "message": "抢购成功",
  "data": { "activity_id": 5, "order_no": "SK<雪花ID>", "message": "抢购成功，正在创建订单...", "queue": true }
}
```
错误 `message` 示例：`签名验证失败`、`活动尚未开始/已结束`、`商品已抢光`、`每人限购N件，您已达到上限`、`活动预热中，请稍后重试`、`系统繁忙，请稍后重试`、`秒杀服务暂不可用`（503 熔断）。

#### 6.3.5 查询秒杀结果（前端短轮询，DB 为真相源）
```
GET /api/v1/seckill/result/<activity_id>/?order_no=<order_no>   权限：IsAuthenticated
```
- 推荐携带 `order_no`（来自 6.3.4 下单响应），后端按 `Order.order_no` **精确查本次受理的建单结果**，与同一活动的其它购买彻底解耦，限购 >1 也不会误报。
- 不传 `order_no` 时回退为「按 user+activity 聚合」查询（兼容限购 =1 场景）。

响应 `data` 三态之一：
- 成功：`{ "status": "completed", "order_id": "<order_no>", "order_status": "pending/paid", "order_no": "SK<雪花ID>", "stock_synced": true/false }`
- 处理中（已扣库存未建单）：`{ "status": "processing", "message": "订单创建中，请稍候..." }`
- 无记录：`{ "status": "none", "message": "暂无秒杀记录" }`

> `stock_synced` 表示该订单的库存/销量是否已由 Beat 定时任务同步至 MySQL（建单后短暂为 false，同步完成后为 true）。
> 前端实现：以 `order_no` 为柄、2s 间隔、最多 30 轮短轮询（替代原 SSE 长连接），每次毫秒级返回、不占用 Gunicorn 线程，普通购物并发不再被压缩。

#### 6.3.7 秒杀管理（admin）
```
GET    /api/v1/seckill/admin/activities/          列表（分页）
POST   /api/v1/seckill/admin/activities/          创建
GET    /api/v1/seckill/admin/activities/<pk>/     详情
PATCH  /api/v1/seckill/admin/activities/<pk>/     更新
DELETE /api/v1/seckill/admin/activities/<pk>/     删除
POST   /api/v1/seckill/admin/warmup/<activity_id>/  手动预热库存（force）
权限：IsAdminUser
```
创建请求体（SeckillActivityAdminSerializer，`fields='__all__'`，可写）：
`title, product(商品id), seckill_price, total_stock, available_stock, start_time, end_time, limit_per_user, status, description`
（`available_stock`、`created_at`、`updated_at` 只读）
预热响应 `data`: `{ "stock": <available_stock> }`，`message="库存预热成功"`。

---

### 6.4 订单（`/api/v1/orders/`）

#### 6.4.1 我的订单列表
```
GET /api/v1/orders/       权限：IsAuthenticated  分页
```
查询参数：
| 参数 | 说明 |
| --- | --- |
| order_type | `normal` / `seckill` |
| status | `pending`/`paid`/`cancelled_timeout`/`cancelled_user`/`refunded`；特殊值 `cancelled`（合并两种取消态） |

列表项（OrderListSerializer）：
`id, order_no, order_type(normal/seckill), order_type_display, product_name, product_image, unit_price(字符串), quantity, total_amount(字符串), status, activity_title(秒杀标题，可空), created_at, paid_at`

#### 6.4.2 各状态计数（角标）
```
GET /api/v1/orders/counts/   权限：IsAuthenticated
```
响应 `data`：`{ "all": 10, "pending": 3, "paid": 5, "cancelled": 2 }`

#### 6.4.3 普通下单（同步）
```
POST /api/v1/orders/normal/   权限：IsAuthenticated
```
请求体：
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| product_id | int | 是 | 上架商品 id |
| quantity | int | 否 | 默认 1 |
| idempotency_key | string | 否 | 幂等键（≤128）：卡顿重试复用，保证「一次购买意图→至多一个订单」；仅作 Redis 守卫键 `seckill:idem_order:{key}`（NX 占位 + 建单后覆盖 order_no），**不写入 MySQL** |
| captcha_token | string | 否 | 风控超频时必填 |
| captcha_answer | int | 否 | 验证码答案 |

流程：行锁扣 DB 库存 + 创建订单（`order_type=normal`，按原价）；`idempotency_key` 作 Redis 幂等守卫（`seckill:idem_order:{key}` NX 占位），不写 MySQL 唯一约束，并发重复提交由守卫拦截。
成功响应 `data`（OrderDetailSerializer，见 6.4.5）。

#### 6.4.4 订单详情
```
GET /api/v1/orders/<order_no>/   权限：IsAuthenticated（仅本人）
```
响应 `data`（OrderDetailSerializer）：
`id, order_no, order_type, order_type_display, user(用户id), username, activity(活动id,可空), activity_title, product(商品id,可空), product_name, product_image, unit_price, quantity, total_amount, status, payment_method, created_at, updated_at, paid_at`

#### 6.4.5 支付
```
POST /api/v1/orders/<order_no>/pay/   权限：IsAuthenticated
```
请求体：`{ "method": "balance" }`（当前仅支持平台资金）
校验：订单 `is_payable`（须 `pending`）；余额充足。成功后原子扣余额 + 写 `WalletTransaction(type=PAYMENT)` + 订单转 `paid`。秒杀订单成功还会累加 `seckill_count`。
响应 `data`（OrderDetailSerializer），`message="支付成功"`。余额不足返回 400「账户余额不足，请先充值」。

#### 6.4.6 取消订单
```
POST /api/v1/orders/<order_no>/cancel/   权限：IsAuthenticated
```
仅 `pending` 可取消；行锁 + 状态复核防与超时关单任务竞态。取消后回补 DB 库存（秒杀路径额外回补 Redis 限购额度，`restore_limit=False`）。响应 `message="订单已取消"`。

#### 6.4.7 全部订单（admin）
```
GET /api/v1/orders/admin/all/   权限：IsAdminUser  分页
```
查询参数：`status`、`order_type`、`activity_id`。返回 OrderDetailSerializer 列表（含 `user`/`username`）。

---

### 6.5 购物车（`/api/v1/cart/`）

> 设计：支持「未登录加购，登录后自动合并」。已登录按 `request.user` 定位；匿名按请求头 `X-Guest-Token`（或 body/query 的 `guest_token`）定位。全部接口 `AllowAny`，但匿名**必须携带 `X-Guest-Token`**，且改/删只作用于自身购物车（防越权）。

#### 6.5.1 购物车详情 / 清空
```
GET    /api/v1/cart/   权限：AllowAny
DELETE /api/v1/cart/   权限：AllowAny （清空明细，保留购物车行）
```
GET 响应 `data`（CartSerializer）：
`id, items(数组), total_quantity, total_amount(字符串), updated_at`
`items` 元素（CartItemSerializer）：`id, product(快照), quantity, selected, subtotal(字符串), created_at`
`product` 快照字段：`id, name, slug, image, original_price(字符串), stock, status`
匿名且无令牌时返回空车：`{ "id": null, "items": [], "total_quantity": 0, "total_amount": "0.00" }`

#### 6.5.2 加入购物车
```
POST /api/v1/cart/items/   权限：AllowAny
```
请求体：`{ "product_id": 1, "quantity": 1 }`（`quantity` 1–99，默认 1；仅允许上架商品）
匿名未带 `X-Guest-Token` 返回 400「缺少访客令牌，无法加入购物车」。
同商品重复加购为数量累加（上限 99，不新增行）。响应 `data` 为整个购物车快照，`message="已加入购物车"`。

#### 6.5.3 改数量 / 删除明细
```
PATCH  /api/v1/cart/items/<pk>/   权限：AllowAny
DELETE /api/v1/cart/items/<pk>/   权限：AllowAny
```
PATCH 请求体：`{ "quantity": 3 }`（`quantity<=0` 等价删除该明细）。响应 `data` 为购物车快照。
> 注意：`PATCH` 与 `DELETE` 共用同一 URL 与视图（`CartItemDetailView`），必须单视图注册，否则会 405（历史 bug 已修复）。

#### 6.5.4 登录后合并购物车
```
POST /api/v1/cart/merge/   权限：IsAuthenticated
```
请求体：`{ "guest_token": "<匿名期令牌>" }`（或请求头 `X-Guest-Token`）
流程：把访客车明细并入当前用户车（同商品数量累加，上限 99），随后删除访客车；幂等（无访客车时直接返回用户车）。响应 `data` 为合并后的用户购物车，`message="购物车已合并到账号"` / `"无访客购物车可合并"`。

---

### 6.6 管理与运维端点汇总

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/schema/` | 公开 | OpenAPI JSON |
| GET | `/api/schema/swagger-ui/` | 公开 | Swagger UI |
| GET | `/metrics/` | 公开 | Prometheus 指标 |
| GET/POST/PUT/PATCH/DELETE | `/api/v1/products/admin/...` | IsAdminUser | 商品 CRUD |
| GET/POST | `/api/v1/seckill/admin/activities/` | IsAdminUser | 秒杀活动 列表/创建 |
| GET/PATCH/DELETE | `/api/v1/seckill/admin/activities/<pk>/` | IsAdminUser | 秒杀活动 详情/更新/删除 |
| POST | `/api/v1/seckill/admin/warmup/<activity_id>/` | IsAdminUser | 手动预热库存 |
| GET | `/api/v1/orders/admin/all/` | IsAdminUser | 全部订单 |

---

## 7. 典型业务流程示例

### 7.1 普通购物（匿名加购 → 登录合并 → 下单 → 支付）

```bash
# 1) 匿名浏览商品（无需登录）
curl http://<host>/api/v1/products/public/

# 2) 匿名加入购物车（前端需在 localStorage 生成 guest_token 并带请求头）
curl -X POST http://<host>/api/v1/cart/items/ \
  -H "Content-Type: application/json" \
  -H "X-Guest-Token: <uuid>" \
  -d '{"product_id": 1, "quantity": 2}'

# 3) 用户登录，拿到 access
TOKEN=$(curl -s -X POST http://<host>/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"alice1234"}' | python -c "import sys,json;print(json.load(sys.stdin)['access'])")

# 4) 登录后合并匿名购物车
curl -X POST http://<host>/api/v1/cart/merge/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"guest_token": "<uuid>"}'

# 5) 普通下单（带幂等键防重试重复）
curl -X POST http://<host>/api/v1/orders/normal/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"product_id": 1, "quantity": 2, "idempotency_key": "<uuid>"}'
# -> data.order_no

# 6) 支付（平台资金）
curl -X POST http://<host>/api/v1/orders/<order_no>/pay/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"method": "balance"}'
```

### 7.2 秒杀流程

```bash
# 1) 取签名（活动须 published/in_progress）
curl http://<host>/api/v1/seckill/sign/5/ -H "Authorization: Bearer $TOKEN"
# -> data.token

# 2) 下单（携带 sign_token；可带 idempotency_key 防重试）
curl -X POST http://<host>/api/v1/seckill/purchase/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"activity_id": 5, "sign_token": "<token>", "idempotency_key": "<uuid>"}'
# -> data.queue=true

# 3) 轮询订单结果（携带 order_no 精确追踪本次受理；DB 为真相源，不依赖推送）
curl "http://<host>/api/v1/seckill/result/5/?order_no=<上一步返回的 order_no>" -H "Authorization: Bearer $TOKEN"
# -> {status:"completed", order_id:"SK...", order_status:"pending"}
```

### 7.3 风控超频处理

下单返回 `code=429` 且 `data.require_captcha=true` 时：
```bash
# 取挑战
CAP=$(curl http://<host>/api/v1/auth/captcha/ -H "Authorization: Bearer $TOKEN")
# -> data.token, data.question（如 "3 + 7 = ?"）
# 重新下单并附 captcha_token + captcha_answer
curl -X POST http://<host>/api/v1/orders/normal/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_id":1, "captcha_token":"<token>", "captcha_answer":10}'
```

---

## 8. 备注

- 所有金额字段 JSON 中为**字符串**；布尔/枚举为原始值（`status` 为英文枚举串，部分接口另提供 `*_display` 中文展示字段）。
- 登录/刷新接口返回 **simplejwt 原生结构**（无 `code/message/data` 包裹），其余接口均为统一包裹结构，前端需分别处理。
- 秒杀库存强依赖 Redis（`seckill` 专用库），Redis 不可用时详情/下单有降级路径但功能受限。
- 订单 `order_no` 由雪花算法生成，普通订单前缀 `NO`、秒杀订单前缀 `SK`。
- 实时文档以 `/api/schema/swagger-ui/` 为准；本文件为静态整理，若接口变更请以源码 `apps/*/views.py` 与 `urls.py` 为准。
