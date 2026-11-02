"""Dataset-specific export authorization policy."""

import pytest

from app.modules.exports.policy import (
    export_operation,
    required_export_permissions,
)


def test_export_permissions_follow_dataset_and_pii_mode():
    assert required_export_permissions("import_errors", False) == (
        "contacts.import",
    )
    assert required_export_permissions("contacts", False) == (
        "contacts.read",
    )
    assert required_export_permissions("contacts", True) == (
        "contacts.read",
        "contacts.pii.read",
    )


def test_export_operation_is_dataset_scoped():
    assert export_operation("import_errors") == "export.create.import_errors"
    assert export_operation("contacts") == "export.create.contacts"


def test_unknown_export_dataset_is_rejected():
    with pytest.raises(ValueError):
        required_export_permissions("all_contacts", False)

    with pytest.raises(ValueError):
        export_operation("all_contacts")
