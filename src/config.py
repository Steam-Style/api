from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str
    COLLECTION_NAME: str = "Steam-Style-Items"
    APPS_COLLECTION_NAME: str = "Steam-Style-Apps"
    MODEL_NAME: str = "google/siglip2-base-patch16-224"
    DEVICE: str = "cpu"
    STEAM_API_KEY: str | None = None
    POPULARITY_HISTORY_PATH: str | None = "/data/history/popularity.sqlite3"

    COLOR_HUE_BINS: int = 24
    COLOR_SAT_BINS: int = 3
    COLOR_VAL_BINS: int = 3
    COLOR_SIGMA_H: float = 0.05
    COLOR_SIGMA_S: float = 0.25
    COLOR_SIGMA_V: float = 0.25
    COLOR_POWER: float = 0.5


settings = Settings()
