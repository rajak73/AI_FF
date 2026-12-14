import hashlib
import hmac
import logging
from collections.abc import Callable

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.security import generate_otp

logger = logging.getLogger("otp")


class OTPRateLimitError(Exception):
    def __init__(self, message: str):
        self.message = message


class OTPInvalidError(Exception):
    pass


def _otp_key(phone_number: str) -> str:
    return f"otp:{phone_number}"


def _attempts_key(phone_number: str) -> str:
    return f"otp:attempts:{phone_number}"


def _number_rate_key(phone_number: str) -> str:
    return f"otp:rate:number:{phone_number}"


def _ip_rate_key(ip: str) -> str:
    return f"otp:rate:ip:{ip}"


def _hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode()).hexdigest()


async def incr_with_ttl(redis: Redis, key: str, ttl_seconds: int) -> int:
    """Atomically increment a fixed-window counter.

    `SET key 0 EX ttl NX` + `INCR` run in one MULTI/EXEC, so the key always
    gets its TTL even if the process dies right after — the old INCR-then-
    EXPIRE pair could leave a counter (and therefore a lockout) with no expiry.
    """
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(key, 0, ex=ttl_seconds, nx=True)
        pipe.incr(key)
        _set_result, count = await pipe.execute()
    return int(count)


async def check_code_with_attempt_limit(
    redis: Redis,
    code_key: str,
    attempts_key: str,
    candidate: str,
    hash_fn: Callable[[str], str],
    max_attempts: int,
    ttl_seconds: int,
) -> bool:
    """Verify a one-time code stored (hashed) at `code_key`.

    Every check uses up one attempt; after `max_attempts` wrong guesses the
    code is deleted so it can't be brute-forced within its TTL. A correct
    code is consumed with DELETE, and only the caller whose DELETE removed it
    succeeds, so the same code can't be redeemed twice concurrently.
    """
    stored_hash = await redis.get(code_key)
    if stored_hash is None:
        return False

    attempts = await incr_with_ttl(redis, attempts_key, ttl_seconds)
    if attempts > max_attempts:
        await redis.delete(code_key, attempts_key)
        return False

    if not hmac.compare_digest(str(stored_hash), hash_fn(candidate)):
        if attempts >= max_attempts:
            await redis.delete(code_key, attempts_key)
        return False

    deleted = await redis.delete(code_key)
    await redis.delete(attempts_key)
    return deleted == 1


class OTPService:
    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.settings = settings

    async def request_otp(self, phone_number: str, ip_address: str) -> str:
        """Generates and stores an OTP, enforcing both per-number and
        per-IP rate limits (US-1.1 AC2). Returns the raw OTP only for the
        dev-log-only path — a real SMS provider integration would send it
        and never return it to the caller.

        The IP limit is checked first so a throttled client can't keep
        burning a victim number's hourly quota (OTP lockout DoS).
        """
        ip_count = await incr_with_ttl(self.redis, _ip_rate_key(ip_address), 60)
        if ip_count > self.settings.otp_max_per_ip_per_minute:
            raise OTPRateLimitError("Too many OTP requests from this network. Try again later.")

        number_count = await incr_with_ttl(self.redis, _number_rate_key(phone_number), 3600)
        if number_count > self.settings.otp_max_per_number_per_hour:
            raise OTPRateLimitError("Too many OTP requests for this number. Try again later.")

        otp = generate_otp(self.settings.otp_length)
        await self.redis.set(_otp_key(phone_number), _hash_otp(otp), ex=self.settings.otp_ttl_seconds)
        # A fresh code gets a fresh set of attempts.
        await self.redis.delete(_attempts_key(phone_number))

        if self.settings.log_dev_codes:
            logger.info("DEV OTP for %s: %s", phone_number, otp)

        return otp

    async def verify_otp(self, phone_number: str, otp: str) -> bool:
        return await check_code_with_attempt_limit(
            self.redis,
            _otp_key(phone_number),
            _attempts_key(phone_number),
            otp,
            _hash_otp,
            self.settings.otp_max_verify_attempts,
            self.settings.otp_ttl_seconds,
        )
