from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "default"
    clickhouse_password: str = ""

    mistral_api_key: str = ""
    mistral_model: str = "mistral-large-4-0"
    agent_mode: str = "mistral"        # mistral | stub (UI work without an API key)
    agent_max_tokens: int = 2500       # cap for Large 4 thinking + compact JSON (<=0 disables cap)
    agent_hedge: str = "on"            # on | off
    hedge_after_s: float = 7.0         # fire one hedged call if primary exceeds this
    agent_early_draft: str = "on"      # on | off (pre-draft on 1st breaching forecast)

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Frozen forecast settings (hackathon doc, "Frozen after sweep 2")
    timestral_model: str = "mistralai/Timestral-123M"
    forecast_context_s: int = 600
    forecast_horizon_s: int = 60
    forecast_step_s: int = 5
    review_threshold_dbhz: float = 22.0
    max_missing_fraction: float = 0.2
    min_context_s: int = 60
    # Post-hoc rule added after the held-out backtest
    signal_loss_s: int = 10
    # Clear rule and capture flag
    clear_sats_fraction: float = 0.8
    capture_cn0_margin_db: float = 5.0
    capture_max_sats: int = 5
    capture_min_s: int = 20

    operator_token: str = ""
    proposal_ttl_s: int = 30
    allowed_actions: str = "ALT_HOLD,LAND"
    vehicle_id: str = "drone1"
    sqlite_path: str = "approvals.db"

    drone_mode: str = "fake"          # fake | bridge
    drone_bridge_url: str = "http://host.docker.internal:8700"
    bridge_token: str = ""
    drone_timeout_s: float = 5.0

    librechat_url: str = ""
    librechat_api_key: str = ""
    librechat_agent_id: str = ""

    @property
    def allowed(self) -> set[str]:
        return {a.strip().upper() for a in self.allowed_actions.split(",") if a.strip()}

    @property
    def hedge_enabled(self) -> bool:
        return self.agent_hedge.strip().lower() not in ("off", "0", "false", "no")

    @property
    def early_draft_enabled(self) -> bool:
        return self.agent_early_draft.strip().lower() not in ("off", "0", "false", "no")


@lru_cache
def get_settings() -> Settings:
    return Settings()
