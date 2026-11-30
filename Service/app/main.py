"""应用工厂：注入配置、统一异常封套、request_id 中间件与获批的租户 M 面、平台 P 面路由。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.contracts.routes import router as contracts_router
from app.contracts.schemas import API_VERSION, ErrorBody
from app.core.config import Settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging
from app.core.request_logging import RequestLoggingMiddleware
from app.modules.announcements.api import router as announcements_router
from app.modules.audit_logs.api import router as audit_logs_router
from app.modules.audit_logs.platform_api import router as platform_audit_router
from app.modules.campaigns.api import router as campaigns_router
from app.modules.connections.api import router as connections_router
from app.modules.contact_imports.api import router as contact_imports_router
from app.modules.contacts.api import router as contacts_router
from app.modules.content_presets.api import router as content_presets_router
from app.modules.conversations.api import router as conversations_router
from app.modules.developer.api import router as developer_router
from app.modules.developer.request_log import KRequestMiddleware
from app.modules.dictionaries.api import router as dictionaries_router
from app.modules.exports.api import router as exports_router
from app.modules.files.api import router as files_router
from app.modules.identity.api import org_router as identity_org_router
from app.modules.identity.api import router as identity_router
from app.modules.identity.platform_api import router as platform_router
from app.modules.identity.platform_tenants_api import (
    m_domains_router as identity_m_domains_router,
)
from app.modules.identity.platform_tenants_api import router as platform_tenants_router
from app.modules.identity.support_api import router as support_router
from app.modules.keywords.api import router as keywords_router
from app.modules.message_templates.api import router as message_templates_router
from app.modules.notifications.api import router as notifications_router
from app.modules.platform_jobs.api import router as platform_jobs_router
from app.modules.privacy.api import router as privacy_router
from app.modules.quick_replies.api import router as quick_replies_router
from app.modules.quotas.api import router as quotas_router
from app.modules.runtime_logs.api import router as runtime_logs_router
from app.modules.settings.api import router as settings_router
from app.modules.translations.api import router as translations_router
from app.modules.web_support.api import router as web_support_router
from app.modules.web_support.public_api import (
    public_guard_middleware,
)
from app.modules.web_support.public_api import (
    router as public_web_support_router,
)
from app.modules.workspace.api import router as workspace_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings)
    app = FastAPI(
        title="WhatsApp Platform API",
        version=API_VERSION,
        responses={422: {"model": ErrorBody}},
    )
    app.state.settings = settings
    install_exception_handlers(app)

    if settings.app_env != "production":
        # 非生产放开本地多端口三端调试；生产 CORS 由部署网关/TLS 决定
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.middleware("http")(public_guard_middleware)
    app.add_middleware(KRequestMiddleware)
    app.add_middleware(RequestLoggingMiddleware)

    app.include_router(contracts_router)
    app.include_router(identity_router, prefix="/api/v1")
    # M 面组织域（API02）：与 /auth 同前缀、独立路径组
    app.include_router(identity_org_router, prefix="/api/v1")
    # P 面与 M 面同前缀、独立 Cookie/audience（API01 platform-auth 路由组）
    app.include_router(platform_router, prefix="/api/v1")
    # P 面租户/域名（API02）与 M 面 /domains：同前缀，P 走独立 Cookie 守卫
    app.include_router(platform_tenants_router, prefix="/api/v1")
    app.include_router(platform_audit_router, prefix="/api/v1")
    app.include_router(platform_jobs_router, prefix="/api/v1")
    app.include_router(identity_m_domains_router, prefix="/api/v1")
    # S 面支持会话（API03）：独立 Cookie 守卫、非业务写例外与白名单读路由同前缀
    app.include_router(support_router, prefix="/api/v1")
    # M 面工作台/目录（API04）：与 /auth 同一 M Cookie 守卫，独立路径组
    app.include_router(workspace_router, prefix="/api/v1")
    app.include_router(announcements_router, prefix="/api/v1")
    app.include_router(audit_logs_router, prefix="/api/v1")
    app.include_router(dictionaries_router, prefix="/api/v1")
    app.include_router(message_templates_router, prefix="/api/v1")
    app.include_router(content_presets_router, prefix="/api/v1")
    app.include_router(campaigns_router, prefix="/api/v1")
    # API05 路由骨架：M-only；业务实现完成前统一 501，不伪装 connected
    app.include_router(connections_router, prefix="/api/v1")
    app.include_router(contact_imports_router, prefix="/api/v1")
    app.include_router(exports_router, prefix="/api/v1")
    app.include_router(contacts_router, prefix="/api/v1")
    # API06 F06.01 会话与消息读取：M-only
    app.include_router(conversations_router, prefix="/api/v1")
    app.include_router(keywords_router, prefix="/api/v1")
    app.include_router(privacy_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(runtime_logs_router, prefix="/api/v1")
    app.include_router(quick_replies_router, prefix="/api/v1")
    app.include_router(quotas_router, prefix="/api/v1")
    app.include_router(web_support_router, prefix="/api/v1")
    app.include_router(developer_router, prefix="/api/v1")
    app.include_router(files_router, prefix="/api/v1")
    app.include_router(settings_router, prefix="/api/v1")
    app.include_router(translations_router, prefix="/api/v1")
    # F07.01-B 公开访客面：固定 /public 根路径，无 M/K/P/S Cookie
    app.include_router(public_web_support_router)
    return app
