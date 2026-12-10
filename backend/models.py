"""校園機車停車場資料庫模型定義。"""

from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

VALID_SPOT_STATUSES = ("available", "occupied")
VALID_SPOT_TYPES = ("regular",)
VALID_EVENT_SOURCES = ("simulator", "manual_override", "system_reset")


class ParkingLot(db.Model):
    """校園機車停車場分區資料表。"""

    __tablename__ = "parking_lots"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    vehicle_type = db.Column(db.String(20), nullable=False, default="motorcycle")
    zone_type = db.Column(db.String(30), nullable=False, default="covered")
    campus_area = db.Column(db.String(50), nullable=False, default="校本部")
    total_spots = db.Column(db.Integer, nullable=False, default=0)
    grid_rows = db.Column(db.Integer, nullable=False, default=1)
    grid_cols = db.Column(db.Integer, nullable=False, default=15)
    layout_columns = db.Column(db.Integer, nullable=False, default=2)
    is_open = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    spots = db.relationship(
        "ParkingSpot",
        back_populates="lot",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        """序列化停車場分區資訊與長方形格網布局參數。"""
        rows_per_group = 2
        total_groups = (self.grid_rows + rows_per_group - 1) // rows_per_group
        return {
            "id": self.id,
            "zone_id": self.code,
            "code": self.code,
            "name": self.name,
            "vehicle_type": self.vehicle_type,
            "zone_type": self.zone_type,
            "campus_area": self.campus_area,
            "total_spots": self.total_spots,
            "grid_rows": self.grid_rows,
            "grid_cols": self.grid_cols,
            "rows_per_group": rows_per_group,
            "total_groups": total_groups,
            "layout_columns": self.layout_columns,
            "is_open": self.is_open,
            "updated_at": self.updated_at.isoformat(timespec="seconds") if self.updated_at else None,
        }


class ParkingSpot(db.Model):
    """個別機車位即時狀態與獨立停留倒數資料表。"""

    __tablename__ = "parking_spots"
    __table_args__ = (
        db.UniqueConstraint("lot_id", "spot_code", name="uq_lot_spot_code"),
    )

    id = db.Column(db.Integer, primary_key=True)
    lot_id = db.Column(db.Integer, db.ForeignKey("parking_lots.id"), nullable=False, index=True)
    spot_code = db.Column(db.String(20), nullable=False)
    spot_type = db.Column(db.String(20), nullable=False, default="regular")
    status = db.Column(db.String(20), nullable=False, default="available", index=True)
    grid_row = db.Column(db.Integer, nullable=False)
    grid_col = db.Column(db.Integer, nullable=False)
    remaining_seconds = db.Column(db.Integer, nullable=False, default=0)
    vehicle_tag = db.Column(db.String(32), nullable=True)
    confidence = db.Column(db.Float, nullable=False, default=1.0)
    last_changed_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    lot = db.relationship("ParkingLot", back_populates="spots")

    def to_dict(self) -> dict:
        """序列化個別車位狀態，含所屬雙排組別資訊。"""
        pair_group = ((self.grid_row - 1) // 2) + 1
        row_in_group = ((self.grid_row - 1) % 2) + 1
        return {
            "id": self.id,
            "lot_id": self.lot_id,
            "spot_code": self.spot_code,
            "spot_type": self.spot_type,
            "status": self.status,
            "grid_row": self.grid_row,
            "grid_col": self.grid_col,
            "pair_group": pair_group,
            "row_in_group": row_in_group,
            "remaining_seconds": self.remaining_seconds,
            "vehicle_tag": self.vehicle_tag,
            "confidence": round(float(self.confidence), 2) if self.confidence is not None else 1.0,
            "last_changed_at": self.last_changed_at.isoformat(timespec="seconds") if self.last_changed_at else None,
        }


class ParkingEventLog(db.Model):
    """虛擬攝影機／感測器進出場狀態異動紀錄表。"""

    __tablename__ = "parking_event_logs"

    id = db.Column(db.Integer, primary_key=True)
    spot_id = db.Column(db.Integer, db.ForeignKey("parking_spots.id"), nullable=False, index=True)
    lot_id = db.Column(db.Integer, db.ForeignKey("parking_lots.id"), nullable=False, index=True)
    spot_code = db.Column(db.String(20), nullable=False)
    prev_status = db.Column(db.String(20), nullable=False)
    new_status = db.Column(db.String(20), nullable=False)
    source = db.Column(db.String(30), nullable=False, default="simulator")
    confidence = db.Column(db.Float, nullable=False, default=0.95)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "spot_id": self.spot_id,
            "lot_id": self.lot_id,
            "spot_code": self.spot_code,
            "prev_status": self.prev_status,
            "new_status": self.new_status,
            "source": self.source,
            "confidence": round(float(self.confidence), 2),
            "created_at": self.created_at.isoformat(timespec="seconds") if self.created_at else None,
        }


class OccupancySnapshot(db.Model):
    """各停車區時段佔用率歷史快照表。"""

    __tablename__ = "occupancy_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    lot_id = db.Column(db.Integer, db.ForeignKey("parking_lots.id"), nullable=False, index=True)
    occupied_count = db.Column(db.Integer, nullable=False)
    available_count = db.Column(db.Integer, nullable=False)
    occupancy_rate = db.Column(db.Float, nullable=False)
    recorded_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lot_id": self.lot_id,
            "occupied_count": self.occupied_count,
            "available_count": self.available_count,
            "occupancy_rate": round(float(self.occupancy_rate), 4),
            "recorded_at": self.recorded_at.isoformat(timespec="seconds") if self.recorded_at else None,
        }
