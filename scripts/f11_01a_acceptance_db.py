"""Object-level MySQL checks shared by the browser and targeted integration test."""

from uuid import UUID

from app.modules.campaigns.models import Campaign
from f11_01a_acceptance_common import require_object_isolation, tenant_pair
from sqlalchemy import func, select
from sqlalchemy.orm import Session


def verify_database_isolation(
    session: Session, seed: dict, campaign_id: str
) -> tuple[int, int]:
    primary, isolated = tenant_pair(seed)
    object_id = str(UUID(campaign_id))

    def count(tenant_id: str) -> int:
        return session.execute(
            select(func.count())
            .select_from(Campaign)
            .where(Campaign.tenant_id == tenant_id, Campaign.id == object_id)
        ).scalar_one()

    counts = count(primary), count(isolated)
    require_object_isolation(*counts)
    return counts
