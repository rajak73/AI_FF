import hashlib
import logging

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


def _number_rate_key(phone_number: str) -> str:
    return f"otp:rate:number:{phone_number}"


def _ip_rate_key(ip: str) -> str:
    return f"otp:rate:ip:{ip}"


def _hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode()).hexdigest()


class OTPService:
    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.settings = settings

    async def request_otp(self, phone_number: str, ip_address: str) -> str:
        """Generates and stores an OTP, enforcing both per-number and
        per-IP rate limits (US-1.1 AC2). Returns the raw OTP only for the
        dev-log-only path — a real SMS provider integration would send it
        and never return it to the caller.
        """
        number_count = await self.redis.incr(_number_rate_key(phone_number))
        if number_count == 1:
            await self.redis.expire(_number_rate_key(phone_number), 3600)
        if number_count > self.settings.otp_max_per_number_per_hour:
            raise OTPRateLimitError("Too many OTP requests for this number. Try again later.")

        ip_count = await self.redis.incr(_ip_rate_key(ip_address))
        if ip_count == 1:
            await self.redis.expire(_ip_rate_key(ip_address), 60)
        if ip_count > self.settings.otp_max_per_ip_per_minute:
            raise OTPRateLimitError("Too many OTP requests from this network. Try again later.")

        otp = generate_otp(self.settings.otp_length)
        await self.redis.set(_otp_key(phone_number), _hash_otp(otp), ex=self.settings.otp_ttl_seconds)

        if self.settings.otp_dev_log_only:
            logger.info("DEV OTP for %s: %s", phone_number, otp)

        return otp

    async def verify_otp(self, phone_number: str, otp: str) -> bool:
        stored_hash = await self.redis.get(_otp_key(phone_number))
        if stored_hash is None:
            return False
        if stored_hash != _hash_otp(otp):
            return False
        await self.redis.delete(_otp_key(phone_number))
        return True
