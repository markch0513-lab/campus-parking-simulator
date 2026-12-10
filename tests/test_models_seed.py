"""資料模型與冪等種子資料測試。"""

from backend.models import ParkingLot, ParkingSpot, VALID_SPOT_STATUSES, VALID_SPOT_TYPES
from backend.seed import seed_parking_data


def test_seed_creates_two_motorcycle_lots_and_1200_regular_spots(app):
    lots = ParkingLot.query.order_by(ParkingLot.id.asc()).all()
    assert len(lots) == 2

    yanyang, dorm_1 = lots[0], lots[1]
    assert yanyang.code == "yanyang"
    assert yanyang.name == "研揚大樓"
    assert yanyang.total_spots == 900
    assert yanyang.grid_cols == 15
    assert yanyang.grid_rows == 60
    assert yanyang.layout_columns == 2

    assert dorm_1.code == "dorm_1"
    assert dorm_1.name == "第一宿舍"
    assert dorm_1.total_spots == 300
    assert dorm_1.grid_cols == 15
    assert dorm_1.grid_rows == 20
    assert dorm_1.layout_columns == 2

    total_spots = ParkingSpot.query.count()
    assert total_spots == 1200

    distinct_statuses = {row[0] for row in ParkingSpot.query.with_entities(ParkingSpot.status).distinct()}
    distinct_types = {row[0] for row in ParkingSpot.query.with_entities(ParkingSpot.spot_type).distinct()}
    assert distinct_statuses <= set(VALID_SPOT_STATUSES)
    assert distinct_types == set(VALID_SPOT_TYPES) == {"regular"}


def test_seed_is_idempotent(app):
    second_run = seed_parking_data()
    assert second_run is False
    assert ParkingLot.query.count() == 2
    assert ParkingSpot.query.count() == 1200


def test_spot_pair_group_mapping(app):
    yanyang = ParkingLot.query.filter_by(code="yanyang").first()
    first_spot = ParkingSpot.query.filter_by(lot_id=yanyang.id, spot_code="A-001").first().to_dict()
    row2_first = ParkingSpot.query.filter_by(lot_id=yanyang.id, spot_code="A-016").first().to_dict()
    row3_first = ParkingSpot.query.filter_by(lot_id=yanyang.id, spot_code="A-031").first().to_dict()

    assert first_spot["pair_group"] == 1
    assert first_spot["row_in_group"] == 1
    assert first_spot["grid_col"] == 1

    assert row2_first["pair_group"] == 1
    assert row2_first["row_in_group"] == 2
    assert row2_first["grid_col"] == 1

    assert row3_first["pair_group"] == 2
    assert row3_first["row_in_group"] == 1
    assert row3_first["grid_col"] == 1
