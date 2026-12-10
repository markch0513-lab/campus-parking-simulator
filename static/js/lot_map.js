/* 停車場長方形平面圖（15 格 × 2 排／組，2 欄排列）與互動邏輯 */

(function () {
    const container = document.getElementById("parking-groups-container");
    if (!container) return;

    const zoneCode = container.dataset.zoneCode;
    const availEl = document.getElementById("lot-available-count");
    const occEl = document.getElementById("lot-occupied-count");
    const rateEl = document.getElementById("lot-occupancy-rate");
    const badgeEl = document.getElementById("lot-congestion-badge");
    const filterBtns = document.querySelectorAll(".filter-btn");
    const searchInput = document.getElementById("spot-search-input");
    const searchBtn = document.getElementById("btn-spot-search");
    const findNearestBtn = document.getElementById("btn-find-nearest");
    const quickToggleSwitch = document.getElementById("quick-toggle-switch");

    const inspectorTitle = document.getElementById("inspector-title");
    const inspectorMeta = document.getElementById("inspector-meta");
    const inspectorToggleBtn = document.getElementById("btn-inspector-toggle");

    let currentFilter = "all";
    let selectedSpotId = null;
    let highlightedSpotId = null;
    let isRendered = false;

    const spotMap = new Map();
    const cellMap = new Map();
    const codeToIdMap = new Map();

    function applyCellStyle(cell, spot) {
        cell.classList.remove("available", "occupied", "dimmed", "highlighted", "selected");
        cell.classList.add(spot.status);

        if (currentFilter !== "all" && spot.status !== currentFilter) {
            cell.classList.add("dimmed");
        }
        if (highlightedSpotId === spot.id) {
            cell.classList.add("highlighted");
        }
        if (selectedSpotId === spot.id) {
            cell.classList.add("selected");
        }

        const statusText = spot.status === "available" ? "空位" : "已停";
        cell.title = `${spot.spot_code}｜${statusText}｜第 ${spot.pair_group} 組 第 ${spot.row_in_group} 排 第 ${spot.grid_col} 格`;
    }

    function refreshAllCellStyles() {
        spotMap.forEach((spot, id) => {
            const cell = cellMap.get(id);
            if (cell) applyCellStyle(cell, spot);
        });
    }

    function updateInspector(spot) {
        if (!spot) return;
        const statusText = spot.status === "available" ? "空位（可停放）" : "已停放";
        inspectorTitle.textContent = `${spot.spot_code} — ${statusText}`;

        if (spot.status === "occupied") {
            const tag = spot.vehicle_tag || "SIM-0000";
            const rem = ParkingUI.formatDuration(spot.remaining_seconds);
            const conf = Math.round((Number(spot.confidence) || 1) * 100);
            inspectorMeta.textContent =
                `第 ${spot.pair_group} 組 · 第 ${spot.row_in_group} 排 第 ${spot.grid_col} 格｜識別碼 ${tag}｜預計停留 ${rem}（信心 ${conf}%）`;
            inspectorToggleBtn.textContent = "設為空位";
            inspectorToggleBtn.className = "btn btn-sm btn-outline-success";
        } else {
            inspectorMeta.textContent =
                `第 ${spot.pair_group} 組 · 第 ${spot.row_in_group} 排 第 ${spot.grid_col} 格｜目前可立即停放`;
            inspectorToggleBtn.textContent = "設為已停";
            inspectorToggleBtn.className = "btn btn-sm btn-outline-danger";
        }
        inspectorToggleBtn.classList.remove("d-none");
    }

    async function toggleSpotStatus(spot) {
        const targetStatus = spot.status === "available" ? "occupied" : "available";
        try {
            const res = await fetch(`/api/simulator/spots/${spot.id}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: targetStatus }),
            });
            if (res.ok) {
                await fetchZoneData();
                const updated = spotMap.get(spot.id);
                if (updated) updateInspector(updated);
            }
        } catch (err) {
            console.error("手動切換車位狀態失敗:", err);
        }
    }

    function renderGrid(spots) {
        container.replaceChildren();
        cellMap.clear();
        codeToIdMap.clear();

        // 依 pair_group 分組（每組 2 排 × 15 格 = 30 格）
        const groups = new Map();
        spots.forEach((spot) => {
            spotMap.set(spot.id, spot);
            codeToIdMap.set(spot.spot_code.toUpperCase(), spot.id);
            const gIdx = spot.pair_group || Math.floor((spot.grid_row - 1) / 2) + 1;
            if (!groups.has(gIdx)) {
                groups.set(gIdx, { row1: [], row2: [] });
            }
            const bucket = groups.get(gIdx);
            if ((spot.row_in_group || ((spot.grid_row - 1) % 2) + 1) === 1) {
                bucket.row1.push(spot);
            } else {
                bucket.row2.push(spot);
            }
        });

        const sortedGroupKeys = Array.from(groups.keys()).sort((a, b) => a - b);
        const frag = document.createDocumentFragment();

        sortedGroupKeys.forEach((gIdx) => {
            const groupData = groups.get(gIdx);
            const groupEl = document.createElement("div");
            groupEl.className = "spot-pair-group";

            const firstCode = groupData.row1[0]?.spot_code || "";
            const lastSpot = groupData.row2[groupData.row2.length - 1] || groupData.row1[groupData.row1.length - 1];
            const lastCode = lastSpot?.spot_code || "";

            const labelEl = document.createElement("div");
            labelEl.className = "group-label";
            const leftLabel = document.createElement("span");
            leftLabel.textContent = `第 ${gIdx} 組`;
            const rightLabel = document.createElement("span");
            rightLabel.textContent = `${firstCode} ~ ${lastCode}`;
            labelEl.appendChild(leftLabel);
            labelEl.appendChild(rightLabel);
            groupEl.appendChild(labelEl);

            [groupData.row1, groupData.row2].forEach((rowSpots) => {
                if (rowSpots.length === 0) return;
                const rowEl = document.createElement("div");
                rowEl.className = "spot-row-15";

                rowSpots.forEach((spot) => {
                    const cell = document.createElement("button");
                    cell.type = "button";
                    cell.className = "spot-cell";
                    cell.textContent = String(spot.grid_col);
                    cell.dataset.spotId = String(spot.id);
                    applyCellStyle(cell, spot);

                    cell.addEventListener("click", () => {
                        const latest = spotMap.get(spot.id) || spot;
                        selectedSpotId = latest.id;
                        highlightedSpotId = null;
                        refreshAllCellStyles();
                        updateInspector(latest);

                        if (quickToggleSwitch && quickToggleSwitch.checked) {
                            toggleSpotStatus(latest);
                        }
                    });

                    cellMap.set(spot.id, cell);
                    rowEl.appendChild(cell);
                });

                groupEl.appendChild(rowEl);
            });

            frag.appendChild(groupEl);
        });

        container.appendChild(frag);
        isRendered = true;
    }

    function updateZoneHeader(zone) {
        if (!zone) return;
        const pct = (zone.occupancy_rate * 100).toFixed(1);
        const cMeta = ParkingUI.getCongestionMeta(zone.congestion_level);

        if (availEl) availEl.textContent = zone.available_spots;
        if (occEl) occEl.textContent = zone.occupied_spots;
        if (rateEl) rateEl.textContent = `${pct}%`;
        if (badgeEl) {
            badgeEl.textContent = cMeta.label;
            badgeEl.className = `congestion-badge badge ${cMeta.badgeClass}`;
        }
    }

    async function fetchZoneData() {
        try {
            const res = await fetch(`/api/lots/${encodeURIComponent(zoneCode)}`);
            if (!res.ok) return;
            const body = await res.json();
            const zone = body.data?.zone;
            const spots = body.data?.spots || [];

            updateZoneHeader(zone);

            if (!isRendered) {
                renderGrid(spots);
            } else {
                spots.forEach((spot) => {
                    spotMap.set(spot.id, spot);
                    const cell = cellMap.get(spot.id);
                    if (cell) applyCellStyle(cell, spot);
                });
                if (selectedSpotId && spotMap.has(selectedSpotId)) {
                    updateInspector(spotMap.get(selectedSpotId));
                }
            }
        } catch (err) {
            console.error("讀取停車場格網失敗:", err);
        }
    }

    function focusSpotById(spotId) {
        const spot = spotMap.get(spotId);
        const cell = cellMap.get(spotId);
        if (!spot || !cell) return;

        highlightedSpotId = spot.id;
        selectedSpotId = spot.id;
        refreshAllCellStyles();
        updateInspector(spot);
        cell.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
    }

    filterBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            currentFilter = btn.dataset.filter;
            filterBtns.forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            refreshAllCellStyles();
        });
    });

    if (inspectorToggleBtn) {
        inspectorToggleBtn.addEventListener("click", () => {
            if (selectedSpotId && spotMap.has(selectedSpotId)) {
                toggleSpotStatus(spotMap.get(selectedSpotId));
            }
        });
    }

    function handleSpotSearch() {
        if (!searchInput) return;
        const code = searchInput.value.trim().toUpperCase();
        if (!code) return;
        const spotId = codeToIdMap.get(code);
        if (spotId) {
            focusSpotById(spotId);
        } else {
            inspectorTitle.textContent = `找不到車位編號：${code}`;
            inspectorMeta.textContent = "請確認編號格式，例如 A-001 或 B-015。";
            inspectorToggleBtn.classList.add("d-none");
        }
    }

    if (searchBtn) searchBtn.addEventListener("click", handleSpotSearch);
    if (searchInput) {
        searchInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") handleSpotSearch();
        });
    }

    if (findNearestBtn) {
        findNearestBtn.addEventListener("click", () => {
            let found = null;
            spotMap.forEach((spot) => {
                if (!found && spot.status === "available") {
                    found = spot;
                }
            });
            if (found) {
                focusSpotById(found.id);
            } else {
                inspectorTitle.textContent = "目前此區已無空位！";
                inspectorMeta.textContent = "建議切換查看另一座停車場，或於模擬器調整時段。";
                inspectorToggleBtn.classList.add("d-none");
            }
        });
    }

    function connectSSE() {
        if (typeof EventSource === "undefined") {
            setInterval(fetchZoneData, 2500);
            return;
        }
        const source = new EventSource("/api/stream/parking");
        source.addEventListener("parking_update", (event) => {
            const payload = JSON.parse(event.data);
            if (payload.meta?.simulator) {
                ParkingUI.updateNavbarClock(payload.meta.simulator);
            }
            fetchZoneData();
        });
    }

    fetchZoneData();
    connectSSE();
})();
