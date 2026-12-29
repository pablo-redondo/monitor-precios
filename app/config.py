"""Configuración: se lee de variables de entorno o del archivo .env."""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "clave-solo-para-desarrollo"
DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo1234"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./monitor.db"
    secret_key: str = DEV_SECRET
    worker_interval_minutes: int = 5  # cada cuánto busca trabajo pendiente
    max_products_per_user: int = 50
    demo_mode: bool = False  # muestra el acceso con un clic a la cuenta de prueba

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "alertas@example.com"

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Los hostings suelen dar "postgres://..."; SQLAlchemy necesita saber el driver.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @model_validator(mode="after")
    def require_real_secret(self) -> "Settings":
        # Con la clave pública de ejemplo, cualquiera podría falsificar una sesión.
        if self.is_production and self.secret_key == DEV_SECRET:
            raise ValueError("Define SECRET_KEY en producción")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


settings = Settings()
