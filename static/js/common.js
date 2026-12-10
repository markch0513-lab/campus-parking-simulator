/* 全站共用工具函式（使用安全 DOM 更新，不拼貼 innerHTML） */

window.ParkingUI = (function () {
    const CONGESTION_META = {
        smooth: { label: "車位充裕", badgeClass: "bg-success-subtle text-success border border-success-subtle", barClass: "bg-success" },
        moderate: { label: "車位尚可", badgeClass: "bg-primary-subtle text-primary border border-primary-subtle", barClass: "bg-primary" },
        crowded: { label: "車位偏滿", badgeClass: "bg-warning-subtle text-warning-emphasis border border-warning-subtle", barClass: "bg-warning" },
        full: { label: "幾近滿位", badgeClass: "bg-danger-subtle text-danger border border-danger-subtle", barClass: "bg-danger" },
    };

    function getCongestionMeta(level) {
        return CONGESTION_META[level] || CONGESTION_META.smooth;
    }

    function formatIsoTime(isoStr) {
        if (!isoStr) return "--:--:--";
        const parts = String(isoStr).split("T");
        return parts.length > 1 ? parts[1].slice(0, 8) : isoStr;
    }

    function formatIsoDateTime(isoStr) {
        if (!isoStr) return "--";
        return String(isoStr).replace("T", " ").slice(0, 19);
    }

    function formatDuration(seconds) {
        const sec = Math.max(0, Number(seconds) || 0);
        if (sec === 0) return "—";
        const hrs = Math.floor(sec / 3600);
        const mins = Math.floor((sec % 3600) / 60);
        const rem = sec % 60;
        if (hrs > 0) return `${hrs} 小時 ${mins} 分`;
        if (mins > 0) return `${mins} 分 ${rem} 秒`;
        return `${rem} 秒`;
    }

    function updateNavbarClock(sim) {
        if (!sim) return;
        const clockEl = document.getElementById("nav-sim-clock");
        const periodEl = document.getElementById("nav-sim-period");
        const stateEl = document.getElementById("nav-sim-state");
        if (clockEl) clockEl.textContent = formatIsoTime(sim.simulated_time);
        if (periodEl) periodEl.textContent = sim.period_label || "";
        if (stateEl) {
            stateEl.textContent = sim.running ? `${sim.speed_multiplier}x 運行中` : "已暫停";
            stateEl.className = sim.running
                ? "badge rounded-pill text-bg-success ms-1"
                : "badge rounded-pill text-bg-secondary ms-1";
        }
    }

    function buildEventElement(ev) {
        const isArrival = ev.new_status === "occupied";
        const item = document.createElement("div");
        item.className = `event-item mb-2 ${isArrival ? "arrival" : "departure"}`;

        const topRow = document.createElement("div");
        topRow.className = "d-flex justify-content-between align-items-center";

        const left = document.createElement("div");
        const badge = document.createElement("span");
        badge.className = isArrival
            ? "badge text-bg-danger me-2"
            : "badge text-bg-success me-2";
        badge.textContent = isArrival ? "進場停入" : "離場釋出";

        const title = document.createElement("strong");
        title.textContent = `${ev.zone_name || ev.zone_id} · ${ev.spot_code}`;

        left.appendChild(badge);
        left.appendChild(title);

        const timeSpan = document.createElement("small");
        timeSpan.className = "text-muted";
        timeSpan.textContent = formatIsoTime(ev.created_at);

        topRow.appendChild(left);
        topRow.appendChild(timeSpan);

        const subRow = document.createElement("div");
        subRow.className = "small text-muted mt-1";
        const sourceLabel = ev.source === "manual_override" ? "手動切換" : "模擬攝影機";
        const confPct = Math.round((Number(ev.confidence) || 1) * 100);
        subRow.textContent = `${sourceLabel}（辨識信心 ${confPct}%）`;

        item.appendChild(topRow);
        item.appendChild(subRow);
        return item;
    }

    return {
        getCongestionMeta,
        formatIsoTime,
        formatIsoDateTime,
        formatDuration,
        updateNavbarClock,
        buildEventElement,
    };
})();
