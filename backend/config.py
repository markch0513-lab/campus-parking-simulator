"""後端應用程式設定模組。"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


class Config:
    """基礎設定類別。"""

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {
            "timeout": 15,
            "check_same_thread": False,
        }
    }
    JSON_AS_ASCII = False
    SIMULATOR_AUTO_START = True
    SIMULATOR_TICK_INTERVAL = 1.0
    SIMULATOR_DEFAULT_SPEED = 1.0


class DevConfig(Config):
    """開發環境設定。"""

    SQLALCHEMY_DATABASE_URI = f"sqlite:///{(INSTANCE_DIR / 'parking.db').as_posix()}"


class TestConfig(Config):
    """自動化測試設定（使用記憶體 SQLite 隔離資料）。"""

    TESTING = True
    SIMULATOR_AUTO_START = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False}
    }
