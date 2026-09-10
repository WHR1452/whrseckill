-- 原子读取库存 + Stream 消费组 pending 数（用于对账）
-- 避免两次独立 Redis 调用之间的竞态导致误报漂移。
--
-- KEYS[1] = stock_key (seckill:stock:{activity_id})
-- ARGV[1] = stream_key (seckill:order:stream)
-- ARGV[2] = group_name (order-creators)
--
-- 返回值：
--   {stock, pending}
--   stock = Redis 当前库存
--   pending = Stream 消费组待 ACK 的消息数（在途订单）

local stock_key = KEYS[1]
local stream_key = ARGV[1]
local group_name = ARGV[2]

-- 读取库存
local stock = redis.call('GET', stock_key)
if stock == false then
    stock = 0
else
    stock = tonumber(stock)
end

-- 读取 Stream 消费组的 pending 数（待 ACK 的消息）
local pending = 0
local ok, groups = pcall(redis.call, 'XINFO GROUPS', stream_key)
if ok then
    for i, group in ipairs(groups) do
        if group.name == group_name then
            pending = group.pending
            break
        end
    end
end

return {stock, pending}
