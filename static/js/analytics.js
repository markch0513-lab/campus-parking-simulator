/* 佔用率趨勢分析圖表 (Chart.js) */

(function () {
    const lineCanvas = document.getElementById("occupancy-line-chart");
    const barCanvas = document.getElementById("current-bar-chart");
    const tbody = document.getElementById("analytics-summary-tbody");
    const refreshBtn = document.getElementById("btn-refresh-chart");
    const sampleBtn = document.getElementById("btn-fast-sample");

    let lineChart = null;
    let barChart = null;

    const SERIES_COLORS = {
        yanyang: { border: "#2563eb", bg: "rgba(37, 99, 235, 0.14)" },
        dorm_1: { border: "#16a34a", bg: "rgba(22, 163, 74, 0.14)" },
    };

    function renderLineChart(seriesList) {
        if (!lineCanvas || typeof Chart === "undefined") return;

        const maxLen = Math.max(0, ...seriesList.map((s) => s.points.length));
        const basePoints = seriesList[0]?.points || [];
        const labels = basePoints.map((p) => ParkingUI.formatIsoTime(p.recorded_at));
        if (labels.length < maxLen) {
            const longest = seriesList.reduce((a, b) => (b.points.length > a.points.length ? b : a), { points: [] });
            labels.length = 0;
            longest.points.forEach((p) => labels.push(ParkingUI.formatIsoTime(p.recorded_at)));
        }

        const datasets = seriesList.map((s) => {
            const style = SERIES_COLORS[s.zone_id] || { border: "#0f172a", bg: "rgba(15, 23, 42, 0.1)" };
            return {
                label: s.name,
                data: s.points.map((p) => Number((p.occupancy_rate * 100).toFixed(1))),
                borderColor: style.border,
                backgroundColor: style.bg,
                fill: true,
                tension: 0.28,
                pointRadius: 3,
            };
        });

        if (lineChart) {
            lineChart.data.labels = labels;
            lineChart.data.datasets = datasets;
            lineChart.update();
            return;
        }

        lineChart = new Chart(lineCanvas, {
            type: "line",
            data: { labels, datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        min: 0,
                        max: 100,
                        ticks: { callback: (v) => `${v}%` },
                    },
                },
                plugins: {
                    legend: { position: "top" },
                },
            },
        });
    }

    function renderBarChart(zones) {
        if (!barCanvas || typeof Chart === "undefined") return;

        const labels = zones.map((z) => z.name);
        const availableData = zones.map((z) => z.available_spots);
        const occupiedData = zones.map((z) => z.occupied_spots);

        if (barChart) {
            barChart.data.labels = labels;
            barChart.data.datasets[0].data = availableData;
            barChart.data.datasets[1].data = occupiedData;
            barChart.update();
            return;
        }

        barChart = new Chart(barCanvas, {
            type: "bar",
            data: {
                labels,
                datasets: [
                    {
                        label: "空位",
                        data: availableData,
                        backgroundColor: "#22c55e",
                    },
                    {
                        label: "已停",
                        data: occupiedData,
                        backgroundColor: "#ef4444",
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { stacked: true },
                    y: { stacked: true, beginAtZero: true },
                },
            },
        });
    }

    function renderTable(zones, seriesList) {
        if (!tbody) return;
        tbody.replaceChildren();

        const peakMap = new Map();
        seriesList.forEach((s) => {
            const maxRate = s.points.reduce((acc, p) => Math.max(acc, p.occupancy_rate || 0), 0);
            peakMap.set(s.zone_id, maxRate);
        });

        zones.forEach((z) => {
            const tr = document.createElement("tr");

            const tdName = document.createElement("td");
            tdName.className = "fw-bold";
            tdName.textContent = z.name;

            const tdTotal = document.createElement("td");
            tdTotal.textContent = String(z.total_spots);

            const tdAvail = document.createElement("td");
            tdAvail.className = "text-success fw-semibold";
            tdAvail.textContent = String(z.available_spots);

            const tdRate = document.createElement("td");
            tdRate.textContent = `${(z.occupancy_rate * 100).toFixed(1)}%`;

            const tdPeak = document.createElement("td");
            const peakRate = peakMap.get(z.code) ?? z.occupancy_rate;
            tdPeak.textContent = `${(peakRate * 100).toFixed(1)}%`;

            tr.appendChild(tdName);
            tr.appendChild(tdTotal);
            tr.appendChild(tdAvail);
            tr.appendChild(tdRate);
            tr.appendChild(tdPeak);
            tbody.appendChild(tr);
        });
    }

    async function loadAnalytics() {
        try {
            const [seriesRes, summaryRes] = await Promise.all([
                fetch("/api/analytics/occupancy?limit=60"),
                fetch("/api/parking/summary"),
            ]);
            if (!seriesRes.ok || !summaryRes.ok) return;

            const seriesBody = await seriesRes.json();
            const summaryBody = await summaryRes.json();

            if (summaryBody.meta?.simulator) {
                ParkingUI.updateNavbarClock(summaryBody.meta.simulator);
            }

            renderLineChart(seriesBody.data || []);
            renderBarChart(summaryBody.data || []);
            renderTable(summaryBody.data || [], seriesBody.data || []);
        } catch (err) {
            console.error("讀取分析資料失敗:", err);
        }
    }

    if (refreshBtn) {
        refreshBtn.addEventListener("click", loadAnalytics);
    }

    if (sampleBtn) {
        sampleBtn.addEventListener("click", async () => {
            sampleBtn.disabled = true;
            sampleBtn.textContent = "模擬推演中...";
            try {
                await fetch("/api/simulator/tick", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ steps: 20, real_dt: 30 }),
                });
                await loadAnalytics();
            } finally {
                sampleBtn.disabled = false;
                sampleBtn.textContent = "推進 20 步並更新圖表";
            }
        });
    }

    loadAnalytics();
    setInterval(loadAnalytics, 5000);
})();
