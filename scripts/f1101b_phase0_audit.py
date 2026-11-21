"""Classify F11.01-B Phase 0 readiness without changing product state."""

from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True)
class AuditInput:
    wave1_head: str
    wave1_review: str
    wave1_merged_to_main: bool
    wave1_main_merge_approved: bool
    business_instance_verified: bool
    approved_template_verified: bool
    controlled_recipient_authorized: bool
    campaign_dispatch_contract_frozen: bool
    send_permissions_frozen: bool


def classify_phase0(data: AuditInput) -> str:
    if data.wave1_review != "passed" or not data.wave1_main_merge_approved:
        return "blocked_wave1_review"
    if not (
        data.campaign_dispatch_contract_frozen
        and data.send_permissions_frozen
    ):
        return "blocked_contract_decision"
    if not (
        data.business_instance_verified
        and data.approved_template_verified
        and data.controlled_recipient_authorized
    ):
        return "blocked_business_provider"
    return "ready_for_phase1"


def as_json(data: AuditInput) -> dict[str, object]:
    return {
        **dataclasses.asdict(data),
        "phase0_status": classify_phase0(data),
    }
