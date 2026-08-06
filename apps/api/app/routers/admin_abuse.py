import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.deps import get_db, require_admin
from app.models.abuse_case import AbuseCase, AbuseCaseStatus, AbuseCaseType
from app.models.institution_domain import InstitutionDomain
from app.models.user import User
from app.schemas.admin_abuse import (
    AbuseCaseActionIn,
    AbuseCaseListOut,
    AbuseCaseOut,
    InstitutionDomainIn,
    InstitutionDomainOut,
)
from app.services import abuse_service
from app.services.abuse_service import AbuseCaseError

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


async def _get_case_or_404(db: AsyncSession, case_id: uuid.UUID) -> AbuseCase:
    case = await abuse_service.get_abuse_case(db, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Abuse case not found.")
    return case


@router.get("/abuse-cases", response_model=AbuseCaseListOut)
async def list_abuse_cases(
    type_filter: AbuseCaseType | None = None,
    status_filter: AbuseCaseStatus | None = None,
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AbuseCaseListOut:
    """List views are audit-logged too (DPDP §12.2): results may include
    evidence.pending_embedding, a raw face vector, so every call to this
    endpoint leaves a single trail row (not one per case returned).
    """
    items, total = await abuse_service.list_abuse_cases(
        db, type_filter=type_filter, status_filter=status_filter, limit=limit, offset=offset
    )
    abuse_service.write_audit_log(
        db,
        admin.id,
        "admin.abuse_case_list_view",
        target_type="abuse_case",
        target_id=None,
        metadata_json={
            "filters": {
                "type_filter": type_filter.value if type_filter is not None else None,
                "status_filter": status_filter.value if status_filter is not None else None,
                "limit": limit,
                "offset": offset,
            },
            "result_count": len(items),
        },
    )
    await db.commit()
    return AbuseCaseListOut(
        items=[AbuseCaseOut.model_validate(case) for case in items], total=total
    )


@router.get("/abuse-cases/{case_id}", response_model=AbuseCaseOut)
async def get_abuse_case(
    case_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AbuseCase:
    """Detail views are audit-logged too (US-8.4 spirit): evidence contains
    sensitive material (face-match scores, session IPs).
    """
    case = await _get_case_or_404(db, case_id)
    abuse_service.write_audit_log(
        db, admin.id, "admin.abuse_case_view", target_type="abuse_case", target_id=str(case.id)
    )
    await db.commit()
    return case


@router.post("/abuse-cases/{case_id}/block", response_model=AbuseCaseOut)
async def block_abuse_case(
    case_id: uuid.UUID,
    payload: AbuseCaseActionIn,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AbuseCase:
    case = await _get_case_or_404(db, case_id)
    try:
        return await abuse_service.block_case(db, case, admin, payload.note)
    except AbuseCaseError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from exc


@router.post("/abuse-cases/{case_id}/allow", response_model=AbuseCaseOut)
async def allow_abuse_case(
    case_id: uuid.UUID,
    payload: AbuseCaseActionIn,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AbuseCase:
    case = await _get_case_or_404(db, case_id)
    try:
        return await abuse_service.allow_case(db, settings, case, admin, payload.note)
    except AbuseCaseError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from exc


@router.get("/institution-domains", response_model=list[InstitutionDomainOut])
async def list_institution_domains(db: AsyncSession = Depends(get_db)) -> list[InstitutionDomain]:
    result = await db.execute(select(InstitutionDomain).order_by(InstitutionDomain.domain))
    return list(result.scalars().all())


@router.post(
    "/institution-domains",
    response_model=InstitutionDomainOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_institution_domain(
    payload: InstitutionDomainIn,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> InstitutionDomain:
    domain = payload.domain.strip().lower()
    existing = await db.execute(select(InstitutionDomain).where(InstitutionDomain.domain == domain))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "domain_already_exists")

    row = InstitutionDomain(domain=domain, enabled=True, added_by=str(admin.id))
    db.add(row)
    abuse_service.write_audit_log(
        db, admin.id, "admin.institution_domain_add", target_type="institution_domain", target_id=domain
    )
    await db.commit()
    await db.refresh(row)
    return row


@router.delete("/institution-domains/{domain_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_institution_domain(
    domain_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(select(InstitutionDomain).where(InstitutionDomain.id == domain_id))
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Institution domain not found.")

    await db.delete(row)
    abuse_service.write_audit_log(
        db,
        admin.id,
        "admin.institution_domain_delete",
        target_type="institution_domain",
        target_id=row.domain,
    )
    await db.commit()
