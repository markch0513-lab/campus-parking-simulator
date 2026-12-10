"""校園機車停車場查詢與車位狀態異動業務邏輯層。"""

from collections import defaultdict
from datetime import datetime
import random
from sqlalchemy import func
from .models import (
    db,
    ParkingLot,
    ParkingSpot,
    ParkingEventLog,
    OccupancySnapshot,
    VALID_SPOT_STATUSES,
)

ZONE_ALIASES = {
    "a": "yanyang",
    "zone_a": "yanyang",
    "moto_a": "yanyang",
    "研揚": "yanyang",
    "研揚大樓": "yanyang",
    "b": "dorm_1",
    "zone_b": "dorm_1",
    "moto_b": "dorm_1",
    "dorm1": "dorm_1",
    "第一宿舍": "dorm_1",
    "一宿": "dorm_1",
}


def resolve_lot(zone_id: str | int) -> ParkingLot | None:
    """依區域代碼、別名或主鍵 ID 解析停車場分區。"""
    if isinstance(zone_id, int):
        return db.session.get(ParkingLot, zone_id)

    raw = str(zone_id).strip()
    if not raw:
        return None

    lowered = raw.lower()
    canonical = ZONE_ALIASES.get(lowered, lowered)

    lot = ParkingLot.query.filter(func.lower(ParkingLot.code) == canonical).first()
    if lot is not None:
        return lot

    if raw.isdigit():
        return db.session.get(ParkingLot, int(raw))
    return None


def compute_congestion_level(occupancy_rate: float) -> str:
    """依據佔用率計算壅塞燈號等級。"""
    if occupancy_rate >= 0.95:
        return "full"
    if occupancy_rate >= 0.80:
        return "crowded"
    if occupancy_rate >= 0.50:
        return "moderate"
    return "smooth"


def get_parking_summary() -> tuple[list[dict], dict]:
    """統計各機車停車場即時總覽與全校匯總數據。"""
    lots = ParkingLot.query.order_by(ParkingLot.id.asc()).all()

    status_rows = (
        db.session.query(ParkingSpot.lot_id, ParkingSpot.status, func.count(ParkingSpot.id))
        .group_by(ParkingSpot.lot_id, ParkingSpot.status)
        .all()
    )

    status_map: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for lot_id, status, cnt in status_rows:
        status_map[lot_id][status] = cnt

    zone_summaries: list[dict] = []
    grand_total = 0
    grand_available = 0
    grand_occupied = 0

    for lot in lots:
        counts = status_map[lot.id]
        available = counts.get("available", 0)
        occupied = counts.get("occupied", 0)
        usable = available + occupied
        occupancy_rate = round(occupied / usable, 4) if usable > 0 else 0.0

        grand_total += lot.total_spots
        grand_available += available
        grand_occupied += occupied

        zone_data = lot.to_dict()
        zone_data.update(
            {
                "available_spots": available,
                "occupied_spots": occupied,
                "usable_spots": usable,
                "occupancy_rate": occupancy_rate,
                "congestion_level": compute_congestion_level(occupancy_rate),
            }
        )
        zone_summaries.append(zone_data)

    grand_usable = grand_available + grand_occupied
    overall_rate = round(grand_occupied / grand_usable, 4) if grand_usable > 0 else 0.0
    meta = {
        "total_zones": len(zone_summaries),
        "total_spots": grand_total,
        "total_available": grand_available,
        "total_occupied": grand_occupied,
        "overall_occupancy_rate": overall_rate,
    }
    return zone_summaries, meta


def get_zone_spots(
    zone_id: str,
    status: str | None = None,
) -> dict | None:
    """查詢指定停車區的詳細車位狀態陣列（依排、位序排序）。"""
    lot = resolve_lot(zone_id)
    if lot is None:
        return None

    query = ParkingSpot.query.filter(ParkingSpot.lot_id == lot.id)
    if status:
        query = query.filter(ParkingSpot.status == status)

    spots = query.order_by(ParkingSpot.grid_row.asc(), ParkingSpot.grid_col.asc()).all()

    counts = (
        db.session.query(ParkingSpot.status, func.count(ParkingSpot.id))
        .filter(ParkingSpot.lot_id == lot.id)
        .group_by(ParkingSpot.status)
        .all()
    )
    count_map = dict(counts)
    available = count_map.get("available", 0)
    occupied = count_map.get("occupied", 0)
    usable = available + occupied
    occupancy_rate = round(occupied / usable, 4) if usable > 0 else 0.0

    zone_info = lot.to_dict()
    zone_info.update(
        {
            "available_spots": available,
            "occupied_spots": occupied,
            "usable_spots": usable,
            "occupancy_rate": occupancy_rate,
            "congestion_level": compute_congestion_level(occupancy_rate),
        }
    )

    return {
        "zone": zone_info,
        "spots": [spot.to_dict() for spot in spots],
    }


