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
    if dataset == "campaign_report":
        # 活动报告含联系人展示名与掩码手机号；缺 contacts.read 或 campaigns.read 都不放行。
        return ("campaigns.read", "contacts.read")
    raise ValueError(f"unsupported export dataset: {dataset}")


def export_operation(dataset: str) -> str:
    if dataset not in {
        "import_errors",
        "contacts",
        "privacy_contact",
        "campaign_report",
    }:
        raise ValueError(f"unsupported export dataset: {dataset}")
    return f"export.create.{dataset}"
