from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid",validate_assignment=True)


class ProjectConfig(ConfigModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class ProxyConfig(ConfigModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    max_connections: int = Field(default=100, ge=1)
    max_keepalive_connections:int = Field(default=20,ge=1)
    trust_env:bool = Field(default=False)


class RecordingConfig(ConfigModel):
    max_queue_size: int = Field(default=1000, ge=1)
    max_body_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    excluded_paths: list[str] = Field(
        default_factory=lambda: ["/health", "/metrics"]
    )
    excluded_methods: list[str] = Field(default_factory=list)
    included_paths: list[str] = Field(default_factory=list)
    excluded_status_codes: list[int] = Field(default_factory=list)
    included_content_types: list[str] = Field(default_factory=list)
    sample_percent: float = Field(default=100.0, gt=0, le=100)
    failure_policy: Literal["fail_open", "fail_closed"] = "fail_open"



class ReplayConfig(ConfigModel):
    concurrency: int = Field(default=1, ge=1, le=1000)
    timeout_seconds: float = Field(default=15.0, gt=0)
    requests_per_second: float | None = Field(default=None, gt=0)
    allow_destructive_methods: bool = False
    allowed_target_prefixes: list[str] = Field(
        default_factory=lambda: ["http://localhost", "http://127.0.0.1", "https://localhost", "https://127.0.0.1"]
    )
    destructive_methods: list[str] = Field(
        default_factory=lambda: ["POST", "PUT", "PATCH", "DELETE"]
    )


class ComparisonConfig(ConfigModel):
    numeric_tolerance: float = Field(default=0.0, ge=0)
    latency_regression_threshold_percent: float = Field(default=20.0, ge=0)
    ignored_json_paths: list[str] = Field(
        default_factory=lambda: [
            "$.timestamp",
            "$.request_id",
        ]
    )


class SecurityConfig(ConfigModel):
    redact_headers: list[str] = Field(
        default_factory=lambda: [
            "authorization",
            "proxy-authorization",
            "cookie",
            "set-cookie",
        ]
    )

    redact_json_paths: list[str] = Field(
        default_factory=lambda: [
            "$.password",
            "$.token",
        ]
    )

    allow_external_proxy_binding: bool = False


class StorageConfig(ConfigModel):
    database_filename: str = "rerun.db"
    recordings_directory: str = "recordings"
    replays_directory: str = "replays"
    comparisons_directory: str = "comparisons"
    reports_directory: str = "reports"
    exports_directory: str = "exports"
    logs_directory: str = "logs"

    @field_validator(
        "database_filename",
        "recordings_directory",
        "replays_directory",
        "comparisons_directory",
        "reports_directory",
        "exports_directory",
        "logs_directory",
    )
    @classmethod
    def validate_relative_paths(cls, value: str) -> str:
        from pathlib import PurePath

        path = PurePath(value)

        if path.is_absolute() or ".." in path.parts:
            raise ValueError(
                "Storage paths must be relative and cannot contain '..'."
            )

        if not value or value in {".", ".."}:
            raise ValueError("Storage path cannot be empty or the current directory.")

        return value


class RerunConfig(ConfigModel):
    schema_version: Literal[1] = 1

    project: ProjectConfig
    proxy: ProxyConfig = Field(default_factory=ProxyConfig)
    recording: RecordingConfig = Field(default_factory=RecordingConfig)
    replay: ReplayConfig = Field(default_factory=ReplayConfig)
    comparison: ComparisonConfig = Field(default_factory=ComparisonConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
