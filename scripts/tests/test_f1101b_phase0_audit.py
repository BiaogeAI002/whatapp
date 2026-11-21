from scripts.f1101b_phase0_audit import AuditInput, as_json, classify_phase0


def _input(**overrides):
    values = {
        "wave1_head": "337d469",
        "wave1_review": "passed",
        "wave1_merged_to_main": False,
        "wave1_main_merge_approved": True,
        "business_instance_verified": True,
        "approved_template_verified": True,
        "controlled_recipient_authorized": True,
        "campaign_dispatch_contract_frozen": True,
        "send_permissions_frozen": True,
    }
    values.update(overrides)
    return AuditInput(**values)


def test_review_pending_blocks_phase1():
    assert classify_phase0(_input(wave1_review="pending")) == "blocked_wave1_review"


def test_wave1_main_handoff_must_be_approved():
    assert classify_phase0(
        _input(wave1_main_merge_approved=False)
    ) == "blocked_wave1_review"


def test_provider_evidence_must_be_complete():
    assert classify_phase0(
        _input(business_instance_verified=False)
    ) == "blocked_business_provider"
    assert classify_phase0(
        _input(approved_template_verified=False)
    ) == "blocked_business_provider"


def test_controlled_recipient_must_be_authorized():
    assert classify_phase0(
        _input(controlled_recipient_authorized=False)
    ) == "blocked_business_provider"


def test_contract_decisions_must_be_frozen():
    assert classify_phase0(
        _input(campaign_dispatch_contract_frozen=False)
    ) == "blocked_contract_decision"
    assert classify_phase0(
        _input(send_permissions_frozen=False)
    ) == "blocked_contract_decision"


def test_blocker_precedence_follows_review_then_contract_then_provider():
    assert classify_phase0(
        _input(
            wave1_review="pending",
            campaign_dispatch_contract_frozen=False,
            send_permissions_frozen=False,
            business_instance_verified=False,
            approved_template_verified=False,
            controlled_recipient_authorized=False,
        )
    ) == "blocked_wave1_review"
    assert classify_phase0(
        _input(
            wave1_main_merge_approved=False,
            campaign_dispatch_contract_frozen=False,
            send_permissions_frozen=False,
            business_instance_verified=False,
            approved_template_verified=False,
            controlled_recipient_authorized=False,
        )
    ) == "blocked_wave1_review"
    assert classify_phase0(
        _input(
            campaign_dispatch_contract_frozen=False,
            send_permissions_frozen=False,
            business_instance_verified=False,
            approved_template_verified=False,
            controlled_recipient_authorized=False,
        )
    ) == "blocked_contract_decision"


def test_ready_requires_every_phase0_dependency():
    assert classify_phase0(_input()) == "ready_for_phase1"


def test_as_json_preserves_fields_and_phase0_status():
    assert as_json(_input()) == {
        "wave1_head": "337d469",
        "wave1_review": "passed",
        "wave1_merged_to_main": False,
        "wave1_main_merge_approved": True,
        "business_instance_verified": True,
        "approved_template_verified": True,
        "controlled_recipient_authorized": True,
        "campaign_dispatch_contract_frozen": True,
        "send_permissions_frozen": True,
        "phase0_status": "ready_for_phase1",
    }