def search_available_spots(
    zone_id: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """跨停車區或指定停車區快速搜尋可用空位。"""
    query = (
        db.session.query(ParkingSpot, ParkingLot.code, ParkingLot.name)
        .join(ParkingLot, ParkingSpot.lot_id == ParkingLot.id)
        .filter(ParkingSpot.status == "available", ParkingLot.is_open.is_(True))
    )

    if zone_id:
        lot = resolve_lot(zone_id)
        if lot is None:
            return []
        query = query.filter(ParkingSpot.lot_id == lot.id)

    rows = (
        query.order_by(ParkingLot.id.asc(), ParkingSpot.grid_row.asc(), ParkingSpot.grid_col.asc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    results = []
    for spot, lot_code, lot_name in rows:
        item = spot.to_dict()
        item["zone_id"] = lot_code
        item["zone_name"] = lot_name
        results.append(item)
    return results


def get_recent_events(zone_id: str | None = None, limit: int = 30) -> list[dict]:
    """取得近期車位狀態異動紀錄。"""
    query = db.session.query(ParkingEventLog, ParkingLot.code, ParkingLot.name).join(
        ParkingLot, ParkingEventLog.lot_id == ParkingLot.id
    )

    if zone_id:
        lot = resolve_lot(zone_id)
        if lot is None:
            return []
        query = query.filter(ParkingEventLog.lot_id == lot.id)

    rows = (
        query.order_by(ParkingEventLog.id.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    results = []
    for event, lot_code, lot_name in rows:
        item = event.to_dict()
        item["zone_id"] = lot_code
        item["zone_name"] = lot_name
        results.append(item)
    return results


def get_occupancy_analytics(zone_id: str | None = None, limit: int = 60) -> list[dict]:
    """取得各停車區歷史佔用率時間序列資料。"""
    lots = [resolve_lot(zone_id)] if zone_id else ParkingLot.query.order_by(ParkingLot.id.asc()).all()
    lots = [lot for lot in lots if lot is not None]

    series = []
    safe_limit = max(1, min(limit, 500))
    for lot in lots:
        snapshots = (
            OccupancySnapshot.query.filter(OccupancySnapshot.lot_id == lot.id)
            .order_by(OccupancySnapshot.id.desc())
            .limit(safe_limit)
            .all()
        )
        snapshots.reverse()
        series.append(
            {
                "zone_id": lot.code,
                "name": lot.name,
                "points": [snap.to_dict() for snap in snapshots],
            }
        )
    return series


def override_spot_status(
    spot_id: int,
    new_status: str,
    source: str = "manual_override",
    stay_seconds: int | None = None,
    now: datetime | None = None,
) -> dict | None:
    """手動切換單一車位狀態（available / occupied）並寫入事件紀錄。"""
    if new_status not in VALID_SPOT_STATUSES:
        raise ValueError(f"無效的車位狀態：{new_status}（僅支援 available 或 occupied）")

    spot = db.session.get(ParkingSpot, spot_id)
    if spot is None:
        return None

    timestamp = now or datetime.now()
    prev_status = spot.status

    if new_status == "occupied":
        spot.remaining_seconds = stay_seconds if stay_seconds and stay_seconds > 0 else random.randint(1800, 7200)
        if not spot.vehicle_tag:
            spot.vehicle_tag = f"MAN-{spot.id:04d}"
    else:
        spot.remaining_seconds = 0
        spot.vehicle_tag = None

    spot.status = new_status
    spot.confidence = 1.0
    spot.last_changed_at = timestamp

    lot = db.session.get(ParkingLot, spot.lot_id)
    if lot is not None:
        lot.updated_at = timestamp

    if prev_status != new_status:
        db.session.add(
            ParkingEventLog(
                spot_id=spot.id,
                lot_id=spot.lot_id,
                spot_code=spot.spot_code,
                prev_status=prev_status,
                new_status=new_status,
                source=source,
                confidence=1.0,
                created_at=timestamp,
            )
        )

    db.session.commit()
    return spot.to_dict()


def record_snapshots(now: datetime | None = None) -> None:
    """為所有停車區寫入一筆目前佔用率快照（由呼叫端負責或立即 commit）。"""
    timestamp = now or datetime.now()
    lots = ParkingLot.query.order_by(ParkingLot.id.asc()).all()
    counts = (
        db.session.query(ParkingSpot.lot_id, ParkingSpot.status, func.count(ParkingSpot.id))
        .group_by(ParkingSpot.lot_id, ParkingSpot.status)
        .all()
    )
    count_map: dict[int, dict[str, int]] = defaultdict(dict)
    for lot_id, status, cnt in counts:
        count_map[lot_id][status] = cnt

    for lot in lots:
        available = count_map[lot.id].get("available", 0)
        occupied = count_map[lot.id].get("occupied", 0)
        usable = available + occupied
        rate = round(occupied / usable, 4) if usable > 0 else 0.0
        db.session.add(
            OccupancySnapshot(
                lot_id=lot.id,
                occupied_count=occupied,
                available_count=available,
                occupancy_rate=rate,
                recorded_at=timestamp,
            )
        )
