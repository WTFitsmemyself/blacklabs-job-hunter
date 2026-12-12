from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    secret_key: str = "dev-only-change-me"
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    database_url: str = "postgresql+asyncpg://blacklabs:blacklabs_dev@localhost:5432/blacklabs"
    redis_url: str = "redis://localhost:6379/0"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_workspace_domain: str = ""
    freellmapi_base_url: str = ""
    freellmapi_key: str = ""
    allow_dev_login: bool = False
    data_dir: str = "/data"
    max_resume_mb: int = 5
    auto_create_tables: bool = False
    sync_interval_hours: int = 4
    contact_email: str = ""
    ai_matching_enabled: bool = True


settings = Settings()
