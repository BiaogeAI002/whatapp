"""Worker entrypoints: importing this package registers the full ORM metadata."""

from app import models_registry as _models_registry  # noqa: F401
