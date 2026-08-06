from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class RawJob:
    """Connector-agnostic shape a Connector hands to the normaliser.
    `source_url`/`external_id` let the pipeline tell "this job again" from
    "a new job" across repeated fetches of the same source.
    """

    external_id: str
    title: str
    company_name: str
    description_html: str
    location_text: str
    apply_url: str
    department: str | None = None
    posted_at: str | None = None
    extra: dict = field(default_factory=dict)


class Connector(ABC):
    """One connector per source (US-4.1 AC1) — each owns its own fetch
    logic and config; the pipeline only depends on this interface.
    """

    source_type: str

    @abstractmethod
    async def fetch(self) -> list[RawJob]: ...
