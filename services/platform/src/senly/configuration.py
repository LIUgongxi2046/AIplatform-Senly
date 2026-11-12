from uuid import UUID

from pydantic import HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class StorageSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SENLY_", extra="forbid", hide_input_in_errors=True
    )

    environment_id: UUID
    database_url: SecretStr
    object_endpoint: HttpUrl
    object_region: str
    object_bucket: str
