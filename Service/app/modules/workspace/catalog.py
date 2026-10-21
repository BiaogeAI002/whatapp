"""产品目录静态能力表：availability 只按后端实际接入状态判定。

DEC12：其他平台/能力先 unverified，不假装支持；DEC04 官方渠道核实前同样 unverified。
条目转正（supported）必须与对应 API 组的已验收实现同批提交，禁止提前标记。
"""

from app.modules.workspace.schemas import ProductCatalogItem

PRODUCT_CATALOG: tuple[ProductCatalogItem, ...] = (
    ProductCatalogItem(
        code="whatsapp_business_messaging",
        name="WhatsApp 企业消息",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="contact_management",
        name="联系人管理",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="analytics",
        name="数据分析",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="api_access",
        name="API 开放能力",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
)
