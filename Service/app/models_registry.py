"""Single source of truth for importing every ORM model into `db.Base.metadata`.

`Base.metadata` is only complete after each module's `models` has been imported.
The API process happens to import them all through its routers; a worker process
that only imports its own module does not, and the first flush then fails with
`NoReferencedTableError` for a composite foreign key target (QA hit this on
`campaigns -> message_templates`). Import this module anywhere a complete
registry is required: worker entrypoints, Alembic env, tests.

Keep this list in sync when a new module gains models; the guard test
`tests/unit/workers/test_model_registry.py` fails if `app.main` sees more tables.
"""

from app.modules.announcements import models as _announcement_models  # noqa: F401
from app.modules.campaigns import models as _campaign_models  # noqa: F401
from app.modules.connections import models as _connection_models  # noqa: F401
from app.modules.contact_imports import models as _contact_import_models  # noqa: F401
from app.modules.contacts import models as _contact_models  # noqa: F401
from app.modules.content_presets import models as _content_preset_models  # noqa: F401
from app.modules.conversations import models as _conversation_models  # noqa: F401
from app.modules.developer import models as _developer_models  # noqa: F401
from app.modules.dictionaries import models as _dictionary_models  # noqa: F401
from app.modules.exports import models as _export_models  # noqa: F401
from app.modules.files import models as _file_models  # noqa: F401
from app.modules.identity import models as _identity_models  # noqa: F401
from app.modules.keywords import models as _keyword_models  # noqa: F401
from app.modules.message_templates import models as _message_template_models  # noqa: F401
from app.modules.notifications import models as _notification_models  # noqa: F401
from app.modules.platform_jobs import models as _platform_job_models  # noqa: F401
from app.modules.privacy import models as _privacy_models  # noqa: F401
from app.modules.quick_replies import models as _quick_reply_models  # noqa: F401
from app.modules.settings import models as _settings_models  # noqa: F401
from app.modules.translations import models as _translation_models  # noqa: F401
from app.modules.web_support import models as _web_support_models  # noqa: F401
