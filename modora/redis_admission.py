# Each key has a fixed window anchored at its first accepted request.
ADMIT = """
local retry = 0
for i, key in ipairs(KEYS) do
    local count = tonumber(redis.call('GET', key) or '0')
    local limit = tonumber(ARGV[2*i-1])
    if count >= limit then
        retry = math.max(retry, redis.call('TTL', key), 1)
    end
end
if retry > 0 then return retry end
for i, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 then redis.call('EXPIRE', key, tonumber(ARGV[2*i])) end
end
return 0
"""
