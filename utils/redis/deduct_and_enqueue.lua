-- 秒杀原子扣减库存 + 入队脚本
-- 在一个原子操作内完成库存检查、per-user 限购检查、库存扣减，
-- 并将下单请求写入 Redis Stream，消除竞态，避免漏单。
--
-- KEYS[1] = stock_key (seckill:stock:{activity_id})
-- KEYS[2] = limit_key (seckill:limit:{activity_id})
-- KEYS[3] = sold_key  (seckill:sold:{activity_id})
-- KEYS[4] = stream_key (seckill:order:stream)
-- KEYS[5] = ready_key (seckill:ready:{activity_id})
-- ARGV[1] = activity_id
-- ARGV[2] = user_id
-- ARGV[3] = limit_per_user
-- ARGV[4] = order_no (SK 前缀 + 雪花 ID)
--
-- 返回值：
--    1 = SUCCESS（扣减成功，已入队）
--   -1 = SOLD OUT（库存不足）
--   -2 = LIMIT REACHED（用户已达限购上限）
--   -3 = SYSTEM ERROR
--   -4 = UNPREPARED（未预热，需触发懒加载）

local stock_key = KEYS[1]
local limit_key = KEYS[2]
local sold_key = KEYS[3]
local stream_key = KEYS[4]
local ready_key = KEYS[5]
local activity_id = ARGV[1]
local user_id = ARGV[2]
local limit = tonumber(ARGV[3])
local order_no = ARGV[4]

-- 0. 预热检查：未预热（Redis 重启 / key 过期 / 尚未加载）返回 UNPREPARED，
--    由业务层触发懒加载预热并向客户端返回「稍后重试」，不可当作售罄。
if redis.call('GET', ready_key) ~= '1' then
    return -4  -- UNPREPARED
end

-- 1. 检查库存
local stock = tonumber(redis.call('GET', stock_key))
if stock == nil or stock <= 0 then
    return -1  -- SOLD OUT
end

-- 2. 检查用户限购（Hash: field=user_id, value=已购数量）
local bought = tonumber(redis.call('HGET', limit_key, user_id) or '0')
if bought >= limit then
    return -2  -- LIMIT REACHED
end

-- 3. 原子扣减库存
redis.call('DECRBY', stock_key, 1)
redis.call('HINCRBY', limit_key, user_id, 1)
redis.call('INCRBY', sold_key, 1)

-- 首次购买时设置限购 Hash 过期时间（24h，活动级整体过期）
if bought == 0 then
    redis.call('EXPIRE', limit_key, 86400)
end

-- 4. 将幂等建单请求入队到 Stream（同一原子操作）
-- order_no 由后端在入队时生成（SK 前缀 + 雪花），全局唯一；既作 Stream 去重键，
-- 又作建单幂等键与前端轮询柄（Order.order_no 有 unique 约束，天然幂等）。
-- 取消后再次购买生成全新 order_no，不会复用旧值命中已取消订单。
redis.call('XADD', stream_key, 'MAXLEN', '~', 100000, '*',
           'activity_id', activity_id,
           'user_id', user_id,
           'order_no', order_no)

return 1  -- SUCCESS
