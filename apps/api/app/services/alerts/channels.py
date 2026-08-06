"""Notification channel abstraction (US-6.3).

`NotificationChannel` is the send-side protocol; the dev-log implementations
below mirror the OTP_DEV_LOG_ONLY pattern: when `settings.alerts_dev_log_only`
is true (the default — no real provider is wired in this build) each send is
a log line on the "alerts" logger. Template text per notification kind lives
here with the channels, not with the callers.
"""

from __future__ import annotations

import logging
from typing import Protocol

from app.core.config import get_settings
from app.models.notification import (
    Notification,
    NotificationKind,
)
from app.models.notification import (
    NotificationChannel as ChannelKind,
)
from app.models.user import User

logger = logging.getLogger("alerts")

# One template per notification kind — payload keys fill the placeholders.
# Missing keys render as "?" rather than raising (payload shape is JSONB,
# not schema-enforced). `frontend_url` is injected by `render_message` (not
# part of the payload) so every template can build a deep link back into the
# app — US-6.3 AC2: every alert is one tap from the job detail page. The
# single-job kinds (strong_match, deadline_*) link straight to that job;
# digest covers many jobs in one message, so it links to the feed instead of
# an unwieldy list of per-job links.
TEMPLATES: dict[NotificationKind, str] = {
    NotificationKind.strong_match: (
        "New strong match: {job_title}. View it here: {frontend_url}/jobs/{job_id}"
    ),
    NotificationKind.digest: (
        "Your SkillMatch digest: {strong_count} strong and {good_count} good "
        "new matches since your last digest. See them all: {frontend_url}/jobs"
    ),
    NotificationKind.deadline_t3: (
        "Reminder: applications for {job_title} close in 3 days ({deadline}). "
        "Apply here: {frontend_url}/jobs/{job_id}"
    ),
    NotificationKind.deadline_t1: (
        "Last chance: applications for {job_title} close tomorrow ({deadline}). "
        "Apply here: {frontend_url}/jobs/{job_id}"
    ),
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # pragma: no cover - trivial
        return "?"


def render_message(notification: Notification) -> str:
    template = TEMPLATES[NotificationKind(notification.kind)]
    context = _SafeDict(notification.payload or {})
    context["frontend_url"] = get_settings().frontend_url
    return template.format_map(context)


class NotificationChannel(Protocol):
    """Send-side protocol: return True on a successful send, False otherwise
    (the caller marks the Notification row sent/failed accordingly).
    """

    def send(self, user: User, notification: Notification) -> bool: ...


class _DevLogChannelBase:
    """Shared dev-log behaviour: log when alerts_dev_log_only, otherwise
    report failure (no real provider exists in this build — production wires
    a vendor SDK behind the same protocol).
    """

    channel_label = "channel"

    def _address(self, user: User) -> str:
        raise NotImplementedError

    def send(self, user: User, notification: Notification) -> bool:
        settings = get_settings()
        if not settings.alerts_dev_log_only:
            logger.warning(
                "No real %s provider configured; notification %s not sent.",
                self.channel_label,
                notification.id,
            )
            return False
        logger.info(
            "DEV %s to %s [%s]: %s",
            self.channel_label.upper(),
            self._address(user),
            NotificationKind(notification.kind).value,
            render_message(notification),
        )
        return True


class DevLogEmailChannel(_DevLogChannelBase):
    channel_label = "email"

    def _address(self, user: User) -> str:
        return user.email or f"<no-email user {user.id}>"


class DevLogPushChannel(_DevLogChannelBase):
    channel_label = "push"

    def _address(self, user: User) -> str:
        return f"push:{user.id}"


class DevLogWhatsAppChannel(_DevLogChannelBase):
    channel_label = "whatsapp"

    def _address(self, user: User) -> str:
        return user.phone_number or f"<no-phone user {user.id}>"


_CHANNELS: dict[ChannelKind, NotificationChannel] = {
    ChannelKind.email: DevLogEmailChannel(),
    ChannelKind.push: DevLogPushChannel(),
    ChannelKind.whatsapp: DevLogWhatsAppChannel(),
}


def get_channel(channel: ChannelKind) -> NotificationChannel:
    return _CHANNELS[ChannelKind(channel)]
