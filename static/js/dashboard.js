/* 首頁儀表板即時監控與模擬器快捷控制 */

(function () {
    const sseIndicator = document.getElementById("sse-indicator");
    const eventsListEl = document.getElementById("recent-events-list");
    const toggleBtn = document.getElementById("btn-toggle-sim");
    const peakBtn = document.getElementById("btn-peak-jam");
    const resetBtn = document.getElementById("btn-clear-reset");
    const speedBtns = document.querySelectorAll(".speed-btn");

    function updateSummaryUI(zones, meta) {
        if (meta) {
            const totalSpotsEl = document.getElementById("kpi-total-spots");
            const totalAvailEl = document.getElementById("kpi-total-available");
            const totalOccEl = document.getElementById("kpi-total-occupied");
            const overallRateEl = document.getElementById("kpi-overall-rate");
            const periodEl = document.getElementById("kpi-period-label");

            if (totalSpotsEl) totalSpotsEl.textContent = meta.total_spots;
            if (totalAvailEl) totalAvailEl.textContent = meta.total_available;
            if (totalOccEl) totalOccEl.textContent = meta.total_occupied;
            if (overallRateEl) {
                overallRateEl.textContent = `${(meta.overall_occupancy_rate * 100).toFixed(1)}%`;
            }
            if (meta.simulator) {
                ParkingUI.updateNavbarClock(meta.simulator);
                if (periodEl) periodEl.textContent = meta.simulator.period_label || "";
                if (toggleBtn) {
                    toggleBtn.textContent = meta.simulator.running ? "暫停模擬" : "繼續模擬";
                }
                speedBtns.forEach((btn) => {
                    const isCurrent = Number(btn.dataset.speed) === Number(meta.simulator.speed_multiplier);
                    btn.classList.toggle("active", isCurrent);
                    btn.classList.toggle("btn-secondary", isCurrent);
                    btn.classList.toggle("btn-outline-secondary", !isCurrent);
                });
            }
        }

        if (Array.isArray(zones)) {
            zones.forEach((zone) => {
                const card = document.querySelector(`[data-zone-card="${zone.code}"]`);
                if (!card) return;

                const availEl = card.querySelector('[data-role="available"]');
                const occEl = card.querySelector('[data-role="occupied"]');
                const totalEl = card.querySelector('[data-role="total"]');
                const rateEl = card.querySelector('[data-role="rate"]');
                const progressEl = card.querySelector('[data-role="progress"]');
                const badgeEl = card.querySelector('[data-role="congestion"]');

                const pct = (zone.occupancy_rate * 100).toFixed(1);
                const cMeta = ParkingUI.getCongestionMeta(zone.congestion_level);

                if (availEl) availEl.textContent = zone.available_spots;
                if (occEl) occEl.textContent = zone.occupied_spots;
                if (totalEl) totalEl.textContent = zone.total_spots;
                if (rateEl) rateEl.textContent = `${pct}%`;

                if (progressEl) {
                    progressEl.style.width = `${pct}%`;
                    progressEl.className = `progress-bar ${cMeta.barClass}`;
                }
                if (badgeEl) {
                    badgeEl.textContent = cMeta.label;
                    badgeEl.className = `congestion-badge badge ${cMeta.badgeClass}`;
                }
            });
        }
    }

    function updateEventsUI(events) {
        if (!eventsListEl) return;
        eventsListEl.replaceChildren();
        if (!Array.isArray(events) || events.length === 0) {
            const empty = document.createElement("div");
            empty.className = "text-muted small text-center py-4";
            empty.textContent = "目前尚無感測異動紀錄。";
            eventsListEl.appendChild(empty);
            return;
        }
        events.forEach((ev) => {
            eventsListEl.appendChild(ParkingUI.buildEventElement(ev));
        });
    }

    async function fetchSnapshot() {
        try {
            const [summaryRes, eventsRes] = await Promise.all([
                fetch("/api/parking/summary"),
                fetch("/api/events/recent?limit=10"),
            ]);
            if (summaryRes.ok) {
                const summaryData = await summaryRes.json();
                updateSummaryUI(summaryData.data, summaryData.meta);
            }
            if (eventsRes.ok) {
                const eventsData = await eventsRes.json();
                updateEventsUI(eventsData.data);
            }
        } catch (err) {
            console.error("更新儀表板資料失敗:", err);
        }
    }

    async function sendSimulatorControl(payload) {
        try {
            const res = await fetch("/api/simulator/control", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            if (res.ok) {
                const body = await res.json();
                if (body.data) {
                    updateSummaryUI(body.data.summary, {
                        ...body.data.meta,
                        simulator: body.data.simulator,
                    });
                }
                const eventsRes = await fetch("/api/events/recent?limit=10");
                if (eventsRes.ok) {
                    const eventsData = await eventsRes.json();
                    updateEventsUI(eventsData.data);
                }
            }
        } catch (err) {
            console.error("模擬器控制失敗:", err);
        }
    }

    if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
            sendSimulatorControl({ action: "toggle" });
        });
    }

    speedBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            sendSimulatorControl({ speed_multiplier: Number(btn.dataset.speed) });
        });
    });

    if (peakBtn) {
        peakBtn.addEventListener("click", () => {
            sendSimulatorControl({ action: "peak_jam" });
        });
    }

    if (resetBtn) {
        resetBtn.addEventListener("click", () => {
            sendSimulatorControl({ action: "clear_reset" });
        });
    }

    document.querySelectorAll(".btn-recommend").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const zoneCode = btn.dataset.zone;
            const card = btn.closest("[data-zone-card]");
            const resultEl = card ? card.querySelector('[data-role="recommend-result"]') : null;
            if (!resultEl) return;

            resultEl.classList.remove("d-none");
            resultEl.textContent = "搜尋最近空位中...";
            try {
                const res = await fetch(`/api/spots/search?zone_id=${encodeURIComponent(zoneCode)}&limit=1`);
                const body = await res.json();
                if (res.ok && Array.isArray(body.data) && body.data.length > 0) {
                    const spot = body.data[0];
                    resultEl.className = "small mt-2 text-success fw-semibold";
                    resultEl.textContent = `推薦空位：${spot.spot_code}（第 ${spot.pair_group} 組 · 第 ${spot.row_in_group} 排 第 ${spot.grid_col} 格）`;
                } else {
                    resultEl.className = "small mt-2 text-danger fw-semibold";
                    resultEl.textContent = "目前該區已無空位！";
                }
            } catch (err) {
                resultEl.className = "small mt-2 text-danger";
                resultEl.textContent = "查詢空位時發生錯誤。";
            }
        });
    });

    function connectSSE() {
        if (typeof EventSource === "undefined") {
            setInterval(fetchSnapshot, 2500);
            return;
        }
        const source = new EventSource("/api/stream/parking");
        source.addEventListener("parking_update", (event) => {
            if (sseIndicator) {
                sseIndicator.textContent = "即時串流中";
                sseIndicator.className = "badge text-bg-success";
            }
            const payload = JSON.parse(event.data);
            updateSummaryUI(payload.summary, payload.meta);
            updateEventsUI(payload.recent_events);
        });
        source.onerror = () => {
            if (sseIndicator) {
                sseIndicator.textContent = "自動重連中...";
                sseIndicator.className = "badge text-bg-warning";
            }
        };
    }

    fetchSnapshot();
    connectSSE();
})();
