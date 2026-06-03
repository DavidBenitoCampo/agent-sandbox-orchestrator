from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


class JobValidationError(ValueError):
    """Raised when a queued payload does not match the expected job shape."""


class UnsupportedJobTypeError(ValueError):
    """Raised when a syntactically valid job asks for unsupported work."""


@dataclass(frozen=True)
class JobSpec:
    job_id: str
    job_type: str

    @property
    def payload(self) -> dict[str, str]:
        return {"jobId": self.job_id, "type": self.job_type}


def validate_job_payload(payload: Mapping[str, Any]) -> JobSpec:
    if not isinstance(payload, Mapping):
        raise JobValidationError("job payload must be a JSON object")

    job_id = payload.get("jobId")
    if not isinstance(job_id, str) or not job_id.strip():
        raise JobValidationError("jobId must be a non-empty string")

    job_type = payload.get("type")
    if not isinstance(job_type, str) or not job_type.strip():
        raise JobValidationError("type must be a non-empty string")

    return JobSpec(job_id=job_id.strip(), job_type=job_type.strip())


def ensure_supported_job_type(job: JobSpec, supported_job_types: set[str]) -> None:
    if job.job_type not in supported_job_types:
        supported = ", ".join(sorted(supported_job_types))
        raise UnsupportedJobTypeError(
            f"unsupported job type {job.job_type!r}; supported types: {supported}"
        )
