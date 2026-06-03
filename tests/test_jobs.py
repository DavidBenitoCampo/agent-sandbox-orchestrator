import pytest

from sandbox_orchestrator.jobs import (
    JobValidationError,
    UnsupportedJobTypeError,
    ensure_supported_job_type,
    validate_job_payload,
)


def test_validate_job_payload_accepts_expected_shape():
    job = validate_job_payload({"jobId": "abc123", "type": "http"})

    assert job.job_id == "abc123"
    assert job.job_type == "http"
    assert job.payload == {"jobId": "abc123", "type": "http"}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"jobId": "", "type": "http"},
        {"jobId": "abc123"},
        {"jobId": "abc123", "type": ""},
    ],
)
def test_validate_job_payload_rejects_invalid_shape(payload):
    with pytest.raises(JobValidationError):
        validate_job_payload(payload)


def test_ensure_supported_job_type_rejects_unknown_type():
    job = validate_job_payload({"jobId": "abc123", "type": "unknown"})

    with pytest.raises(UnsupportedJobTypeError):
        ensure_supported_job_type(job, {"http", "browser"})
