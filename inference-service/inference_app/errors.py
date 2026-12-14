"""One exception type that maps onto the contract's ErrorResponse (API_CONTRACT section 7)."""

from shared.schemas.predict import ErrorCode, ErrorResponse


class ServiceError(Exception):
    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        *,
        expected_feature_schema_version: str | None = None,
        missing_features: list[str] | None = None,
        unexpected_features: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = ErrorResponse(
            code=code,
            message=message,
            expected_feature_schema_version=expected_feature_schema_version,
            missing_features=missing_features,
            unexpected_features=unexpected_features,
        )