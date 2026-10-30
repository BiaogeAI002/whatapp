"""F21.02-I standalone worker orchestration."""

from app.core.config import Settings
from app.integrations.providers.base import (
    ProviderError,
    ProviderMessageEvidence,
)
from app.modules.conversations.message_reconciliation import (
    ProviderReconciliationCandidate,
)
from app.workers import message_reconciliation_worker as worker


def _candidate(suffix: str) -> ProviderReconciliationCandidate:
    return ProviderReconciliationCandidate(
        tenant_id=f"tenant-{suffix}",
        connection_id=f"connection-{suffix}",
        message_id=f"message-{suffix}",
        instance=f"instance-{suffix}",
        external_message_id=f"wamid-{suffix}",
    )


def test_worker_queries_exact_claimed_ids_and_applies_evidence(monkeypatch):
    candidate = _candidate("one")
    applied: list[tuple[ProviderReconciliationCandidate, tuple[str, ...]]] = []

    class Adapter:
        def fetch_message_evidence(
            self,
            external_id: str,
            external_message_id: str,
        ) -> ProviderMessageEvidence:
            assert (external_id, external_message_id) == (
                "instance-one",
                "wamid-one",
            )
            return ProviderMessageEvidence(
                external_message_id="wamid-one",
                statuses=("accepted", "read"),
            )

        def close(self) -> None:
            raise AssertionError("injected adapters belong to the caller")

    monkeypatch.setattr(
        worker,
        "recover_stale_submitting_messages",
        lambda **kwargs: {"scanned": 0, "recovered": 0},
    )
    monkeypatch.setattr(
        worker,
        "claim_provider_reconciliation_candidates",
        lambda **kwargs: [candidate],
    )
    monkeypatch.setattr(
        worker,
        "apply_provider_message_evidence",
        lambda current, statuses: applied.append((current, tuple(statuses))) or True,
    )

    assert worker.run_once(
        settings=Settings(app_env="test"),
        adapter=Adapter(),
    )
    assert applied == [(candidate, ("accepted", "read"))]


def test_provider_failure_keeps_worker_alive_and_never_calls_send(monkeypatch):
    candidates = [_candidate("failed"), _candidate("after")]
    queried: list[str] = []
    applied: list[str] = []

    class Adapter:
        def fetch_message_evidence(
            self,
            external_id: str,
            external_message_id: str,
        ) -> ProviderMessageEvidence | None:
            queried.append(external_message_id)
            if external_message_id == "wamid-failed":
                raise ProviderError("provider_unavailable")
            return ProviderMessageEvidence(
                external_message_id=external_message_id,
                statuses=(),
            )

        def send_text(self, *args, **kwargs):
            raise AssertionError("active reconciliation must never resend")

    monkeypatch.setattr(
        worker,
        "recover_stale_submitting_messages",
        lambda **kwargs: {"scanned": 0, "recovered": 0},
    )
    monkeypatch.setattr(
        worker,
        "claim_provider_reconciliation_candidates",
        lambda **kwargs: candidates,
    )
    monkeypatch.setattr(
        worker,
        "apply_provider_message_evidence",
        lambda current, statuses: applied.append(current.message_id) or False,
    )

    assert worker.run_once(
        settings=Settings(app_env="test"),
        adapter=Adapter(),
    )
    assert queried == ["wamid-failed", "wamid-after"]
    assert applied == ["message-after"]


def test_worker_with_no_candidates_does_not_build_a_provider(monkeypatch):
    monkeypatch.setattr(
        worker,
        "recover_stale_submitting_messages",
        lambda **kwargs: {"scanned": 0, "recovered": 0},
    )
    monkeypatch.setattr(
        worker,
        "claim_provider_reconciliation_candidates",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        worker,
        "build_provider_adapter",
        lambda settings: (_ for _ in ()).throw(
            AssertionError("provider must not be built")
        ),
    )

    assert worker.run_once(settings=Settings(app_env="test")) is False


def test_worker_handles_provider_configuration_failure_without_resend(monkeypatch):
    monkeypatch.setattr(
        worker,
        "recover_stale_submitting_messages",
        lambda **kwargs: {"scanned": 0, "recovered": 0},
    )
    monkeypatch.setattr(
        worker,
        "claim_provider_reconciliation_candidates",
        lambda **kwargs: [_candidate("configured")],
    )
    monkeypatch.setattr(
        worker,
        "build_provider_adapter",
        lambda settings: (_ for _ in ()).throw(
            ProviderError("provider_not_configured")
        ),
    )

    assert worker.run_once(settings=Settings(app_env="test")) is True


def test_worker_none_result_skips_apply_and_closes_internal_adapter(monkeypatch):
    closed: list[bool] = []

    class Adapter:
        def fetch_message_evidence(
            self,
            external_id: str,
            external_message_id: str,
        ) -> None:
            return None

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(
        worker,
        "recover_stale_submitting_messages",
        lambda **kwargs: {"scanned": 0, "recovered": 0},
    )
    monkeypatch.setattr(
        worker,
        "claim_provider_reconciliation_candidates",
        lambda **kwargs: [_candidate("none")],
    )
    monkeypatch.setattr(worker, "build_provider_adapter", lambda settings: Adapter())
    monkeypatch.setattr(
        worker,
        "apply_provider_message_evidence",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("empty evidence must not be applied")
        ),
    )

    assert worker.run_once(settings=Settings(app_env="test")) is True
    assert closed == [True]
