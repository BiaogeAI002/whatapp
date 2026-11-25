"""D1 batch2-breaking：CampaignView.status 与 validation errors.code 封闭枚举。

破坏性变更：生成 TS 从 string 收窄为 union。集合来源必须三方对齐：
- 数据库 chk_campaigns_status 与 STATES.md 的 SM06（8 值）；
- 运行时 validation 只产生 CONSENT_MISSING / VARIABLE_MISSING。
"""

import json
import re
from pathlib import Path
from typing import get_args

import pytest

from app.modules.campaigns.models import Campaign
from app.modules.campaigns.schemas import (
    CampaignStatus,
    CampaignValidationErrorCode,
)

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

SM06_STATUS = [
    "draft",
    "validating",
    "scheduled",
    "running",
    "paused",
    "completed",
    "cancelled",
    "failed",
]
VALIDATION_CODES = ["CONSENT_MISSING", "VARIABLE_MISSING"]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _documents() -> tuple[dict, dict]:
    return _load(LOCK_PATH), _load(HANDWRITTEN_PATH)


def test_campaign_status_enum_is_declared_in_both_sources():
    expected = {"enum": SM06_STATUS, "title": "Status", "type": "string"}
    for document in _documents():
        schemas = document["components"]["schemas"]
        assert schemas["CampaignView"]["properties"]["status"] == expected
        assert "status" in schemas["CampaignView"]["required"]


def test_campaign_status_enum_matches_model_check_constraint():
    constraint = next(
        item
        for item in Campaign.__table_args__
        if getattr(item, "name", None) == "chk_campaigns_status"
    )
    stored = re.findall(r"'([a-z]+)'", str(constraint.sqltext))
    assert stored == SM06_STATUS
    assert list(get_args(CampaignStatus)) == SM06_STATUS


def test_pending_is_a_job_status_not_a_campaign_status():
    # 锁/手写/模型都不应把 Job 的 pending 混进 campaign 状态集合。
    assert "pending" not in get_args(CampaignStatus)
    for document in _documents():
        status = document["components"]["schemas"]["CampaignView"]["properties"][
            "status"
        ]
        assert "pending" not in status["enum"]


def test_validation_error_code_enum_is_declared_in_both_sources():
    expected = {"enum": VALIDATION_CODES, "title": "Code", "type": "string"}
    for document in _documents():
        schemas = document["components"]["schemas"]
        code = schemas["CampaignValidationError"]["properties"]["code"]
        assert code == expected
    assert list(get_args(CampaignValidationErrorCode)) == VALIDATION_CODES


def test_generated_types_narrow_status_and_code():
    generated = (
        SERVICE_ROOT.parent / "packages" / "api-client" / "src" / "generated"
        / "schema.d.ts"
    )
    if not generated.exists():  # 没有生成产物时跳过，避免把缺失当通过
        pytest.skip("generated schema.d.ts is not present")
    text = generated.read_text(encoding="utf-8")
    assert 'code: "CONSENT_MISSING" | "VARIABLE_MISSING";' in text
    assert (
        'status: "draft" | "validating" | "scheduled" | "running" | '
        '"paused" | "completed" | "cancelled" | "failed";'
    ) in text
