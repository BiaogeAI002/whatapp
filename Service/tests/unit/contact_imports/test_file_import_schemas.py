"""Strict F10.01-B file-import request boundaries."""

import pytest
from pydantic import ValidationError

from app.modules.contact_imports.schemas import (
    CreateFileImportRequest,
    ImportMapping,
)


def test_file_import_request_normalizes_region_and_accepts_custom_mapping():
    request = CreateFileImportRequest(
        file_id="11111111-1111-4111-8111-111111111111",
        mapping={
            "phone": "Phone",
            "display_name": " Name ",
            "custom": {"company": " Company "},
        },
        default_region="cn",
    )

    assert request.default_region == "CN"
    assert request.mapping.display_name == "Name"
    assert request.mapping.custom == {"company": "Company"}


def test_mapping_rejects_a_physical_column_used_twice():
    with pytest.raises(ValidationError, match="mapped only once"):
        ImportMapping(
            phone="Phone",
            display_name="phone",
        )


@pytest.mark.parametrize(
    "key",
    ["phone", "display_name", "first_name", "last_name", "other", "Invalid Key"],
)
def test_mapping_rejects_reserved_or_invalid_custom_keys(key):
    with pytest.raises(ValidationError):
        ImportMapping(
            phone="Phone",
            custom={key: "Custom Column"},
        )


def test_mapping_limits_custom_columns_and_header_length():
    with pytest.raises(ValidationError):
        ImportMapping(
            phone="x" * 81,
        )
    with pytest.raises(ValidationError):
        ImportMapping(
            phone="Phone",
            custom={f"v{index}": f"Column {index}" for index in range(21)},
        )
    with pytest.raises(ValidationError, match="at most 20 variable"):
        ImportMapping(
            phone="Phone",
            first_name="First",
            last_name="Last",
            other="Other",
            custom={
                f"v{index}": f"Column {index}"
                for index in range(18)
            },
        )


def test_mapping_normalizes_blank_optional_columns_and_rejects_control_characters():
    mapping = ImportMapping(phone="Phone", display_name="   ")
    assert mapping.display_name is None

    with pytest.raises(ValidationError, match="control characters"):
        ImportMapping(phone="Phone\x00")


def test_mapping_rejects_non_string_physical_columns():
    with pytest.raises(ValidationError, match="must be a string"):
        ImportMapping(phone=123)
    with pytest.raises(ValidationError):
        ImportMapping(phone="Phone", custom={"company": 123})
