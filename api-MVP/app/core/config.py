from functools import lru_cache

from pydantic import AliasChoices, Field, HttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "BLB API"
    api_prefix: str = "/api/v1"
    secret_key: str = ""
    database_url: str = "postgresql+psycopg://blb:blb-local@localhost:5432/blb"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]
    sensor_api_key: str = ""
    aws_region: str = "us-east-1"
    sagemaker_endpoint_name: str = ""
    sagemaker_results_enabled: bool = False
    sagemaker_results_json_url: HttpUrl = Field(
        default="https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json",
        validation_alias=AliasChoices("SAGEMAKER_RESULTS_URL", "sagemaker_results_json_url"),
    )
    sagemaker_results_csv_url: HttpUrl = Field(
        default="https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv",
        validation_alias=AliasChoices("SAGEMAKER_CSV_URL", "sagemaker_results_csv_url"),
    )
    sagemaker_results_ttl_seconds: int = Field(
        default=60, ge=1,
        validation_alias=AliasChoices("SAGEMAKER_CACHE_TTL_SECONDS", "sagemaker_results_ttl_seconds"),
    )
    sagemaker_results_retry_seconds: int = Field(default=60, ge=1)
    sagemaker_results_timeout_seconds: float = Field(default=5, gt=0, le=30)
    sagemaker_results_attempts: int = Field(default=3, ge=1, le=5)
    wavetec_mode: str = "mock"
    blb_pilot_branch_code: str = ""

    @field_validator("sagemaker_results_json_url", "sagemaker_results_csv_url")
    @classmethod
    def require_public_results_https(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https" or value.username or value.password:
            raise ValueError("SageMaker results require a credential-free HTTPS URL")
        return value

    @field_validator("secret_key")
    @classmethod
    def require_secret_in_production(cls, value: str, info):
        if info.data.get("app_env") == "production" and len(value) < 32:
            raise ValueError("SECRET_KEY must have at least 32 characters in production")
        return value

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.app_env == "production":
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if len(self.sensor_api_key) < 32:
                raise ValueError("SENSOR_API_KEY must have at least 32 characters in production")
            if len(self.neo4j_password) < 12:
                raise ValueError("NEO4J_PASSWORD must have at least 12 characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
