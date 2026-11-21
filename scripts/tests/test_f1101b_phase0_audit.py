from scripts.f1101b_phase0_audit import AuditInput, classify_phase0


def _input(**overrides):
    values = {
        "wave1_head": "337d469",
        "wave1_review": "passed",
        "wave1_merged_to_main": False,
        "business_instance_verified": True,
        "approved_template_verified": True,
        "campaign_run_contract_frozen": True,
        "send_permissions_frozen": True,
    }
    values.update(overrides)
    return AuditInput(**values)


def test_review_pending_blocks_phase1():
    assert classify_phase0(_input(wave1_review="pending")) == "blocked_wave1_review"


def test_business_provider_missing_blocks_phase1():
    assert classify_phase0(
        _input(business_instance_verified=False)
    ) == "blocked_business_provider"


def test_contract_decisions_must_be_frozen():
    assert classify_phase0(
        _input(campaign_run_contract_frozen=False)
    ) == "blocked_contract_decision"


def test_ready_requires_review_provider_template_and_contract():
    assert classify_phase0(_input()) == "ready_for_phase1"
