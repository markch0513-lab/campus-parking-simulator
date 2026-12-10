"""校園停車場狀態模擬引擎（支援校園作息、獨立車位倒數與時間加速倍率）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import random
import threading
from typing import TYPE_CHECKING

from sqlalchemy import func, update

from .models import (
    db,
    ParkingLot,
    ParkingSpot,
    ParkingEventLog,
    OccupancySnapshot,
)

if TYPE_CHECKING:
    from flask import Flask


@dataclass(frozen=True)
class ScheduleProfile:
    """特定時段之校園車流參數設定。"""

    period_key: str
    period_label: str
    target_occupancy: float
    arrival_rate_factor: float
    departure_decay_factor: float
    min_dwell_seconds: int
    max_dwell_seconds: int


def get_schedule_profile(sim_time: datetime, mode: str = "normal") -> ScheduleProfile:
    """依據模擬時間與運作模式回傳車流參數。"""
    if mode == "peak_jam":
        return ScheduleProfile(
            period_key="peak_jam",
            period_label="尖峰塞爆模式",
            target_occupancy=0.96,
            arrival_rate_factor=2.5,
            departure_decay_factor=0.35,
            min_dwell_seconds=3600,
            max_dwell_seconds=14400,
        )

    minutes = sim_time.hour * 60 + sim_time.minute

    # 07:30 - 09:00 早八尖峰進場
    if 450 <= minutes < 540:
        return ScheduleProfile(
            period_key="morning_rush",
            period_label="早八尖峰進場期",
            target_occupancy=0.88,
            arrival_rate_factor=1.8,
            departure_decay_factor=0.6,
            min_dwell_seconds=3600,
            max_dwell_seconds=28800,
        )
    # 09:00 - 12:00 上午課間平穩期
    if 540 <= minutes < 720:
        return ScheduleProfile(
            period_key="morning_steady",
            period_label="上午平穩期",
            target_occupancy=0.78,
            arrival_rate_factor=0.8,
            departure_decay_factor=1.0,
            min_dwell_seconds=2700,
            max_dwell_seconds=14400,
        )
    # 12:00 - 13:30 中午尖峰進場
    if 720 <= minutes < 810:
        return ScheduleProfile(
            period_key="noon_rush",
            period_label="中午尖峰進場期",
            target_occupancy=0.90,
            arrival_rate_factor=1.7,
            departure_decay_factor=1.0,
            min_dwell_seconds=2400,
            max_dwell_seconds=16200,
        )
    # 13:30 - 17:00 下午平穩期
    if 810 <= minutes < 1020:
        return ScheduleProfile(
            period_key="afternoon_steady",
            period_label="下午平穩期",
            target_occupancy=0.72,
            arrival_rate_factor=0.75,
            departure_decay_factor=1.1,
            min_dwell_seconds=2400,
            max_dwell_seconds=10800,
        )
    # 17:00 - 19:00 傍晚離場高峰
    if 1020 <= minutes < 1140:
        return ScheduleProfile(
            period_key="evening_exit",
            period_label="傍晚離場高峰期",
            target_occupancy=0.22,
            arrival_rate_factor=0.12,
            departure_decay_factor=3.0,
            min_dwell_seconds=1200,
            max_dwell_seconds=4500,
        )
    # 19:00 - 22:00 夜間社團與進修期
    if 1140 <= minutes < 1320:
        return ScheduleProfile(
            period_key="night_activity",
            period_label="夜間活動期",
            target_occupancy=0.20,
            arrival_rate_factor=0.35,
            departure_decay_factor=1.5,
            min_dwell_seconds=1500,
            max_dwell_seconds=7200,
        )
    # 06:30 - 07:30 清晨緩升期
    if 390 <= minutes < 450:
        return ScheduleProfile(
            period_key="early_morning",
            period_label="清晨緩升期",
            target_occupancy=0.30,
            arrival_rate_factor=0.9,
            departure_decay_factor=0.8,
            min_dwell_seconds=3600,
            max_dwell_seconds=18000,
        )
    # 22:00 - 06:30 深夜離峰期
    return ScheduleProfile(
        period_key="late_night",
        period_label="深夜離峰期",
        target_occupancy=0.10,
        arrival_rate_factor=0.1,
        departure_decay_factor=1.4,
        min_dwell_seconds=1200,
        max_dwell_seconds=5400,
    )


class ParkingSimulator:
    """校園停車場虛擬攝影機與狀態模擬引擎。"""

    def __init__(
        self,
        tick_interval: float = 1.0,
        speed_multiplier: float = 1.0,
        initial_time: datetime | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._app: Flask | None = None

        self.running: bool = True
        self.tick_interval: float = max(0.2, float(tick_interval))
        self.speed_multiplier: float = max(0.1, float(speed_multiplier))
        self.mode: str = "normal"  # normal | peak_jam
        self.sim_time: datetime = (initial_time or datetime.now()).replace(microsecond=0)
        self.total_ticks: int = 0
        self.total_events_generated: int = 0
        self._seconds_since_snapshot: int = 0
        self._rng = random.Random()

    def attach_app(self, app: Flask) -> None:
        """綁定 Flask 應用程式實例。"""
        self._app = app

    def start_background(self, app: Flask) -> None:
        """啟動背景模擬 Daemon 執行緒（冪等）。"""
        self._app = app
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="parking-simulator-thread",
                daemon=True,
            )
            self._thread.start()

    def stop_background(self) -> None:
        """停止背景模擬執行緒。"""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def _run_loop(self) -> None:
        """背景迴圈：固定真實間隔喚醒並於 paused=False 時步進。"""
        while not self._stop_event.wait(self.tick_interval):
            if self._app is None:
                continue
            with self._lock:
                is_running = self.running
                interval = self.tick_interval
            if not is_running:
                continue
            try:
                with self._app.app_context():
                    self.tick(real_dt=interval)
            except Exception as exc:  # pragma: no cover - 背景防呆紀錄
                self._app.logger.exception("模擬器背景執行發生錯誤: %s", exc)

    def get_status(self) -> dict:
        """回傳目前模擬器運行狀態與時段資訊。"""
        with self._lock:
            profile = get_schedule_profile(self.sim_time, self.mode)
            return {
                "running": self.running,
                "paused": not self.running,
                "speed_multiplier": self.speed_multiplier,
                "tick_interval": self.tick_interval,
                "mode": self.mode,
                "simulated_time": self.sim_time.isoformat(timespec="seconds"),
                "period_key": profile.period_key,
                "period_label": profile.period_label,
                "target_occupancy": profile.target_occupancy,
                "total_ticks": self.total_ticks,
                "total_events_generated": self.total_events_generated,
            }

    def set_running(self, running: bool) -> dict:
        """切換模擬器暫停／繼續狀態。"""
        with self._lock:
            self.running = bool(running)
        return self.get_status()

    def set_speed_multiplier(self, multiplier: float) -> dict:
        """設定模擬時間加速倍率（支援 1x, 10x, 60x 等）。"""
        value = float(multiplier)
        if value < 0.1 or value > 3600.0:
            raise ValueError("模擬時間倍率須介於 0.1 至 3600 之間")
        with self._lock:
            self.speed_multiplier = round(value, 2)
        return self.get_status()

    def set_tick_interval(self, interval: float) -> dict:
        """設定背景執行緒更新間隔秒數。"""
        value = float(interval)
        if value < 0.2 or value > 10.0:
            raise ValueError("更新間隔須介於 0.2 至 10.0 秒之間")
        with self._lock:
            self.tick_interval = round(value, 2)
        return self.get_status()

    def set_simulated_time(self, sim_time: datetime) -> dict:
        """手動設定模擬虛擬時鐘。"""
        with self._lock:
            self.sim_time = sim_time.replace(microsecond=0)
        return self.get_status()

    def set_mode(self, mode: str) -> dict:
        """設定模擬器運作模式。"""
        if mode not in ("normal", "peak_jam"):
            raise ValueError(f"不支援的模擬模式：{mode}")
        with self._lock:
            self.mode = mode
        return self.get_status()

    def warmup_initial_occupancy(self, rng: random.Random | None = None) -> dict:
        """首次啟動時依目前模擬時段預填合理車輛，避免空白等待。"""
        rand = rng or self._rng
        with self._lock:
            current_time = self.sim_time
            current_mode = self.mode

        profile = get_schedule_profile(current_time, current_mode)
        return self._fill_to_ratio(
            target_ratio=profile.target_occupancy,
            min_dwell=profile.min_dwell_seconds,
            max_dwell=profile.max_dwell_seconds,
            timestamp=current_time,
            source="simulator",
            rand=rand,
        )

    def trigger_peak_jam(self, rng: random.Random | None = None) -> dict:
        """一鍵觸發「尖峰塞爆」模式：立即將各區填滿至高佔用並鎖定高壓模式。"""
        rand = rng or self._rng
        with self._lock:
            self.mode = "peak_jam"
            current_time = self.sim_time

        profile = get_schedule_profile(current_time, "peak_jam")
        result = self._fill_to_ratio(
            target_ratio=0.95,
            min_dwell=profile.min_dwell_seconds,
            max_dwell=profile.max_dwell_seconds,
            timestamp=current_time,
            source="simulator",
            rand=rand,
        )
        return {**result, "simulator": self.get_status()}

    def reset_all(self, reset_time_to_night: bool = True) -> dict:
        """一鍵觸發「清空重置」模式：釋放所有已停放車位並重設為正常低峰基準。"""
        with self._lock:
            self.mode = "normal"
            if reset_time_to_night:
                self.sim_time = self.sim_time.replace(hour=2, minute=0, second=0, microsecond=0)
            timestamp = self.sim_time

        occupied_count = ParkingSpot.query.filter(ParkingSpot.status == "occupied").count()

        db.session.execute(
            update(ParkingSpot)
            .where(ParkingSpot.status == "occupied")
            .values(
                status="available",
                remaining_seconds=0,
                vehicle_tag=None,
                confidence=1.0,
                last_changed_at=timestamp,
            )
        )
        db.session.execute(update(ParkingLot).values(updated_at=timestamp))

        self._write_snapshots_unlocked(timestamp)
        db.session.commit()

        return {
            "cleared_spots": occupied_count,
            "simulator": self.get_status(),
        }

    def _fill_to_ratio(
        self,
        target_ratio: float,
        min_dwell: int,
        max_dwell: int,
        timestamp: datetime,
        source: str,
        rand: random.Random,
    ) -> dict:
        """將各停車區補足至目標佔用率，並為每格車位配置獨立停留倒數。"""
        lots = ParkingLot.query.filter(ParkingLot.is_open.is_(True)).order_by(ParkingLot.id.asc()).all()
        filled_total = 0

        for lot in lots:
            spots = ParkingSpot.query.filter(
                ParkingSpot.lot_id == lot.id,
                ParkingSpot.status.in_(("available", "occupied")),
            ).all()
            usable = len(spots)
            if usable == 0:
                continue

            occupied = [s for s in spots if s.status == "occupied"]
            available = [s for s in spots if s.status == "available"]
            desired = min(usable, max(0, round(usable * target_ratio)))
            needed = desired - len(occupied)
            if needed <= 0 or not available:
                continue

            chosen = rand.sample(available, min(needed, len(available)))
            for spot in chosen:
                spot.status = "occupied"
                spot.remaining_seconds = rand.randint(min_dwell, max_dwell)
                spot.vehicle_tag = f"SIM-{rand.randint(1000, 9999)}"
                spot.confidence = round(rand.uniform(0.90, 0.99), 2)
                spot.last_changed_at = timestamp
                db.session.add(
                    ParkingEventLog(
                        spot_id=spot.id,
                        lot_id=lot.id,
                        spot_code=spot.spot_code,
                        prev_status="available",
                        new_status="occupied",
                        source=source,
                        confidence=spot.confidence,
                        created_at=timestamp,
                    )
                )
                filled_total += 1

            lot.updated_at = timestamp

        self._write_snapshots_unlocked(timestamp)
        db.session.commit()

        with self._lock:
            self.total_events_generated += filled_total

        return {"filled_spots": filled_total}

    def tick(
        self,
        real_dt: float | None = None,
        now: datetime | None = None,
        rng: random.Random | None = None,
    ) -> dict:
        """執行單次確定性模擬步進：推進虛擬時鐘、遞減車位倒數並產生進出場事件。"""
        rand = rng or self._rng
        dt_real = self.tick_interval if real_dt is None else max(0.0, float(real_dt))

        with self._lock:
            sim_dt = max(1, int(round(dt_real * self.speed_multiplier)))
            if now is not None:
                self.sim_time = now.replace(microsecond=0)
            else:
                self.sim_time = self.sim_time + timedelta(seconds=sim_dt)
            current_time = self.sim_time
            current_mode = self.mode

        profile = get_schedule_profile(current_time, current_mode)
        decay_dt = max(1, int(round(sim_dt * profile.departure_decay_factor)))

        # 1. 批次遞減所有已停放車位的獨立停留倒數
        db.session.execute(
            update(ParkingSpot)
            .where(ParkingSpot.status == "occupied")
            .values(remaining_seconds=func.max(0, ParkingSpot.remaining_seconds - decay_dt))
        )

        # 2. 釋放倒數歸零之車位（離場）
        expired_spots = ParkingSpot.query.filter(
            ParkingSpot.status == "occupied",
            ParkingSpot.remaining_seconds <= 0,
        ).all()

        departures = 0
        touched_lot_ids: set[int] = set()
        for spot in expired_spots:
            spot.status = "available"
            spot.remaining_seconds = 0
            spot.vehicle_tag = None
            spot.confidence = round(rand.uniform(0.91, 0.99), 2)
            spot.last_changed_at = current_time
            touched_lot_ids.add(spot.lot_id)
            departures += 1
            db.session.add(
                ParkingEventLog(
                    spot_id=spot.id,
                    lot_id=spot.lot_id,
                    spot_code=spot.spot_code,
                    prev_status="occupied",
                    new_status="available",
                    source="simulator",
                    confidence=spot.confidence,
                    created_at=current_time,
                )
            )

        # 3. 依時段目標佔用率與進場率計算各區本輪入場車輛
        lots = ParkingLot.query.filter(ParkingLot.is_open.is_(True)).order_by(ParkingLot.id.asc()).all()
        counts = (
            db.session.query(ParkingSpot.lot_id, ParkingSpot.status, func.count(ParkingSpot.id))
            .group_by(ParkingSpot.lot_id, ParkingSpot.status)
            .all()
        )
        lot_counts: dict[int, dict[str, int]] = {}
        for lot_id, status, cnt in counts:
            lot_counts.setdefault(lot_id, {})[status] = cnt

        arrivals = 0
        for lot in lots:
            c = lot_counts.get(lot.id, {})
            available_cnt = c.get("available", 0)
            occupied_cnt = c.get("occupied", 0)
            usable = available_cnt + occupied_cnt
            if usable == 0 or available_cnt == 0:
                continue

            desired_occupied = round(usable * profile.target_occupancy)
            deficit = desired_occupied - occupied_cnt

            # 即使接近目標佔用率仍保留少量自然進場替換，低谷／傍晚離場則幾乎不進場
            if deficit > 0:
                expected_arrivals = (
                    (deficit * min(1.0, sim_dt / 1800.0)) * profile.arrival_rate_factor
                    + (usable * 0.002 * (sim_dt / 60.0) * profile.arrival_rate_factor)
                )
            else:
                expected_arrivals = usable * 0.0012 * (sim_dt / 60.0) * profile.arrival_rate_factor

            # 以機率補齊小數期望值，確保 1x 慢速模式也能平滑流動而不隨機暴衝
            max_per_tick = max(1, int(usable * 0.08))
            whole = int(expected_arrivals)
            frac = expected_arrivals - whole
            num_arrivals = min(available_cnt, max_per_tick, whole + (1 if rand.random() < frac else 0))

            if num_arrivals <= 0:
                continue

            available_spots = ParkingSpot.query.filter(
                ParkingSpot.lot_id == lot.id,
                ParkingSpot.status == "available",
            ).all()
            if not available_spots:
                continue

            chosen = rand.sample(available_spots, min(num_arrivals, len(available_spots)))
            for spot in chosen:
                spot.status = "occupied"
                spot.remaining_seconds = rand.randint(
                    profile.min_dwell_seconds,
                    profile.max_dwell_seconds,
                )
                spot.vehicle_tag = f"SIM-{rand.randint(1000, 9999)}"
                spot.confidence = round(rand.uniform(0.89, 0.99), 2)
                spot.last_changed_at = current_time
                touched_lot_ids.add(lot.id)
                arrivals += 1
                db.session.add(
                    ParkingEventLog(
                        spot_id=spot.id,
                        lot_id=lot.id,
                        spot_code=spot.spot_code,
                        prev_status="available",
                        new_status="occupied",
                        source="simulator",
                        confidence=spot.confidence,
                        created_at=current_time,
                    )
                )

        if touched_lot_ids:
            db.session.execute(
                update(ParkingLot)
                .where(ParkingLot.id.in_(touched_lot_ids))
                .values(updated_at=current_time)
            )

        with self._lock:
            self.total_ticks += 1
            self.total_events_generated += arrivals + departures
            self._seconds_since_snapshot += sim_dt
            should_snapshot = self._seconds_since_snapshot >= 60
            if should_snapshot:
                self._seconds_since_snapshot = 0

        if should_snapshot:
            self._write_snapshots_unlocked(current_time)

        db.session.commit()

        return {
            "simulated_time": current_time.isoformat(timespec="seconds"),
            "sim_dt_seconds": sim_dt,
            "period_label": profile.period_label,
            "arrivals": arrivals,
            "departures": departures,
        }

    def _write_snapshots_unlocked(self, timestamp: datetime) -> None:
        """寫入目前各停車區佔用率快照（不自行 commit）。"""
        lots = ParkingLot.query.order_by(ParkingLot.id.asc()).all()
        counts = (
            db.session.query(ParkingSpot.lot_id, ParkingSpot.status, func.count(ParkingSpot.id))
            .group_by(ParkingSpot.lot_id, ParkingSpot.status)
            .all()
        )
        lot_counts: dict[int, dict[str, int]] = {}
        for lot_id, status, cnt in counts:
            lot_counts.setdefault(lot_id, {})[status] = cnt

        for lot in lots:
            c = lot_counts.get(lot.id, {})
            available = c.get("available", 0)
            occupied = c.get("occupied", 0)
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


simulator = ParkingSimulator()
