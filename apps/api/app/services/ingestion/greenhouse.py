from __future__ import annotations

import httpx

from app.services.ingestion.base import Connector, RawJob

GREENHOUSE_BOARD_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


class GreenhouseConnector(Connector):
    """Real, public, unauthenticated Greenhouse job-board API (BRD Tier A
    #1 — boards-api.greenhouse.io). `company_token` is the board's slug,
    e.g. "stripe" for boards-api.greenhouse.io/v1/boards/stripe/jobs.
    """

    source_type = "greenhouse"

    def __init__(self, company_token: str, timeout: float = 15.0):
        self.company_token = company_token
        self.timeout = timeout

    async def fetch(self) -> list[RawJob]:
        url = GREENHOUSE_BOARD_URL.format(token=self.company_token)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(url, params={"content": "true"})
            response.raise_for_status()
            payload = response.json()

        raw_jobs = []
        for job in payload.get("jobs", []):
            location = (job.get("location") or {}).get("name", "")
            departments = [d.get("name", "") for d in job.get("departments", [])]
            raw_jobs.append(
                RawJob(
                    external_id=str(job["id"]),
                    title=job.get("title", "").strip(),
                    company_name=self.company_token,
                    description_html=job.get("content", ""),
                    location_text=location,
                    apply_url=job.get("absolute_url", ""),
                    department=", ".join(departments) or None,
                    posted_at=job.get("updated_at"),
                    extra={"departments": departments},
                )
            )
        return raw_jobs
