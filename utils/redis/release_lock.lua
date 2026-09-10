-- 释放分布式锁（仅当锁值等于持有者 token 时才删除，防止误删他人锁）
--
-- KEYS[1] = 锁的 key
-- ARGV[1] = 持有者的 token
--
-- 返回值：
--   1 = 成功释放锁
--   0 = 锁不存在或 token 不匹配（非持有者）

if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
