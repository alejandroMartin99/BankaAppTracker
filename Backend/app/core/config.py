"""
Application Configuration
Centralized configuration management using Pydantic Settings
"""

from pathlib import Path
from pydantic import Field, AliasChoices, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env en Backend/ (junto a app/)
_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables"""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_PATH) if _ENV_PATH.exists() else None,
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "BANK_APP_TRAKER"
    DEBUG: bool = False

    # CORS: lista separada por comas (nunca uses * en producción)
    CORS_ORIGINS: str = Field(
        default="http://localhost:4200,http://localhost:3000,https://banka-app-tracker.vercel.app",
        description="Orígenes permitidos, separados por coma",
    )

    # Supabase: sin valores secretos por defecto; definir en .env o variables de entorno
    SUPABASE_URL: str = Field(default="", validation_alias=AliasChoices("SUPABASE_URL"))
    SUPABASE_KEY: str = Field(
        default="",
        validation_alias=AliasChoices("SUPABASE_KEY", "SUPABASE_ANON_KEY"),
    )
    SUPABASE_SERVICE_ROLE_KEY: str = Field(
        default="",
        validation_alias=AliasChoices("SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY"),
    )
    SUPABASE_JWT_SECRET: str = Field(
        default="",
        description="Legacy JWT secret (HS256). Si falta, se usa JWKS o, en último caso, auth.get_user",
    )

    OPENAI_API_KEY: str = ""
    FIREBASE_CREDENTIALS_PATH: str = ""
    DATABASE_URL: str = ""

    APP_URL: str = Field(
        default="https://bankaapptracker.onrender.com",
        description="URL pública del backend",
    )
    KEEP_ALIVE_INTERVAL_SECONDS: int = Field(
        default=720,
        description="Intervalo en segundos entre pings keep-alive internos (default 12 min)",
    )
    KEEP_ALIVE_ENABLED: bool = Field(
        default=True,
        description="Loop interno que hace GET a /health. Pon false si usas cron/UptimeRobot externo.",
    )

    INVESTMENT_BENCHMARK_REFRESH_INTERVAL_HOURS: float = Field(
        default=8.0,
        ge=1.0,
        le=168.0,
        description="Mínimo de horas entre refrescos automáticos (Inversión / arranque)",
    )
    INVESTMENT_BENCHMARK_REFRESH_IN_APP: bool = Field(
        default=True,
        description="Refresco al abrir la pestaña Inversión (solo ISIN del usuario + cripto)",
    )
    INVESTMENT_BENCHMARK_REFRESH_ON_WAKE: bool = Field(
        default=False,
        description="Refresco completo al arrancar/despertar el servidor (pesado en RAM; dejar false en Render)",
    )

    @field_validator("DEMO_LOGIN_ENABLED", mode="before")
    @classmethod
    def _parse_demo_login_enabled(cls, v):
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        return str(v).strip().lower() in ("1", "true", "yes", "on")

    @field_validator("INVESTMENT_BENCHMARK_REFRESH_IN_APP", mode="before")
    @classmethod
    def _parse_benchmark_refresh_in_app(cls, v):
        if isinstance(v, bool):
            return v
        if v is None:
            return True
        return str(v).strip().lower() in ("1", "true", "yes", "on")

    @field_validator("KEEP_ALIVE_ENABLED", "INVESTMENT_BENCHMARK_REFRESH_ON_WAKE", mode="before")
    @classmethod
    def _parse_bool_default_false(cls, v):
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        return str(v).strip().lower() in ("1", "true", "yes", "on")

    DEMO_LOGIN_ENABLED: bool = Field(
        default=False,
        description="Permite POST /GET/auth/demo-session (cuenta demo compartida)",
    )
    DEMO_USER_EMAIL: str = Field(default="", description="Email del usuario demo en Supabase Auth")
    DEMO_USER_PASSWORD: str = Field(default="", description="Contraseña del usuario demo (solo servidor)")
    FUND_DETAIL_FETCH_TIMEOUT_SECONDS: float = Field(
        default=25.0,
        ge=5.0,
        le=120.0,
        description="Tope de tiempo para construir la ficha con yfinance (Render corta ~30s; sin tope el cliente ve carga infinita)",
    )

    # Si true, expone GET /test con detalles de diagnóstico (solo desarrollo)
    ENABLE_DIAGNOSTIC_ENDPOINT: bool = Field(default=False)

    @field_validator("ENABLE_DIAGNOSTIC_ENDPOINT", mode="before")
    @classmethod
    def _parse_diagnostic_flag(cls, v):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return False

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


# Global settings instance
settings = Settings()
