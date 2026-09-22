"""Rotate one bounded MFA-envelope batch; rerun until remaining counts reach zero."""

from app.modules.identity.service import rotate_mfa_secrets_cli

if __name__ == "__main__":
    raise SystemExit(rotate_mfa_secrets_cli())
