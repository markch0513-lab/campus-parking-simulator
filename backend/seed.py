"""校園機車停車場初始化種子資料模組（冪等設計）。"""

from datetime import datetime
from .models import db, ParkingLot, ParkingSpot, OccupancySnapshot

ZONE_DEFINITIONS = [
    {
        "code": "yanyang",
        "name": "研揚大樓",
        "vehicle_type": "motorcycle",
        "zone_type": "covered",
        "campus_area": "教學研究區",
        "prefix": "A",
        "total_spots": 900,
        "grid_rows": 60,
        "grid_cols": 15,
        "layout_columns": 2,
    },
    {
        "code": "dorm_1",
        "name": "第一宿舍",
        "vehicle_type": "motorcycle",
        "zone_type": "covered",
        "campus_area": "宿舍生活區",
        "prefix": "B",
        "total_spots": 300,
        "grid_rows": 20,
        "grid_cols": 15,
        "layout_columns": 2,
    },
]


def seed_parking_data(now: datetime | None = None) -> bool:
    """建立預設 2 個校園機車停車場與所有一般機車格位。

    每排 15 格、每 2 排為 1 組、網頁端以 2 欄長方形呈現。
    具備冪等性：若資料庫已有停車區資料則直接略過。
    """
    if ParkingLot.query.count() > 0:
        return False

    timestamp = now or datetime.now()
    all_spots: list[ParkingSpot] = []
    created_lots: list[ParkingLot] = []

    for zone_cfg in ZONE_DEFINITIONS:
        lot = ParkingLot(
            code=zone_cfg["code"],
            name=zone_cfg["name"],
            vehicle_type=zone_cfg["vehicle_type"],
            zone_type=zone_cfg["zone_type"],
            campus_area=zone_cfg["campus_area"],
            total_spots=zone_cfg["total_spots"],
            grid_rows=zone_cfg["grid_rows"],
            grid_cols=zone_cfg["grid_cols"],
            layout_columns=zone_cfg["layout_columns"],
            is_open=True,
            updated_at=timestamp,
        )
        db.session.add(lot)
        db.session.flush()
        created_lots.append(lot)

        total = zone_cfg["total_spots"]
        cols = zone_cfg["grid_cols"]
        prefix = zone_cfg["prefix"]

        for idx in range(total):
            row = (idx // cols) + 1
            col = (idx % cols) + 1
            spot_code = f"{prefix}-{idx + 1:03d}"

            all_spots.append(
                ParkingSpot(
                    lot_id=lot.id,
                    spot_code=spot_code,
                    spot_type="regular",
                    status="available",
                    grid_row=row,
                    grid_col=col,
                    remaining_seconds=0,
                    vehicle_tag=None,
                    confidence=1.0,
                    last_changed_at=timestamp,
                )
            )

    db.session.bulk_save_objects(all_spots)

    for lot, zone_cfg in zip(created_lots, ZONE_DEFINITIONS):
        db.session.add(
            OccupancySnapshot(
                lot_id=lot.id,
                occupied_count=0,
                available_count=zone_cfg["total_spots"],
                occupancy_rate=0.0,
                recorded_at=timestamp,
            )
        )

    db.session.commit()
    return True
