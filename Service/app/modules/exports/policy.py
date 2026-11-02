"""Fixed authorization policy for supported export datasets."""


def required_export_permissions(
    dataset: str,
    include_full_phone: bool = False,
) -> tuple[str, ...]:
    if dataset == "import_errors":
        return ("contacts.import",)
    if dataset == "contacts":
        if include_full_phone:
            return ("contacts.read", "contacts.pii.read")
        return ("contacts.read",)
    if dataset == "privacy_contact":
        return ("privacy.review",)
    raise ValueError(f"unsupported export dataset: {dataset}")


def export_operation(dataset: str) -> str:
    if dataset not in {"import_errors", "contacts", "privacy_contact"}:
        raise ValueError(f"unsupported export dataset: {dataset}")
    return f"export.create.{dataset}"
