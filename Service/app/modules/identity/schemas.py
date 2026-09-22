"""Identity request and response DTOs for the tenant M-face API."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaptchaAnswer(StrictRequest):
    id: UUID
    answer: str = Field(min_length=1, max_length=8)


class LoginRequest(StrictRequest):
    tenant_code: str = Field(min_length=1, max_length=32)
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    remember: bool = False
    captcha: CaptchaAnswer | None = Field(
        default=None,
        description="DEC13 candidate only; rejected until that decision is approved",
    )


class MfaVerifyRequest(StrictRequest):
    challenge_id: UUID = Field(
        description="Five-minute, single-use pre-auth capability; not the database row ID."
    )
    code: str = Field(min_length=6, max_length=8)


class EnrollmentStartRequest(StrictRequest):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "description": (
                "Exactly one short-lived, single-use capability is required; "
                "it is not a database row ID."
            ),
            "oneOf": [
                {"required": ["challenge_id"], "not": {"required": ["enrollment_challenge_id"]}},
                {"required": ["enrollment_challenge_id"], "not": {"required": ["challenge_id"]}},
            ]
        },
    )

    challenge_id: UUID | None = Field(
        default=None,
        description="Reserved re-verification capability; unsupported in T02-P1.",
    )
    enrollment_challenge_id: UUID | None = Field(
        default=None,
        description="Five-minute, single-use enrollment capability; not the database row ID.",
    )

    @model_validator(mode="after")
    def require_exactly_one_challenge(self) -> "EnrollmentStartRequest":
        if bool(self.challenge_id) == bool(self.enrollment_challenge_id):
            raise ValueError("exactly one challenge ID is required")
        return self


class EnrollmentConfirmRequest(StrictRequest):
    code: str = Field(min_length=6, max_length=8)


class MemberView(BaseModel):
    id: str
    display_name: str
    organization_id: str | None = None
    status: str
    role_ids: list[str]
    version: int


class SessionView(BaseModel):
    member: MemberView
    tenant_code: str
    permissions: list[str]
    menus: list[dict[str, object]]
    expires_at: str
    access_mode: str
    authz_version: int


class ChallengeView(BaseModel):
    challenge_id: str | None = Field(
        default=None,
        description="Five-minute, single-use pre-auth capability; not the database row ID.",
    )
    enrollment_challenge_id: str | None = Field(
        default=None,
        description="Five-minute, single-use enrollment capability; not the database row ID.",
    )
    expires_at: str
    challenge_kind: str


class EnrollmentView(BaseModel):
    enrollment_id: str = Field(
        description="Single-use enrollment capability; not the database row ID."
    )
    otpauth_uri: str
    expires_at: str


class CsrfView(BaseModel):
    token: str
