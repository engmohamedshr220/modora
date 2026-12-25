from dataclasses import dataclass

from django.utils.crypto import salted_hmac
from redis import Redis
from redis.exceptions import RedisError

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


@dataclass(frozen=True)
class AdmissionDecision:
    allowed: bool
    retry_after: int


class RateLimitUnavailable(Exception):
    pass


class SharedRateLimiter:
    def __init__(self, url, namespace, hmac_salt):
        self.client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        self.namespace = namespace
        self.hmac_salt = hmac_salt

    def key(self, scope, value, *, group=None):
        digest = salted_hmac(self.hmac_salt, str(value)).hexdigest()
        if group:
            return f"{self.namespace}:{group}:{scope}:{digest}"
        return f"{self.namespace}:{scope}:{digest}"

    def admit(self, group, budgets):
        keys = [self.key(scope, value, group=group) for scope, value, _, _ in budgets]
        args = [number for _, _, limit, ttl in budgets for number in (limit, ttl)]
        try:
            retry = int(self.client.eval(ADMIT, len(keys), *keys, *args))
        except RedisError as error:
            raise RateLimitUnavailable from error
        return AdmissionDecision(allowed=not retry, retry_after=retry)
