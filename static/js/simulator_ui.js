/* 模擬器控制台互動邏輯 */

(function () {
    const toastEl = document.getElementById("sim-action-toast");
    const timeEl = document.getElementById("sim-time-display");
    const periodEl = document.getElementById("sim-period-display");
    const targetRateEl = document.getElementById("sim-target-rate");
    const eventsCountEl = document.getElementById("sim-events-count");
    const modeEl = document.getElementById("sim-mode-display");
    const speedLabelEl = document.getElementById("sim-speed-label");

    const toggleBtn = document.getElementById("sim-btn-toggle");
    const normalBtn = document.getElementById("sim-btn-normal");
    const peakBtn = document.getElementById("sim-btn-peak-jam");
    const resetBtn = document.getElementById("sim-btn-reset");
    const customTimeInput = document.getElementById("custom-sim-time");
    const setTimeBtn = document.getElementById("btn-set-custom-time");
    const eventsListEl = document.getElementById("sim-events-list");

    const speedBtns = document.querySelectorAll(".sim-speed-btn");

    function showNotice(text, badgeClass) {
        if (!toastEl) return;
        toastEl.textContent = text;
        toastEl.className = `badge px-3 py-2 ${badgeClass || "text-bg-success"}`;
    }

    function updateSimulatorUI(sim, zones) {
        if (sim) {
            ParkingUI.updateNavbarClock(sim);
            if (timeEl) timeEl.textContent = ParkingUI.formatIsoTime(sim.simulated_time);
            if (periodEl) periodEl.textContent = sim.period_label || "";
            if (targetRateEl) targetRateEl.textContent = `${Math.round((sim.target_occupancy || 0) * 100)}%`;
            if (eventsCountEl) eventsCountEl.textContent = String(sim.total_events_generated || 0);
            if (modeEl) modeEl.textContent = `模式：${sim.mode === "peak_jam" ? "尖峰塞爆" : "正常潮汐"}`;
            if (speedLabelEl) speedLabelEl.textContent = `${sim.speed_multiplier}x`;
            if (toggleBtn) toggleBtn.textContent = sim.running ? "暫停模擬器" : "繼續運行";

            speedBtns.forEach((btn) => {
                const active = Number(btn.dataset.speed) === Number(sim.speed_multiplier);
                btn.classList.toggle("active", active);
                btn.classList.toggle("btn-dark", active);
                btn.classList.toggle("btn-outline-dark", !active);
            });
        }

        if (Array.isArray(zones)) {
            zones.forEach((z) => {
                const box = document.querySelector(`[data-sim-zone="${z.code}"]`);
                if (!box) return;
                const availEl = box.querySelector('[data-role="avail"]');
                const rateEl = box.querySelector('[data-role="rate"]');
                if (availEl) availEl.textContent = String(z.available_spots);
                if (rateEl) rateEl.textContent = `${(z.occupancy_rate * 100).toFixed(1)}%`;
            });
        }
    }

    function renderEvents(events) {
        if (!eventsListEl) return;
        eventsListEl.replaceChildren();
        if (!Array.isArray(events) || events.length === 0) {
            const empty = document.createElement("div");
            empty.className = "text-muted small text-center py-3";
            empty.textContent = "目前尚無事件紀錄。";
            eventsListEl.appendChild(empty);
            return;
        }
        events.forEach((ev) => eventsListEl.appendChild(ParkingUI.buildEventElement(ev)));
    }

    async function refreshAll() {
        try {
            const [summaryRes, eventsRes] = await Promise.all([
                fetch("/api/parking/summary"),
                fetch("/api/events/recent?limit=12"),
            ]);
            if (summaryRes.ok) {
                const summaryBody = await summaryRes.json();
                updateSimulatorUI(summaryBody.meta?.simulator, summaryBody.data);
            }
            if (eventsRes.ok) {
                const eventsBody = await eventsRes.json();
                renderEvents(eventsBody.data);
            }
        } catch (err) {
            console.error("更新控制台失敗:", err);
        }
    }

    async function sendControl(payload, noticeText) {
        try {
            const res = await fetch("/api/simulator/control", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const body = await res.json();
            if (res.ok && body.data) {
                updateSimulatorUI(body.data.simulator, body.data.summary);
                showNotice(noticeText || body.message || "指令執行成功", "text-bg-success");
                const evRes = await fetch("/api/events/recent?limit=12");
                if (evRes.ok) {
                    const evBody = await evRes.json();
                    renderEvents(evBody.data);
                }
            } else {
                showNotice(body.error || "指令失敗", "text-bg-danger");
            }
        } catch (err) {
            showNotice("連線錯誤", "text-bg-danger");
        }
    }

    if (toggleBtn) {
        toggleBtn.addEventListener("click", () => sendControl({ action: "toggle" }, "已切換運行狀態"));
    }
    if (normalBtn) {
        normalBtn.addEventListener("click", () => sendControl({ action: "normal" }, "已恢復正常潮汐模式"));
    }
    if (peakBtn) {
        peakBtn.addEventListener("click", () => sendControl({ action: "peak_jam" }, "已觸發尖峰塞爆模式！"));
    }
    if (resetBtn) {
        resetBtn.addEventListener("click", () => sendControl({ action: "clear_reset" }, "已清空所有車位並重設時間"));
    }

    speedBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            const spd = Number(btn.dataset.speed);
            sendControl({ speed_multiplier: spd }, `已切換為 ${spd}x 倍速`);
        });
    });

    document.querySelectorAll(".time-preset-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const targetTime = btn.dataset.time;
            if (customTimeInput) customTimeInput.value = targetTime;
            sendControl({ simulated_time: targetTime }, `已設定模擬時間為 ${targetTime}`);
        });
    });

    if (setTimeBtn && customTimeInput) {
        setTimeBtn.addEventListener("click", () => {
            if (!customTimeInput.value) return;
            sendControl({ simulated_time: customTimeInput.value }, `已設定模擬時間為 ${customTimeInput.value}`);
        });
    }

    document.querySelectorAll(".manual-tick-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const steps = Number(btn.dataset.steps || 1);
            try {
                const res = await fetch("/api/simulator/tick", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ steps }),
                });
                const body = await res.json();
                if (res.ok && body.data) {
                    showNotice(
                        `已推進 ${steps} 步（入場 ${body.data.total_arrivals} / 離場 ${body.data.total_departures}）`,
                        "text-bg-primary"
                    );
                    await refreshAll();
                }
            } catch (err) {
                showNotice("步進失敗", "text-bg-danger");
            }
        });
    });

    refreshAll();
    setInterval(refreshAll, 2000);
})();
