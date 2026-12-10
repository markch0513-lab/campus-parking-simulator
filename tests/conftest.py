"""Pytest 測試環境設定與隔離 Fixtures（使用記憶體 SQLite）。"""

from datetime import datetime
import pytest

from backend.config import TestConfig
from backend.main import create_app
from backend.models import db
from backend.simulator import ParkingSimulator


@pytest.fixture()
def sim():
    """建立不啟動背景執行緒、固定起始時間的測試用模擬器實例。"""
    return ParkingSimulator(
        tick_interval=1.0,
        speed_multiplier=1.0,
        initial_time=datetime(2026, 12, 10, 8, 0, 0),
    )


@pytest.fixture()
def app(sim):
    """建立使用記憶體 SQLite 的隔離 Flask 應用程式。"""
    application = create_app(config_object=TestConfig, sim_instance=sim)
    with application.app_context():
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """提供 Flask 測試用 HTTP Client。"""
    return app.test_client()
