"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const options = JSON.parse(document.getElementById("app-options-json").textContent || "{}");
  let csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  const state = {
    user: null,
    activeSection: "overview",
    shipments: [],
    shipmentsPage: 1,
    shipmentsLimit: 25,
    pickupAddresses: [],
    settings: null,
    dashboardData: null,
    chartMode: "count",
    editingShipmentId: null,
    activeDetailShipment: null,
    editingUserId: null,
    editingPickupId: null,
    bulkPreviewRows: [],
    bulkFile: null,
    confirmCallback: null,
    cameraStream: null,
    cameraTimer: null,
  };

  function renderTableSkeleton(tbody, colCount, rowCount = 4) {
    if (!tbody) return;
    tbody.replaceChildren();
    tbody.classList.add("skeleton");
    tbody.setAttribute("aria-busy", "true");
    for (let r = 0; r < rowCount; r += 1) {
      const cells = [];
      for (let c = 0; c < colCount; c += 1) {
        cells.push(el("td", {}, [el("span", { className: `skeleton-bar${c === 0 ? " is-lg" : ""}` })]));
      }
      tbody.appendChild(el("tr", { "aria-hidden": "true" }, cells));
    }
  }

  function clearTableBusy(tbody) {
    if (!tbody) return;
    tbody.classList.remove("skeleton");
    tbody.removeAttribute("aria-busy");
  }

  let documentsLoadPromise = null;
  function ensureDocumentsLoaded() {
    if (window.buildInvoiceDocument && window.buildBillTDocument) {
      return Promise.resolve(true);
    }
    if (documentsLoadPromise) return documentsLoadPromise;
    documentsLoadPromise = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = "/static/js/documents.min.js?v=28";
      s.async = true;
      s.onload = () => resolve(Boolean(window.buildInvoiceDocument && window.buildBillTDocument));
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
    return documentsLoadPromise;
  }

  // ---------- Utility Helpers ----------

  function showToast(msg, kind = "info") {
    const region = document.getElementById("toast-region");
    const el = document.createElement("div");
    el.className = `toast ${kind === "success" ? "is-success" : kind === "error" ? "is-error" : ""}`;
    el.textContent = msg;
    region.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function formatMoney(val) {
    if (val === null || val === undefined || val === "") return "Quotation";
    const n = Number(val);
    if (Number.isNaN(n)) return "Quotation";
    return "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  function formatWeight(val) {
    const n = Number(val);
    if (!Number.isFinite(n) || n <= 0) return "0 kg";
    const clean = Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2)));
    return `${clean} kg`;
  }

  function formatTimestamp(iso) {
    if (!iso) return "";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function statusBadge(status) {
    const span = document.createElement("span");
    span.className = "status-chip status-" + String(status || "").replace(/\s+/g, "-");
    span.textContent = status;
    return span;
  }

  function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === "className") node.className = v;
      else if (k === "textContent") node.textContent = v;
      else if (k === "dataset") Object.assign(node.dataset, v);
      else if (k === "disabled" || k === "checked" || k === "hidden" || k === "selected" || k === "required" || k === "readOnly") {
        node[k] = Boolean(v);
      } else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    });
    children.forEach((c) => {
      if (typeof c === "string") node.appendChild(document.createTextNode(c));
      else if (c) node.appendChild(c);
    });
    return node;
  }

  async function apiFetch(url, opts = {}) {
    const headers = new Headers(opts.headers || {});
    const method = (opts.method || "GET").toUpperCase();
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      headers.set("X-CSRF-Token", csrfToken);
    }
    if (opts.json !== undefined) {
      headers.set("Content-Type", "application/json");
      opts.body = JSON.stringify(opts.json);
      delete opts.json;
    }
    const resp = await fetch(url, { ...opts, headers, credentials: "same-origin" });
    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json().catch(() => ({})) : {};
    if (resp.status === 401 && !url.includes("/api/auth/")) {
      state.user = null;
      renderAuthGate();
      throw new Error(data.error || "Session expired. Please sign in again.");
    }
    if (!resp.ok) {
      const err = new Error(data.error || `Request failed (${resp.status})`);
      err.fields = data.fields || {};
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function populateSelect(selectEl, items, includeAll = false, allLabel = "All") {
    selectEl.innerHTML = "";
    if (includeAll) {
      selectEl.appendChild(el("option", { value: "All", textContent: allLabel }));
    }
    items.forEach((item) => {
      selectEl.appendChild(el("option", { value: item, textContent: item }));
    });
  }

  function openDialog(id) {
    const dlg = document.getElementById(id);
    if (dlg && !dlg.open) dlg.showModal();
  }

  function closeDialog(id) {
    const dlg = document.getElementById(id);
    if (dlg && dlg.open) dlg.close();
  }

  document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => closeDialog(btn.getAttribute("data-close-dialog")));
  });

  // Fallback click-outside dismiss only for non-form info dialogs; form dialogs stay safe from accidental loss
  document.getElementById("scan-dialog").addEventListener("close", stopCamera);
  document.getElementById("addr-scan-dialog").addEventListener("close", () => {
    if (typeof stopAddrCamera === "function") stopAddrCamera();
  });

  // ---------- Auth & Navigation ----------

  const authView = document.getElementById("auth-view");
  const workspaceView = document.getElementById("workspace-view");
  const loginForm = document.getElementById("login-form");
  const authError = document.getElementById("auth-error");
  const noUsersBanner = document.getElementById("auth-no-users-banner");
  const loginPw = document.getElementById("login-password");
  const togglePwBtn = document.getElementById("login-toggle-pw");

  togglePwBtn.addEventListener("click", () => {
    const showing = loginPw.type === "text";
    loginPw.type = showing ? "password" : "text";
    togglePwBtn.setAttribute("aria-pressed", String(!showing));
    togglePwBtn.textContent = showing ? "Show" : "Hide";
  });

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.hidden = true;
    const submitBtn = document.getElementById("login-submit-btn");
    submitBtn.disabled = true;
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        json: {
          email: document.getElementById("login-email").value.trim(),
          password: loginPw.value,
        },
      });
      if (data.csrf_token) csrfToken = data.csrf_token;
      state.user = data.user;
      loginPw.value = "";
      await enterWorkspace();
    } catch (err) {
      authError.textContent = err.message;
      authError.hidden = false;
    } finally {
      submitBtn.disabled = false;
    }
  });

  document.getElementById("logout-btn").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/auth/logout", { method: "POST" });
      if (data.csrf_token) csrfToken = data.csrf_token;
    } catch (_e) {
      // ignore
    }
    state.user = null;
    renderAuthGate();
  });

  function renderAuthGate(hasUsers = true) {
    authView.hidden = false;
    authView.style.display = "";
    workspaceView.hidden = true;
    workspaceView.style.display = "none";
    noUsersBanner.hidden = hasUsers;
  }

  function isOperatorOrAdmin() {
    return state.user && ["super_admin", "admin", "staff", "operator"].includes(state.user.role);
  }

  function isAdmin() {
    return state.user && ["super_admin", "admin"].includes(state.user.role);
  }

  async function initSession() {
    initFormOptions();
    try {
      const sess = await apiFetch("/api/auth/session");
      if (sess.csrf_token) csrfToken = sess.csrf_token;
      if (sess.authenticated && sess.user) {
        state.user = sess.user;
        await enterWorkspace();
      } else {
        renderAuthGate(sess.has_users !== false);
      }
    } catch (_err) {
      renderAuthGate(true);
    }
  }

  function initFormOptions() {
    populateSelect(document.getElementById("filter-status"), options.statuses || [], true, "All statuses");
    populateSelect(document.getElementById("detail-new-status"), options.statuses || []);
    populateSelect(document.getElementById("sf-booking-type"), options.booking_types || []);
    populateSelect(document.getElementById("sf-shipment-type"), options.shipment_types || []);
    populateSelect(document.getElementById("sf-mode"), options.shipment_modes || []);
    populateSelect(document.getElementById("sf-content-type"), options.content_types || []);
    populateSelect(document.getElementById("sf-service-type"), options.service_types || []);
    populateSelect(document.getElementById("sf-vehicle-type"), options.vehicle_types || [], true, "Select vehicle type (optional)");
    populateSelect(document.getElementById("sf-status"), options.statuses || []);
    populateSelect(document.getElementById("set-default-mode"), options.shipment_modes || []);
    populateSelect(document.getElementById("set-default-service"), options.service_types || []);
    populateSelect(document.getElementById("uf-role"), options.roles || []);

    const datalist = document.getElementById("courier-datalist");
    datalist.innerHTML = "";
    (options.couriers || []).forEach((c) => datalist.appendChild(el("option", { value: c })));
  }

  async function enterWorkspace() {
    authView.hidden = true;
    authView.style.display = "none";
    workspaceView.hidden = false;
    workspaceView.style.display = "";

    document.getElementById("sidebar-user-name").textContent = state.user.name;
    document.getElementById("sidebar-user-meta").textContent = `${state.user.role} · ${state.user.branch}`;

    const canWrite = isOperatorOrAdmin();
    document.getElementById("topbar-create-btn").hidden = !canWrite;
    document.getElementById("overview-create-btn").hidden = !canWrite;
    document.getElementById("shipments-create-btn").hidden = !canWrite;
    document.getElementById("open-bulk-btn").hidden = !canWrite;
    document.getElementById("nav-users-item").hidden = !isAdmin();
    document.getElementById("nav-homepage-item").hidden = !isAdmin();

    // Support direct subpaths like /app/shipments or /app/homepage
    const path = window.location.pathname.replace(/^\/app\/?/, "");
    let initial = "overview";
    if (["overview", "shipments", "users", "settings", "homepage"].includes(path)) {
      initial = (path === "users" || path === "homepage") && !isAdmin() ? "overview" : path;
    }

    await loadSettings();
    await switchSection(initial, false);
  }

  const sidebar = document.getElementById("ops-sidebar");
  const mobileMenuBtn = document.getElementById("ops-mobile-menu-btn");
  mobileMenuBtn.addEventListener("click", () => {
    const open = sidebar.classList.toggle("is-open");
    mobileMenuBtn.setAttribute("aria-expanded", String(open));
  });

  document.querySelectorAll(".ops-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-nav");
      sidebar.classList.remove("is-open");
      mobileMenuBtn.setAttribute("aria-expanded", "false");
      switchSection(target, true);
    });
  });

  async function switchSection(section, pushHistory = true) {
    state.activeSection = section;
    const titles = {
      overview: "Overview",
      shipments: "Shipments",
      users: "Users & team",
      homepage: "Home Page Settings",
      settings: "Settings",
    };
    document.getElementById("topbar-section-title").textContent = titles[section] || "Overview";

    document.querySelectorAll(".ops-nav-btn").forEach((b) => {
      if (b.getAttribute("data-nav") === section) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });

    ["overview", "shipments", "users", "homepage", "settings"].forEach((s) => {
      document.getElementById(`view-${s}`).hidden = s !== section;
    });

    if (pushHistory) {
      const nextUrl = section === "overview" ? "/app" : `/app/${section}`;
      window.history.replaceState({}, "", nextUrl);
    }

    if (section === "overview") await loadOverview();
    else if (section === "shipments") await loadShipments();
    else if (section === "users") await loadUsers();
    else if (section === "homepage") await loadHomepageSettings();
    else if (section === "settings") await loadSettings();
  }

  document.getElementById("overview-view-all-btn").addEventListener("click", () => switchSection("shipments"));

  // ---------- Overview Dashboard ----------

  function greetingPrefix() {
    const h = new Date().getHours();
    if (h < 12) return "Good morning";
    if (h < 17) return "Good afternoon";
    return "Good evening";
  }

  function svgEl(tag, attrs = {}, children = []) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    });
    children.forEach((c) => {
      if (typeof c === "string") node.appendChild(document.createTextNode(c));
      else if (c) node.appendChild(c);
    });
    return node;
  }

  function renderSevenDayChart(data) {
    const chart = document.getElementById("seven-day-chart");
    const hoverStrip = document.getElementById("seven-day-hover-info");
    chart.innerHTML = "";

    const days = data.seven_day_activity || [];
    const total7Count = days.reduce((acc, d) => acc + d.count, 0);
    const total7Rev = days.reduce((acc, d) => acc + Number(d.revenue || 0), 0);
    document.getElementById("chart-total-label").textContent =
      `${total7Count} booked · ${formatMoney(total7Rev)} in last 7 days`;

    if (data.total_shipments === 0) {
      chart.className = "empty-state";
      chart.textContent = "No shipments recorded yet. Create or import shipments to view 7-day booking activity.";
      hoverStrip.hidden = true;
      document.getElementById("seven-day-figcaption").textContent = "No shipment activity recorded yet.";
      return;
    }

    chart.className = "svg-chart-wrap";
    hoverStrip.hidden = false;
    const isRev = state.chartMode === "revenue";
    const values = days.map((d) => (isRev ? Number(d.revenue || 0) : d.count));

    // Nice ceiling for Y-axis ticks
    const rawMax = Math.max(isRev ? 100 : 1, ...values);
    let step;
    if (isRev) {
      const rough = rawMax / 4;
      const mag = Math.pow(10, Math.floor(Math.log10(rough || 1)));
      step = Math.ceil(rough / mag) * mag;
      if (step < 100) step = 100;
    } else {
      step = Math.max(1, Math.ceil(rawMax / 4));
    }
    const yMax = step * 4;

    const W = 640;
    const H = 250;
    const padL = isRev ? 62 : 38;
    const padR = 16;
    const padT = 22;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const svg = svgEl("svg", {
      class: "svg-chart",
      viewBox: `0 0 ${W} ${H}`,
      "aria-hidden": "true",
    });

    const defs = svgEl("defs", {}, [
      svgEl("linearGradient", { id: "falconBarGrad", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, [
        svgEl("stop", { offset: "0%", "stop-color": "#FB9662" }),
        svgEl("stop", { offset: "100%", "stop-color": "#383080" }),
      ]),
      svgEl("linearGradient", { id: "falconAreaGrad", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, [
        svgEl("stop", { offset: "0%", "stop-color": "#383080", "stop-opacity": "0.18" }),
        svgEl("stop", { offset: "100%", "stop-color": "#383080", "stop-opacity": "0.01" }),
      ]),
    ]);
    svg.appendChild(defs);

    // Gridlines + Y-axis labels (0..4 steps)
    for (let i = 0; i <= 4; i++) {
      const tickVal = step * i;
      const y = padT + plotH - (i / 4) * plotH;
      svg.appendChild(
        svgEl("line", {
          x1: padL,
          y1: y,
          x2: W - padR,
          y2: y,
          stroke: i === 0 ? "#C6C1DC" : "#E6E3F1",
          "stroke-width": i === 0 ? "1.5" : "1",
          "stroke-dasharray": i === 0 ? "" : "4 4",
        })
      );
      const tickLabel = isRev
        ? tickVal >= 1000
          ? `₹${(tickVal / 1000).toFixed(tickVal % 1000 === 0 ? 0 : 1)}k`
          : `₹${tickVal}`
        : String(tickVal);
      svg.appendChild(
        svgEl(
          "text",
          {
            x: padL - 8,
            y: y + 4,
            "text-anchor": "end",
            "font-size": "11",
            "font-weight": "600",
            fill: "#686480",
          },
          [tickLabel]
        )
      );
    }

    const slotW = plotW / Math.max(1, days.length);
    const barW = Math.min(34, slotW * 0.44);

    // Trend area & line coordinates
    const points = days.map((d, idx) => {
      const v = values[idx];
      const cx = padL + slotW * idx + slotW / 2;
      const cy = padT + plotH - (v / yMax) * plotH;
      return { cx, cy, v, d };
    });

    if (points.length > 1) {
      let lineD = `M ${points[0].cx} ${points[0].cy}`;
      for (let i = 0; i < points.length - 1; i++) {
        const p0 = points[i];
        const p1 = points[i + 1];
        const mx = (p0.cx + p1.cx) / 2;
        lineD += ` C ${mx} ${p0.cy}, ${mx} ${p1.cy}, ${p1.cx} ${p1.cy}`;
      }
      const areaD = `${lineD} L ${points[points.length - 1].cx} ${padT + plotH} L ${points[0].cx} ${padT + plotH} Z`;
      svg.appendChild(svgEl("path", { d: areaD, fill: "url(#falconAreaGrad)" }));
      svg.appendChild(
        svgEl("path", {
          d: lineD,
          fill: "none",
          stroke: "#383080",
          "stroke-width": "2.25",
          "stroke-linecap": "round",
          opacity: "0.75",
        })
      );
    }

    function updateHoverInfo(d) {
      hoverStrip.innerHTML = "";
      hoverStrip.appendChild(el("span", { textContent: `${d.label} (${d.date})` }));
      hoverStrip.appendChild(
        el("span", {
          style: "color: var(--falcon-purple);",
          textContent: `${d.count} shipment${d.count === 1 ? "" : "s"} · ${formatMoney(d.revenue)}`,
        })
      );
    }

    points.forEach(({ cx, cy, v, d }) => {
      const xStart = cx - slotW / 2 + 4;
      const barH = Math.max(v > 0 ? 6 : 2, padT + plotH - cy);
      const barY = padT + plotH - barH;

      const grp = svgEl("g", {
        class: "chart-day-group",
        tabindex: "0",
        role: "button",
        "aria-label": `${d.label}: ${d.count} shipments, ${formatMoney(d.revenue)}`,
      });

      grp.appendChild(
        svgEl("rect", {
          class: "chart-day-bg",
          x: xStart,
          y: padT - 6,
          width: slotW - 8,
          height: plotH + 10,
          rx: 10,
        })
      );

      grp.appendChild(
        svgEl("rect", {
          class: "chart-bar-rect",
          x: cx - barW / 2,
          y: barY,
          width: barW,
          height: barH,
          rx: 7,
          fill: v > 0 ? "url(#falconBarGrad)" : "#E2DFEE",
          opacity: v > 0 ? "0.92" : "0.65",
        })
      );

      grp.appendChild(
        svgEl("circle", {
          cx,
          cy,
          r: v > 0 ? 4.5 : 3,
          fill: v > 0 ? "#FB9662" : "#C6C1DC",
          stroke: "#FFFFFF",
          "stroke-width": "2",
        })
      );

      const valLabel = isRev
        ? v === 0
          ? "₹0"
          : v >= 1000
          ? `₹${(v / 1000).toFixed(1)}k`
          : `₹${Math.round(v)}`
        : String(v);

      grp.appendChild(
        svgEl(
          "text",
          {
            x: cx,
            y: Math.max(12, barY - 8),
            "text-anchor": "middle",
            "font-size": "11.5",
            "font-weight": "700",
            fill: v > 0 ? "#282261" : "#686480",
          },
          [valLabel]
        )
      );

      grp.appendChild(
        svgEl(
          "text",
          {
            x: cx,
            y: H - 10,
            "text-anchor": "middle",
            "font-size": "11.5",
            "font-weight": "600",
            fill: "#4A4763",
          },
          [d.label]
        )
      );

      grp.addEventListener("mouseenter", () => updateHoverInfo(d));
      grp.addEventListener("focus", () => updateHoverInfo(d));
      svg.appendChild(grp);
    });

    chart.appendChild(svg);
    if (days.length) {
      const peak = days.reduce((best, cur) => (cur.count >= best.count ? cur : best), days[0]);
      updateHoverInfo(peak);
    }

    document.getElementById("seven-day-figcaption").textContent = days
      .map((d) => `${d.label}: ${d.count} shipments (${formatMoney(d.revenue)})`)
      .join(", ");
  }

  function renderOperationalSnapshot(data) {
    const snap = document.getElementById("snapshot-list");
    snap.innerHTML = "";

    snap.appendChild(
      el("div", { className: "snapshot-top-cards" }, [
        el("div", { className: "snapshot-mini-card" }, [
          el("span", { textContent: "Open COD to collect" }),
          el("strong", { textContent: formatMoney(data.open_cod_amount) }),
        ]),
        el("div", { className: "snapshot-mini-card" }, [
          el("span", { textContent: "Total parcel weight" }),
          el("strong", { textContent: `${Number(data.total_weight || 0).toFixed(2)} kg` }),
        ]),
      ])
    );

    const statusMeta = [
      { key: "Delivered", color: "#146A3A" },
      { key: "Out for Delivery", color: "#FB9662" },
      { key: "In Transit", color: "#D97706" },
      { key: "Picked Up", color: "#6366F1" },
      { key: "Booked", color: "#383080" },
      { key: "Exception", color: "#DC2626" },
      { key: "RTO", color: "#991B1B" },
    ];
    const counts = data.status_breakdown || {};
    const total = Object.values(counts).reduce((acc, n) => acc + Number(n || 0), 0);

    if (total === 0) {
      snap.appendChild(
        el("div", { className: "empty-state", style: "padding:1.25rem 0.5rem;", textContent: "No active shipments to chart yet." })
      );
      return;
    }

    const r = 52;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const donutSvg = svgEl("svg", {
      class: "donut-svg",
      viewBox: "0 0 140 140",
      role: "img",
      "aria-label": `Delivery status mix across ${total} total shipments`,
    });

    donutSvg.appendChild(
      svgEl("circle", {
        cx: 70,
        cy: 70,
        r,
        fill: "none",
        stroke: "#EFEFF9",
        "stroke-width": "18",
      })
    );

    statusMeta.forEach(({ key, color }) => {
      const cnt = Number(counts[key] || 0);
      if (cnt <= 0) return;
      const segLen = (cnt / total) * circ;
      donutSvg.appendChild(
        svgEl("circle", {
          cx: 70,
          cy: 70,
          r,
          fill: "none",
          stroke: color,
          "stroke-width": "18",
          "stroke-dasharray": `${segLen} ${circ - segLen}`,
          "stroke-dashoffset": `${-offset}`,
          transform: "rotate(-90 70 70)",
        })
      );
      offset += segLen;
    });

    donutSvg.appendChild(
      svgEl(
        "text",
        {
          x: 70,
          y: 67,
          "text-anchor": "middle",
          "font-size": "24",
          "font-weight": "800",
          fill: "#18162B",
        },
        [String(total)]
      )
    );
    donutSvg.appendChild(
      svgEl(
        "text",
        {
          x: 70,
          y: 85,
          "text-anchor": "middle",
          "font-size": "10.5",
          "font-weight": "700",
          fill: "#686480",
        },
        ["TOTAL"]
      )
    );

    const meters = el("div", { className: "status-meter-list" });
    statusMeta.forEach(({ key, color }) => {
      const cnt = Number(counts[key] || 0);
      const pct = Math.round((cnt / total) * 100);
      meters.appendChild(
        el("div", { className: "status-meter-row" }, [
          el("div", { className: "status-meter-head" }, [
            el("span", {}, [
              el("span", { className: "status-meter-dot", style: `background:${color};` }),
              document.createTextNode(key),
            ]),
            el("span", { style: "color:var(--ink-secondary);", textContent: `${cnt} (${pct}%)` }),
          ]),
          el("div", { className: "status-meter-track" }, [
            el("div", {
              className: "status-meter-fill",
              style: `width:${pct}%;background:${color};`,
            }),
          ]),
        ])
      );
    });

    snap.appendChild(el("div", { className: "snapshot-donut-layout" }, [donutSvg, meters]));
  }

  document.getElementById("chart-mode-count").addEventListener("click", () => {
    state.chartMode = "count";
    document.getElementById("chart-mode-count").classList.add("is-active");
    document.getElementById("chart-mode-count").setAttribute("aria-pressed", "true");
    document.getElementById("chart-mode-revenue").classList.remove("is-active");
    document.getElementById("chart-mode-revenue").setAttribute("aria-pressed", "false");
    if (state.dashboardData) renderSevenDayChart(state.dashboardData);
  });

  document.getElementById("chart-mode-revenue").addEventListener("click", () => {
    state.chartMode = "revenue";
    document.getElementById("chart-mode-revenue").classList.add("is-active");
    document.getElementById("chart-mode-revenue").setAttribute("aria-pressed", "true");
    document.getElementById("chart-mode-count").classList.remove("is-active");
    document.getElementById("chart-mode-count").setAttribute("aria-pressed", "false");
    if (state.dashboardData) renderSevenDayChart(state.dashboardData);
  });

  async function loadOverview() {
    const branchSel = document.getElementById("overview-branch-filter");
    const branch = branchSel.value || "All";
    const firstName = (state.user?.name || "Team").split(" ")[0];
    document.getElementById("overview-greeting").textContent = `${greetingPrefix()}, ${firstName}`;
    document.getElementById("overview-date").textContent = new Date().toLocaleDateString(undefined, {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
    });

    const recentTbody = document.getElementById("recent-shipments-body");
    renderTableSkeleton(recentTbody, 7, 4);

    try {
      const data = await apiFetch(`/api/dashboard?branch=${encodeURIComponent(branch)}`);
      state.dashboardData = data;

      // Update branch options while preserving current selection
      const prev = branchSel.value;
      branchSel.innerHTML = "";
      branchSel.appendChild(el("option", { value: "All", textContent: "All branches" }));
      (data.branches || []).forEach((b) => branchSel.appendChild(el("option", { value: b, textContent: b })));
      if ([...branchSel.options].some((o) => o.value === prev)) branchSel.value = prev;

      document.getElementById("kpi-total").textContent = String(data.total_shipments);
      document.getElementById("kpi-in-motion").textContent = String(data.in_motion_shipments);
      document.getElementById("kpi-delivered").textContent = String(data.delivered_shipments);
      document.getElementById("kpi-revenue").textContent = formatMoney(data.current_month_revenue);

      renderSevenDayChart(data);
      renderOperationalSnapshot(data);

      // Recent table
      const tbody = document.getElementById("recent-shipments-body");
      clearTableBusy(tbody);
      tbody.replaceChildren();
      const recent = data.recent_shipments || [];
      if (!recent.length) {
        const tr = el("tr", {}, [
          el("td", { colSpan: 7, className: "empty-state", textContent: "No shipments yet. Use Create shipment or Bulk Excel upload to begin." }),
        ]);
        tbody.appendChild(tr);
      } else {
        recent.forEach((r) => {
          const menuBtn = createRowMenuTrigger(r);
          tbody.appendChild(
            el("tr", {}, [
              el("th", { scope: "row", className: "awb-mono", textContent: r.awb }),
              el("td", { dataset: { label: "Recipient" }, textContent: r.receiver_name }),
              el("td", { dataset: { label: "Route" }, textContent: r.route }),
              el("td", { dataset: { label: "Courier" }, textContent: r.courier_company }),
              el("td", { dataset: { label: "Booking Date" }, textContent: r.booking_date }),
              el("td", { dataset: { label: "Status" } }, [statusBadge(r.status)]),
              el("td", { dataset: { label: "Action" }, className: "action-col-cell" }, [menuBtn]),
            ])
          );
        });
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("overview-branch-filter").addEventListener("change", loadOverview);

  // ---------- Shipments List & Export ----------

  function shipmentQueryParams() {
    const params = new URLSearchParams();
    const q = document.getElementById("filter-q").value.trim();
    const status = document.getElementById("filter-status").value;
    const courier = document.getElementById("filter-courier").value;
    const dateFrom = document.getElementById("filter-date-from").value;
    const dateTo = document.getElementById("filter-date-to").value;
    const archived = document.getElementById("filter-archived").value;
    if (q) params.set("q", q);
    if (status && status !== "All") params.set("status", status);
    if (courier && courier !== "All") params.set("courier", courier);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    params.set("archived", archived || "0");
    params.set("limit", String(state.shipmentsLimit));
    params.set("page", String(state.shipmentsPage));
    return params;
  }

  async function loadShipments() {
    const params = shipmentQueryParams();
    const tbody = document.getElementById("shipments-table-body");
    const pagBar = document.getElementById("shipments-pagination");
    renderTableSkeleton(tbody, 8, 5);
    try {
      const data = await apiFetch(`/api/shipments?${params.toString()}`);
      state.shipments = data.shipments || [];

      const courierSel = document.getElementById("filter-courier");
      const prevCourier = courierSel.value;
      populateSelect(courierSel, data.couriers || [], true, "All couriers");
      if ([...courierSel.options].some((o) => o.value === prevCourier)) courierSel.value = prevCourier;

      document.getElementById("shipments-count-summary").textContent =
        `${data.total} shipment${data.total === 1 ? "" : "s"} matching current filters`;

      if (pagBar) {
        const totalPages = Math.max(1, Number(data.total_pages || 1));
        const curPage = Math.max(1, Number(data.page || state.shipmentsPage || 1));
        state.shipmentsPage = curPage;
        pagBar.hidden = data.total <= state.shipmentsLimit && curPage === 1;
        document.getElementById("shipments-page-info").textContent = `Page ${curPage} of ${totalPages} (${data.total} total)`;
        document.getElementById("shipments-prev-btn").disabled = !data.has_prev;
        document.getElementById("shipments-next-btn").disabled = !data.has_next;
      }

      clearTableBusy(tbody);
      tbody.replaceChildren();
      if (!state.shipments.length) {
        tbody.appendChild(
          el("tr", {}, [
            el("td", { colSpan: 8, className: "empty-state", textContent: "No shipments match these filters." }),
          ])
        );
        return;
      }

      state.shipments.forEach((s) => {
        const awbCell = el("th", { scope: "row", className: "awb-mono" }, [
          document.createTextNode(s.awb + " "),
        ]);
        if (s.is_sample) {
          awbCell.appendChild(el("span", { style: "font-size:0.72rem;color:var(--ink-muted);font-family:var(--font-sans);", textContent: "(Sample)" }));
        }

        const menuBtn = createRowMenuTrigger(s);

        tbody.appendChild(
          el("tr", {}, [
            awbCell,
            el("td", { dataset: { label: "Recipient" }, textContent: s.receiver_name }),
            el("td", { dataset: { label: "Route" }, textContent: `${s.consignor_city || s.consignor_pincode} → ${s.receiver_city || s.receiver_pincode}` }),
            el("td", { dataset: { label: "Courier" }, textContent: s.courier_company }),
            el("td", { dataset: { label: "Booking Date" }, textContent: s.booking_date }),
            el("td", { dataset: { label: "Status" } }, [statusBadge(s.status)]),
            el("td", { dataset: { label: "Charge" }, textContent: formatMoney(s.rate) }),
            el("td", { dataset: { label: "Action" }, className: "action-col-cell" }, [menuBtn]),
          ])
        );
      });
    } catch (err) {
      clearTableBusy(tbody);
      showToast(err.message, "error");
    }
  }

  document.getElementById("shipments-prev-btn")?.addEventListener("click", () => {
    if (state.shipmentsPage > 1) {
      state.shipmentsPage -= 1;
      loadShipments();
    }
  });

  document.getElementById("shipments-next-btn")?.addEventListener("click", () => {
    state.shipmentsPage += 1;
    loadShipments();
  });

  document.getElementById("shipments-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    state.shipmentsPage = 1;
    loadShipments();
  });

  document.getElementById("filter-archived").addEventListener("change", () => {
    state.shipmentsPage = 1;
    loadShipments();
  });

  document.getElementById("filter-reset-btn").addEventListener("click", () => {
    document.getElementById("filter-q").value = "";
    document.getElementById("filter-status").value = "All";
    document.getElementById("filter-courier").value = "All";
    document.getElementById("filter-date-from").value = "";
    document.getElementById("filter-date-to").value = "";
    document.getElementById("filter-archived").value = "0";
    state.shipmentsPage = 1;
    loadShipments();
  });

  document.getElementById("export-csv-btn").addEventListener("click", () => {
    const params = shipmentQueryParams();
    window.location.href = `/api/shipments/export?${params.toString()}`;
  });

  // ---------- Scan AWB Dialog (Keyboard-Wedge + Manual + Opt-in Camera) ----------

  // ---------- Scan AWB & Rider Quick Status Update ----------

  const scanDialog = document.getElementById("scan-dialog");
  const scanInput = document.getElementById("scan-awb-input");
  const scanFeedback = document.getElementById("scan-feedback");
  const scanCreateOffer = document.getElementById("scan-create-offer");
  const scanCreateBtn = document.getElementById("scan-create-btn");
  const scanCameraWrap = document.getElementById("scan-camera-wrap");
  const scanVideo = document.getElementById("scan-video");
  const scanCameraStatus = document.getElementById("scan-camera-status");
  const scanTorchBtn = document.getElementById("scan-torch-btn");
  const scanResultCard = document.getElementById("scan-result-card");
  const scanPhotoInput = document.getElementById("scan-photo-input");

  let zxingReaderCache = null;
  let zxingLoadPromise = null;
  let scanCanvas = null;
  let scanTorchOn = false;

  function ensureZxingLoaded() {
    if (window.ZXing && window.ZXing.MultiFormatReader) {
      return Promise.resolve(true);
    }
    if (zxingLoadPromise) return zxingLoadPromise;
    zxingLoadPromise = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = "/static/js/vendor/zxing.min.js?v=16";
      s.async = true;
      s.onload = () => resolve(Boolean(window.ZXing && window.ZXing.MultiFormatReader));
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
    return zxingLoadPromise;
  }

  function getZxingReader() {
    if (zxingReaderCache) return zxingReaderCache;
    if (!window.ZXing || !window.ZXing.MultiFormatReader) return null;
    try {
      const hints = new Map();
      hints.set(window.ZXing.DecodeHintType.TRY_HARDER, true);
      if (window.ZXing.BarcodeFormat) {
        hints.set(window.ZXing.DecodeHintType.POSSIBLE_FORMATS, [
          window.ZXing.BarcodeFormat.CODE_128,
          window.ZXing.BarcodeFormat.CODE_39,
          window.ZXing.BarcodeFormat.CODE_93,
          window.ZXing.BarcodeFormat.ITF,
          window.ZXing.BarcodeFormat.EAN_13,
          window.ZXing.BarcodeFormat.EAN_8,
          window.ZXing.BarcodeFormat.UPC_A,
          window.ZXing.BarcodeFormat.UPC_E,
          window.ZXing.BarcodeFormat.CODABAR,
          window.ZXing.BarcodeFormat.QR_CODE,
          window.ZXing.BarcodeFormat.DATA_MATRIX,
          window.ZXing.BarcodeFormat.PDF_417,
        ]);
      }
      const reader = new window.ZXing.MultiFormatReader();
      reader.setHints(hints);
      zxingReaderCache = reader;
      return reader;
    } catch (_e) {
      return null;
    }
  }

  function decodeCanvasWithZxing(canvas) {
    const reader = getZxingReader();
    if (!reader || !window.ZXing.HTMLCanvasElementLuminanceSource) return null;
    const src = new window.ZXing.HTMLCanvasElementLuminanceSource(canvas, false);
    const sources = [src];
    if (typeof src.invert === "function") sources.push(src.invert());
    const useGlobal = typeof window.ZXing.GlobalHistogramBinarizer === "function";
    for (const candidate of sources) {
      const binarizers = [new window.ZXing.HybridBinarizer(candidate)];
      if (useGlobal) binarizers.push(new window.ZXing.GlobalHistogramBinarizer(candidate));
      for (const bin of binarizers) {
        try {
          const bitmap = new window.ZXing.BinaryBitmap(bin);
          const res = reader.decodeWithState ? reader.decodeWithState(bitmap) : reader.decode(bitmap);
          if (res && typeof res.getText === "function") return res.getText();
          if (res && res.text) return res.text;
        } catch (_err) {
          // NotFoundException on frame is expected until barcode is aligned
        } finally {
          if (typeof reader.reset === "function") reader.reset();
        }
      }
    }
    return null;
  }

  function extractScannedCode(rawVal) {
    let text = String(rawVal || "").replace(/[\u0000-\u001f\u007f]/g, "").trim();
    if (!text) return "";
    if (/^https?:\/\//i.test(text) || text.includes("awb=")) {
      try {
        const parsed = new URL(text.startsWith("http") ? text : `https://falconlogistic.in/${text.replace(/^\/+/, "")}`);
        const awbParam = parsed.searchParams.get("awb");
        if (awbParam && awbParam.trim()) {
          text = awbParam.trim();
        } else {
          const seg = parsed.pathname.split("/").filter(Boolean).pop();
          if (seg && seg.toLowerCase() !== "track") text = seg;
        }
      } catch (_e) {
        // leave cleaned text as-is
      }
    }
    return text.trim().toUpperCase();
  }

  async function buildNativeDetector() {
    if (!("BarcodeDetector" in window)) return null;
    try {
      const preferred = ["code_128", "code_39", "code_93", "itf", "ean_13", "ean_8", "upc_a", "codabar", "qr_code", "data_matrix"];
      if (typeof window.BarcodeDetector.getSupportedFormats === "function") {
        const supported = await window.BarcodeDetector.getSupportedFormats();
        const usable = preferred.filter((f) => supported.includes(f));
        if (!usable.length) return null;
        return new window.BarcodeDetector({ formats: usable });
      }
      return new window.BarcodeDetector({ formats: ["code_128", "code_39", "ean_13", "qr_code", "codabar"] });
    } catch (_err) {
      return null;
    }
  }

  function playScanBeep() {
    try {
      if (navigator.vibrate) navigator.vibrate(45);
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 1180;
      gain.gain.value = 0.08;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      setTimeout(() => {
        osc.stop();
        ctx.close().catch(() => {});
      }, 95);
    } catch (_e) {
      // optional audio cue ignored
    }
  }

  document.getElementById("open-scan-btn").addEventListener("click", () => {
    scanInput.value = "";
    scanFeedback.hidden = true;
    scanCreateOffer.hidden = true;
    scanResultCard.hidden = true;
    scanResultCard.innerHTML = "";
    openDialog("scan-dialog");
    scanInput.focus();
  });

  function renderScanQuickResult(s) {
    scanResultCard.innerHTML = "";
    scanResultCard.hidden = false;

    const head = el("div", { className: "scan-result-head" }, [
      el("div", {}, [
        el("div", { className: "awb-mono", style: "font-size:1.15rem;font-weight:800;color:var(--falcon-purple);", textContent: s.awb }),
        el("div", {
          style: "font-size:0.84rem;color:var(--ink-muted);margin-top:0.15rem;",
          textContent: `${s.courier_company} · ${s.shipment_mode} · ${s.pieces} pc (${formatWeight(s.actual_weight)})`,
        }),
      ]),
      statusBadge(s.status),
    ]);
    scanResultCard.appendChild(head);

    const recipientBox = el("div", { className: "scan-recipient-box" }, [
      el("div", { style: "font-weight:700;color:var(--ink-primary);", textContent: s.receiver_name || "Recipient" }),
      el("div", {
        style: "font-size:0.88rem;color:var(--ink-secondary);margin-top:0.2rem;",
        textContent: [s.receiver_address, s.receiver_city, s.receiver_pincode].filter(Boolean).join(", ") || "Destination not set",
      }),
    ]);

    const metaRow = el("div", { style: "display:flex;gap:0.6rem;flex-wrap:wrap;margin-top:0.55rem;align-items:center;" });
    if (s.receiver_phone) {
      metaRow.appendChild(
        el("a", {
          href: `tel:${s.receiver_phone}`,
          className: "btn btn-secondary btn-sm",
          textContent: `Call ${s.receiver_phone}`,
        })
      );
    }
    if (s.is_cod) {
      metaRow.appendChild(
        el("span", {
          className: "status-chip status-OutforDelivery",
          textContent: `COD Collect: ${formatMoney(s.cod_amount)}`,
        })
      );
    } else {
      metaRow.appendChild(el("span", { className: "status-chip status-Delivered", textContent: "Prepaid" }));
    }
    recipientBox.appendChild(metaRow);
    scanResultCard.appendChild(recipientBox);

    if (isOperatorOrAdmin()) {
      const locInput = el("input", {
        type: "text",
        id: "scan-quick-location",
        value: s.branch || (state.user && state.user.branch) || "",
        placeholder: "Current hub / delivery area",
      });
      const noteInput = el("input", {
        type: "text",
        id: "scan-quick-note",
        placeholder: "Optional note (e.g. Left with security / Collected COD)",
      });

      const quickFields = el("div", { className: "form-grid-2", style: "margin-top:0.85rem;" }, [
        el("div", { className: "field", style: "margin-bottom:0;" }, [
          el("label", { for: "scan-quick-location", textContent: "Location / hub" }),
          locInput,
        ]),
        el("div", { className: "field", style: "margin-bottom:0;" }, [
          el("label", { for: "scan-quick-note", textContent: "Delivery note" }),
          noteInput,
        ]),
      ]);
      scanResultCard.appendChild(quickFields);

      scanResultCard.appendChild(
        el("div", {
          style: "margin-top:0.85rem;font-size:0.8rem;font-weight:700;text-transform:uppercase;letter-spacing:0.04em;color:var(--ink-muted);",
          textContent: "Tap to update status immediately",
        })
      );

      const quickStatuses = (options.statuses || ["Picked Up", "In Transit", "Out for Delivery", "Delivered", "Exception", "RTO"]).filter(
        (st) => st !== "Booked"
      );
      const actionsGrid = el("div", { className: "scan-quick-actions" });

      quickStatuses.forEach((st) => {
        const isCurrent = s.status === st;
        const btnClass =
          st === "Delivered"
            ? "btn btn-sm scan-status-btn is-delivered"
            : isCurrent
            ? "btn btn-primary btn-sm scan-status-btn"
            : "btn btn-secondary btn-sm scan-status-btn";
        const btn = el("button", {
          type: "button",
          className: btnClass,
          textContent: isCurrent ? `${st} (Current)` : st,
        });
        btn.addEventListener("click", async () => {
          const previousSnapshot = { ...s, events: [...(s.events || [])] };
          const optimisticLoc = locInput.value.trim() || s.branch || "";
          const optimisticNote = noteInput.value.trim() || `Status updated to ${st}`;
          renderScanQuickResult({
            ...s,
            status: st,
            events: [
              ...(s.events || []),
              { id: -1, status: st, location: optimisticLoc, note: optimisticNote, event_at: new Date().toISOString() },
            ],
          });
          scanFeedback.className = "alert alert-info";
          scanFeedback.textContent = `Saving ${s.awb} as "${st}"...`;
          scanFeedback.hidden = false;
          try {
            const updated = await apiFetch(`/api/shipments/${s.id}/status`, {
              method: "POST",
              json: {
                status: st,
                location: locInput.value.trim(),
                note: noteInput.value.trim(),
              },
            });
            scanFeedback.className = "alert alert-success";
            scanFeedback.textContent = `${updated.awb} updated to "${updated.status}".`;
            scanFeedback.hidden = false;
            renderScanQuickResult(updated);
            showToast(`${updated.awb} marked ${updated.status}.`, "success");
            refreshActiveViews();
          } catch (err) {
            renderScanQuickResult(previousSnapshot);
            scanFeedback.className = "alert alert-error";
            scanFeedback.textContent = err.message;
            scanFeedback.hidden = false;
          }
        });
        actionsGrid.appendChild(btn);
      });
      scanResultCard.appendChild(actionsGrid);
    }

    const footerRow = el("div", { className: "scan-result-footer" });
    const nextScanBtn = el("button", {
      type: "button",
      className: "btn btn-coral btn-sm",
      textContent: "Scan next parcel",
    });
    nextScanBtn.addEventListener("click", () => {
      scanInput.value = "";
      scanFeedback.hidden = true;
      scanResultCard.hidden = true;
      scanResultCard.innerHTML = "";
      document.getElementById("scan-camera-btn").click();
    });

    const detailsBtn = el("button", {
      type: "button",
      className: "btn btn-ghost btn-sm",
      textContent: "Full details & POD receipt",
    });
    detailsBtn.addEventListener("click", () => {
      stopCamera();
      closeDialog("scan-dialog");
      renderDetailDialog(s);
      openDialog("detail-dialog");
    });

    footerRow.append(nextScanBtn, detailsBtn);
    scanResultCard.appendChild(footerRow);
  }

  async function lookupScannedAwb(rawVal) {
    const awb = extractScannedCode(rawVal);
    scanFeedback.hidden = true;
    scanCreateOffer.hidden = true;
    scanResultCard.hidden = true;
    if (!awb) {
      scanFeedback.className = "alert alert-error";
      scanFeedback.textContent = "Scan or enter an AWB number.";
      scanFeedback.hidden = false;
      scanInput.focus();
      return;
    }

    try {
      const shipment = await apiFetch(`/api/shipments/by-awb/${encodeURIComponent(awb)}`);
      stopCamera();
      renderScanQuickResult(shipment);
    } catch (err) {
      scanFeedback.className = "alert alert-warning";
      scanFeedback.textContent = err.message;
      scanFeedback.hidden = false;
      if (err.status === 404 && isOperatorOrAdmin()) {
        scanCreateBtn.textContent = `Create new shipment for ${awb}`;
        scanCreateBtn.onclick = () => {
          closeDialog("scan-dialog");
          openShipmentForm(null, awb);
        };
        scanCreateOffer.hidden = false;
      }
      scanInput.select();
    }
  }

  document.getElementById("scan-form").addEventListener("submit", (e) => {
    e.preventDefault();
    lookupScannedAwb(scanInput.value);
  });

  function stopCamera() {
    if (state.cameraTimer) {
      clearInterval(state.cameraTimer);
      state.cameraTimer = null;
    }
    if (state.cameraStream) {
      state.cameraStream.getTracks().forEach((t) => t.stop());
      state.cameraStream = null;
    }
    scanTorchOn = false;
    if (scanTorchBtn) {
      scanTorchBtn.hidden = true;
      scanTorchBtn.textContent = "Flashlight";
    }
    scanVideo.srcObject = null;
    scanCameraWrap.hidden = true;
  }

  document.getElementById("scan-stop-camera-btn").addEventListener("click", stopCamera);

  if (scanTorchBtn) {
    scanTorchBtn.addEventListener("click", async () => {
      if (!state.cameraStream) return;
      const track = state.cameraStream.getVideoTracks()[0];
      if (!track || typeof track.applyConstraints !== "function") return;
      try {
        scanTorchOn = !scanTorchOn;
        await track.applyConstraints({ advanced: [{ torch: scanTorchOn }] });
        scanTorchBtn.textContent = scanTorchOn ? "Flashlight On" : "Flashlight";
      } catch (_e) {
        scanTorchOn = false;
      }
    });
  }

  document.getElementById("scan-photo-btn").addEventListener("click", () => {
    scanPhotoInput.value = "";
    scanPhotoInput.click();
  });

  scanPhotoInput.addEventListener("change", () => {
    const file = scanPhotoInput.files && scanPhotoInput.files[0];
    if (!file) return;
    scanFeedback.hidden = true;
    const reader = new FileReader();
    reader.onload = async () => {
      const img = new Image();
      img.onload = async () => {
        if (!scanCanvas) scanCanvas = document.createElement("canvas");
        const maxSide = 1280;
        const scale = Math.min(1, maxSide / Math.max(img.width || 1, img.height || 1));
        scanCanvas.width = Math.max(1, Math.round(img.width * scale));
        scanCanvas.height = Math.max(1, Math.round(img.height * scale));
        const ctx = scanCanvas.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(img, 0, 0, scanCanvas.width, scanCanvas.height);

        let decoded = null;
        const nativeDet = await buildNativeDetector();
        if (nativeDet) {
          try {
            const res = await nativeDet.detect(scanCanvas);
            if (res && res[0] && res[0].rawValue) decoded = res[0].rawValue;
          } catch (_e) {
            // fallback to ZXing
          }
        }
        if (!decoded) {
          await ensureZxingLoaded();
          decoded = decodeCanvasWithZxing(scanCanvas);
        }
        // Retry 90deg rotated if vertical barcode photo
        if (!decoded && scanCanvas.width !== scanCanvas.height) {
          const rotCanvas = document.createElement("canvas");
          rotCanvas.width = scanCanvas.height;
          rotCanvas.height = scanCanvas.width;
          const rctx = rotCanvas.getContext("2d", { willReadFrequently: true });
          rctx.translate(rotCanvas.width / 2, rotCanvas.height / 2);
          rctx.rotate(Math.PI / 2);
          rctx.drawImage(scanCanvas, -scanCanvas.width / 2, -scanCanvas.height / 2);
          decoded = decodeCanvasWithZxing(rotCanvas);
        }

        if (decoded) {
          const val = extractScannedCode(decoded);
          playScanBeep();
          scanInput.value = val;
          lookupScannedAwb(val);
        } else {
          scanFeedback.className = "alert alert-warning";
          scanFeedback.textContent = "Could not detect an AWB barcode in that photo. Try a closer, well-lit angle or enter AWB manually.";
          scanFeedback.hidden = false;
        }
      };
      img.src = String(reader.result || "");
    };
    reader.readAsDataURL(file);
  });

  document.getElementById("scan-camera-btn").addEventListener("click", async () => {
    scanFeedback.hidden = true;
    scanCreateOffer.hidden = true;
    stopCamera();

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      scanFeedback.className = "alert alert-warning";
      scanFeedback.textContent = window.isSecureContext === false
        ? "Live video camera requires HTTPS on mobile browsers. Tap 'Snap barcode photo' above or enter AWB manually."
        : "Live video camera is unavailable here. Tap 'Snap barcode photo', use a USB scanner, or type the AWB.";
      scanFeedback.hidden = false;
      return;
    }

    const nativeDetector = await buildNativeDetector();
    if (!nativeDetector) {
      await ensureZxingLoaded();
    }
    const hasZxing = Boolean(getZxingReader());
    if (!nativeDetector && !hasZxing) {
      scanFeedback.className = "alert alert-warning";
      scanFeedback.textContent = "Barcode decoder library could not initialize. Use 'Snap barcode photo' or enter the AWB manually.";
      scanFeedback.hidden = false;
      return;
    }

    try {
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
      } catch (_constraintErr) {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }

      state.cameraStream = stream;
      scanVideo.srcObject = stream;
      await scanVideo.play();
      scanCameraWrap.hidden = false;
      scanCameraStatus.textContent = "Camera active — align AWB barcode inside frame";

      const track = stream.getVideoTracks()[0];
      if (track && typeof track.getCapabilities === "function") {
        const caps = track.getCapabilities();
        if (caps && caps.torch) scanTorchBtn.hidden = false;
      }

      if (!scanCanvas) scanCanvas = document.createElement("canvas");
      let scanningFrame = false;

      state.cameraTimer = setInterval(async () => {
        if (scanningFrame || !state.cameraStream || scanVideo.readyState < 2 || !scanVideo.videoWidth) return;
        scanningFrame = true;
        try {
          let detectedText = null;
          if (nativeDetector) {
            try {
              const codes = await nativeDetector.detect(scanVideo);
              if (codes && codes.length > 0 && codes[0].rawValue) {
                detectedText = codes[0].rawValue;
              }
            } catch (_e) {
              // fallback to ZXing on this frame
            }
          }
          if (!detectedText && hasZxing) {
            const targetW = Math.min(960, scanVideo.videoWidth);
            const targetH = Math.round((scanVideo.videoHeight / scanVideo.videoWidth) * targetW);
            scanCanvas.width = targetW;
            scanCanvas.height = targetH;
            const ctx = scanCanvas.getContext("2d", { willReadFrequently: true });
            ctx.drawImage(scanVideo, 0, 0, targetW, targetH);
            detectedText = decodeCanvasWithZxing(scanCanvas);
          }
          if (detectedText) {
            const val = extractScannedCode(detectedText);
            playScanBeep();
            scanInput.value = val;
            stopCamera();
            lookupScannedAwb(val);
          }
        } finally {
          scanningFrame = false;
        }
      }, 220);
    } catch (_err) {
      stopCamera();
      scanFeedback.className = "alert alert-warning";
      scanFeedback.textContent = "Camera permission was denied or no camera was detected. Tap 'Snap barcode photo' or type the AWB manually.";
      scanFeedback.hidden = false;
    }
  });

  // ---------- Shipment Detail Dialog & Receipt / Status ----------

  async function openDetailDialog(shipmentId) {
    try {
      const s = await apiFetch(`/api/shipments/${shipmentId}`);
      renderDetailDialog(s);
      openDialog("detail-dialog");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function renderDetailDialog(s) {
    state.activeDetailShipment = s;
    document.getElementById("detail-dialog-title").textContent = s.awb;
    document.getElementById("detail-subtitle").textContent =
      `${s.courier_company} · ${s.shipment_mode} · ${s.service_type} · Booked ${s.booking_date}`;

    const summary = document.getElementById("detail-summary");
    summary.innerHTML = "";

    const headerRow = el("div", { style: "display:flex;gap:0.75rem;flex-wrap:wrap;align-items:center;" }, [
      statusBadge(s.status),
      el("span", { className: "field-hint", textContent: `Branch: ${s.branch} · Type: ${s.booking_type} (${s.shipment_type})` }),
    ]);
    if (s.archived_at) {
      headerRow.appendChild(el("span", { className: "status-chip status-RTO", textContent: "Archived" }));
    }
    summary.appendChild(headerRow);

    const grid = el("div", { className: "form-grid-2" }, [
      el("div", { className: "panel", style: "background:var(--bg-surface);" }, [
        el("strong", { textContent: "Sender (Consignor)" }),
        el("p", { style: "margin:0.35rem 0 0;font-size:0.92rem;", textContent: s.consignor_name }),
        el("p", {
          style: "margin:0.2rem 0 0;font-size:0.86rem;color:var(--ink-secondary);",
          textContent: [s.consignor_address, s.consignor_city, s.consignor_state, s.consignor_pincode, s.consignor_country]
            .filter(Boolean)
            .join(", "),
        }),
        el("p", {
          style: "margin:0.25rem 0 0;font-size:0.85rem;color:var(--ink-muted);",
          textContent: [s.consignor_phone, s.consignor_email].filter(Boolean).join(" · ") || "No contact details",
        }),
      ]),
      el("div", { className: "panel", style: "background:var(--bg-surface);" }, [
        el("strong", { textContent: "Recipient (Consignee)" }),
        el("p", { style: "margin:0.35rem 0 0;font-size:0.92rem;", textContent: s.receiver_name }),
        el("p", {
          style: "margin:0.2rem 0 0;font-size:0.86rem;color:var(--ink-secondary);",
          textContent: [s.receiver_address, s.receiver_city, s.receiver_state, s.receiver_pincode, s.receiver_country]
            .filter(Boolean)
            .join(", "),
        }),
        el("p", {
          style: "margin:0.25rem 0 0;font-size:0.85rem;color:var(--ink-muted);",
          textContent: [s.receiver_phone, s.receiver_email].filter(Boolean).join(" · ") || "No contact details",
        }),
      ]),
    ]);
    summary.appendChild(grid);

    summary.appendChild(
      el("div", { className: "track-meta-grid" }, [
        el("div", {}, [el("span", { className: "meta-label", textContent: "LR / AWB & Tracking" }), el("span", { className: "meta-value awb-mono", textContent: s.tracking_number && s.tracking_number !== s.awb ? `${s.awb} · Track: ${s.tracking_number}` : s.awb })]),
        el("div", {}, [el("span", { className: "meta-label", textContent: "Pieces & Weight" }), el("span", { className: "meta-value", textContent: `${s.pieces} pc(s) · ${s.actual_weight} kg` })]),
        el("div", {}, [el("span", { className: "meta-label", textContent: "Charge" }), el("span", { className: "meta-value", textContent: formatMoney(s.rate) })]),
        el("div", {}, [el("span", { className: "meta-label", textContent: "COD" }), el("span", { className: "meta-value", textContent: s.is_cod ? formatMoney(s.cod_amount) : "No" })]),
        el("div", {}, [el("span", { className: "meta-label", textContent: "Delivery Date" }), el("span", { className: "meta-value", textContent: s.delivery_date || "Pending" })]),
        el("div", {}, [
          el("span", { className: "meta-label", textContent: "Vehicle / Truck" }),
          el("span", {
            className: "meta-value",
            textContent:
              s.vehicle_number || s.vehicle_type
                ? [s.vehicle_number, s.vehicle_type ? `(${s.vehicle_type})` : ""].filter(Boolean).join(" ")
                : "Not assigned",
          }),
        ]),
      ])
    );

    const parcelList = Array.isArray(s.parcels) && s.parcels.length
      ? s.parcels
      : Array.isArray(s.box_dimensions) && s.box_dimensions.length
      ? s.box_dimensions.map((b, i) => ({
          position: i + 1,
          length: b.length,
          width: b.width,
          height: b.height,
          weight_per_box: b.weight_per_box ?? null,
          box_count: b.box_count ?? 1,
          total_weight: b.weight_per_box && b.box_count ? Number(b.weight_per_box) * Number(b.box_count) : null,
        }))
      : s.length || s.width || s.height
      ? [{ position: 1, length: s.length, width: s.width, height: s.height, box_count: s.pieces || 1, total_weight: s.actual_weight }]
      : [];
    if (parcelList.length) {
      summary.appendChild(
        el("div", { className: "panel", style: "background:var(--bg-surface);padding:0.75rem 0.95rem;margin-top:0.5rem;" }, [
          el("strong", {
            style: "font-size:0.86rem;color:var(--falcon-purple);",
            textContent: `Parcel Dimensions (${s.total_boxes ?? s.pieces} Boxes · ${s.total_weight ?? s.actual_weight} kg total)`,
          }),
          el(
            "div",
            { style: "display:grid;gap:0.3rem;margin-top:0.35rem;font-size:0.85rem;color:var(--ink-secondary);" },
            parcelList.map((p, i) =>
              el("div", {
                textContent:
                  p.weight_per_box !== null && p.weight_per_box !== undefined
                    ? `Parcel #${i + 1}: ${p.length ?? "—"} × ${p.width ?? "—"} × ${p.height ?? "—"} cm · ${p.weight_per_box} kg/box × ${p.box_count || 1} boxes = ${p.total_weight ?? "—"} kg`
                    : `Box ${i + 1}: ${p.length ?? "—"} × ${p.width ?? "—"} × ${p.height ?? "—"} cm`,
              })
            )
          ),
        ])
      );
    }

    if (s.customer_reference) {
      summary.appendChild(
        el("div", { className: "field-hint", textContent: `Customer reference: ${s.customer_reference}` })
      );
    }

    if (s.internal_note) {
      summary.appendChild(el("div", { className: "alert alert-info", textContent: `Internal note: ${s.internal_note}` }));
    }

    renderDetailInvoicesArea(s);

    // Status update controls
    const canWrite = isOperatorOrAdmin();
    document.getElementById("status-update-form").hidden = !canWrite;
    document.getElementById("detail-new-status").value = s.status;
    document.getElementById("detail-status-location").value = s.branch || "";
    document.getElementById("detail-status-note").value = "";

    // Timeline
    const tl = document.getElementById("detail-timeline");
    tl.innerHTML = "";
    const events = s.events || [];
    if (window.renderFalconJourney) {
      window.renderFalconJourney(document.getElementById("detail-journey"), s.status, events);
    }
    events.forEach((ev, idx) => {
      const li = el("li", { className: "timeline-item" + (idx === events.length - 1 ? " is-latest" : "") }, [
        el("span", { className: "timeline-dot", "aria-hidden": "true" }),
        el("div", { className: "timeline-head" }, [
          el("span", { className: "timeline-status", textContent: ev.status }),
          el("span", { className: "timeline-time", textContent: formatTimestamp(ev.event_at) }),
        ]),
        el("p", {
          className: "timeline-detail",
          textContent: [ev.location, ev.note].filter(Boolean).join(" — "),
        }),
      ]);
      tl.appendChild(li);
    });

    // Receipt area
    renderDetailReceiptArea(s, canWrite);

    // Footer buttons
    document.getElementById("detail-public-link").href = `/track?awb=${encodeURIComponent(s.awb)}`;
    document.getElementById("detail-invoice-btn").onclick = () => openDocumentPreview(s, "invoice");
    document.getElementById("detail-billt-btn").onclick = () => openDocumentPreview(s, "billt");
    const editBtn = document.getElementById("detail-edit-btn");
    const archBtn = document.getElementById("detail-archive-btn");
    const delBtn = document.getElementById("detail-delete-btn");
    editBtn.hidden = !canWrite;
    archBtn.hidden = !canWrite;
    archBtn.textContent = s.archived_at ? "Restore shipment" : "Archive";
    archBtn.className = "btn btn-secondary";
    if (delBtn) {
      delBtn.hidden = !canWrite;
    }
  }

  // ---------- Row 3-Dots Action Menu ----------

  let rowActionMenuEl = null;
  let activeMenuTrigger = null;

  function makeMenuIcon(kind) {
    const attrs = {
      width: "16",
      height: "16",
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": "2",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    };
    const pathsByKind = {
      dots: [
        svgEl("circle", { cx: "5", cy: "12", r: "1.6", fill: "currentColor", stroke: "none" }),
        svgEl("circle", { cx: "12", cy: "12", r: "1.6", fill: "currentColor", stroke: "none" }),
        svgEl("circle", { cx: "19", cy: "12", r: "1.6", fill: "currentColor", stroke: "none" }),
      ],
      view: [
        svgEl("path", { d: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" }),
        svgEl("circle", { cx: "12", cy: "12", r: "3" }),
      ],
      edit: [
        svgEl("path", { d: "M12 20h9" }),
        svgEl("path", { d: "M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z" }),
      ],
      archive: [
        svgEl("polyline", { points: "3 6 5 6 21 6" }),
        svgEl("path", { d: "M19 6l-1 14H6L5 6" }),
        svgEl("path", { d: "M10 11v6" }),
        svgEl("path", { d: "M14 11v6" }),
        svgEl("path", { d: "M9 6V4h6v2" }),
      ],
      restore: [
        svgEl("path", { d: "M3 12a9 9 0 1 0 3-6.7L3 8" }),
        svgEl("path", { d: "M3 3v5h5" }),
      ],
      tracking: [
        svgEl("rect", { x: "1", y: "3", width: "15", height: "13", rx: "1" }),
        svgEl("polygon", { points: "16 8 20 8 23 11 23 16 16 16 16 8" }),
        svgEl("circle", { cx: "5.5", cy: "18.5", r: "2.5" }),
        svgEl("circle", { cx: "18.5", cy: "18.5", r: "2.5" }),
      ],
      invoice: [
        svgEl("path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" }),
        svgEl("polyline", { points: "14 2 14 8 20 8" }),
        svgEl("line", { x1: "8", y1: "13", x2: "16", y2: "13" }),
        svgEl("line", { x1: "8", y1: "17", x2: "13", y2: "17" }),
      ],
      billt: [
        svgEl("rect", { x: "3", y: "4", width: "18", height: "16", rx: "2" }),
        svgEl("line", { x1: "7", y1: "9", x2: "17", y2: "9" }),
        svgEl("line", { x1: "7", y1: "13", x2: "17", y2: "13" }),
        svgEl("line", { x1: "7", y1: "17", x2: "12", y2: "17" }),
      ],
    };
    return svgEl("svg", attrs, pathsByKind[kind] || []);
  }

  function closeRowActionMenu(restoreFocus = false) {
    if (!rowActionMenuEl || rowActionMenuEl.hidden) return;
    rowActionMenuEl.hidden = true;
    rowActionMenuEl.innerHTML = "";
    if (activeMenuTrigger) {
      activeMenuTrigger.setAttribute("aria-expanded", "false");
      if (restoreFocus) activeMenuTrigger.focus();
      activeMenuTrigger = null;
    }
  }

  function ensureRowActionMenu() {
    if (rowActionMenuEl) return rowActionMenuEl;
    rowActionMenuEl = el("div", {
      id: "row-action-menu",
      className: "row-action-menu",
      role: "menu",
    });
    rowActionMenuEl.hidden = true;
    document.body.appendChild(rowActionMenuEl);

    document.addEventListener("pointerdown", (e) => {
      if (!rowActionMenuEl || rowActionMenuEl.hidden) return;
      if (rowActionMenuEl.contains(e.target)) return;
      if (activeMenuTrigger && activeMenuTrigger.contains(e.target)) return;
      closeRowActionMenu(false);
    });

    document.addEventListener("keydown", (e) => {
      if (!rowActionMenuEl || rowActionMenuEl.hidden) return;
      if (e.key === "Escape") {
        e.preventDefault();
        closeRowActionMenu(true);
        return;
      }
      const items = Array.from(rowActionMenuEl.querySelectorAll('[role="menuitem"]'));
      if (!items.length) return;
      const idx = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") {
        e.preventDefault();
        items[(idx + 1) % items.length].focus();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        items[(idx - 1 + items.length) % items.length].focus();
      } else if (e.key === "Home") {
        e.preventDefault();
        items[0].focus();
      } else if (e.key === "End") {
        e.preventDefault();
        items[items.length - 1].focus();
      }
    });

    window.addEventListener("resize", () => closeRowActionMenu(false));
    window.addEventListener("scroll", () => closeRowActionMenu(false), true);
    return rowActionMenuEl;
  }

  function promptShipmentArchiveToggle(shipment) {
    const isArchived = Boolean(shipment.archived_at);
    confirmAction(
      isArchived ? "Restore Shipment" : "Archive Shipment",
      isArchived
        ? `Restore ${shipment.awb} back to active shipments?`
        : `Archive ${shipment.awb}? Archived shipments are hidden from public tracking and default lists, though their records remain in the database until deleted permanently.`,
      async () => {
        await apiFetch(`/api/shipments/${shipment.id}/${isArchived ? "restore" : "archive"}`, { method: "POST" });
        if (state.activeDetailShipment && state.activeDetailShipment.id === shipment.id) {
          closeDialog("detail-dialog");
        }
        showToast(isArchived ? "Shipment restored." : "Shipment archived.", "success");
        refreshActiveViews();
      }
    );
  }

  function promptShipmentPermanentDelete(shipment) {
    confirmAction(
      "Delete Shipment Permanently",
      `Permanently delete ${shipment.awb}? This will erase the shipment, all status history, and any uploaded receipt from the database forever. This action cannot be undone.`,
      async () => {
        await apiFetch(`/api/shipments/${shipment.id}`, { method: "DELETE" });
        if (state.activeDetailShipment && state.activeDetailShipment.id === shipment.id) {
          closeDialog("detail-dialog");
        }
        showToast(`Shipment ${shipment.awb} deleted permanently.`, "success");
        refreshActiveViews();
      }
    );
  }

  function openRowActionMenu(triggerBtn, shipment) {
    const menu = ensureRowActionMenu();
    if (activeMenuTrigger === triggerBtn && !menu.hidden) {
      closeRowActionMenu(false);
      return;
    }
    closeRowActionMenu(false);

    activeMenuTrigger = triggerBtn;
    triggerBtn.setAttribute("aria-expanded", "true");

    const addActionButton = (iconKind, label, onSelect, extraClass = "") => {
      const btn = el(
        "button",
        {
          type: "button",
          role: "menuitem",
          className: `row-action-item${extraClass ? " " + extraClass : ""}`,
        },
        [makeMenuIcon(iconKind), el("span", { textContent: label })]
      );
      btn.addEventListener("click", () => {
        closeRowActionMenu(false);
        onSelect();
      });
      menu.appendChild(btn);
    };

    addActionButton("view", "View", () => openDetailDialog(shipment.id));

    if (isOperatorOrAdmin()) {
      addActionButton("edit", "Edit", async () => {
        try {
          const full = shipment.consignor_name ? shipment : await apiFetch(`/api/shipments/${shipment.id}`);
          openShipmentForm(full);
        } catch (err) {
          showToast(err.message, "error");
        }
      });

      const isArchived = Boolean(shipment.archived_at);
      addActionButton(
        isArchived ? "restore" : "archive",
        isArchived ? "Restore" : "Archive",
        () => promptShipmentArchiveToggle(shipment),
        ""
      );
      addActionButton(
        "archive",
        "Delete permanently",
        () => promptShipmentPermanentDelete(shipment),
        "is-danger"
      );
    }

    const trackItem = el(
      "a",
      {
        href: `/track?awb=${encodeURIComponent(shipment.awb)}`,
        target: "_blank",
        rel: "noopener noreferrer",
        role: "menuitem",
        className: "row-action-item",
      },
      [makeMenuIcon("tracking"), el("span", { textContent: "Tracking" })]
    );
    trackItem.addEventListener("click", () => closeRowActionMenu(false));
    menu.appendChild(trackItem);

    const docTarget = shipment.consignor_name ? shipment : shipment.id;
    addActionButton("invoice", "Invoice", () => openDocumentPreview(docTarget, "invoice"));
    addActionButton("billt", "Bill-T", () => openDocumentPreview(docTarget, "billt"));

    menu.style.visibility = "hidden";
    menu.hidden = false;

    const btnRect = triggerBtn.getBoundingClientRect();
    const menuRect = menu.getBoundingClientRect();
    const pad = 12;
    let left = btnRect.right - menuRect.width;
    left = Math.max(pad, Math.min(left, window.innerWidth - menuRect.width - pad));

    let top = btnRect.bottom + 6;
    if (top + menuRect.height > window.innerHeight - pad && btnRect.top - 6 - menuRect.height >= pad) {
      top = btnRect.top - menuRect.height - 6;
    }

    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    menu.style.visibility = "visible";

    const firstItem = menu.querySelector('[role="menuitem"]');
    if (firstItem) firstItem.focus({ preventScroll: true });
  }

  function createRowMenuTrigger(shipment) {
    const btn = el(
      "button",
      {
        type: "button",
        className: "row-menu-btn",
        "aria-label": `Actions for AWB ${shipment.awb}`,
        "aria-haspopup": "menu",
        "aria-expanded": "false",
      },
      [makeMenuIcon("dots")]
    );
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      openRowActionMenu(btn, shipment);
    });
    return btn;
  }

  // ---------- Printable Invoice & Bill-T Modal ----------

  let docPreviewShipment = null;
  let docPreviewMode = "invoice";

  function syncPrintPageOrientation(mode) {
    let styleEl = document.getElementById("doc-print-page-style");
    if (!styleEl) {
      styleEl = document.createElement("style");
      styleEl.id = "doc-print-page-style";
      document.head.appendChild(styleEl);
    }
    if (mode === "billt") {
      styleEl.textContent = "@page { size: A4 landscape; margin: 7mm; }";
      document.body.dataset.printMode = "billt";
    } else {
      styleEl.textContent = "@page { size: A4 portrait; margin: 10mm; }";
      document.body.dataset.printMode = "invoice";
    }
  }

  function renderDocumentPreview() {
    if (!docPreviewShipment) return;
    const sheet = document.getElementById("doc-print-sheet");
    const tabInv = document.getElementById("doc-tab-invoice");
    const tabBt = document.getElementById("doc-tab-billt");
    if (!sheet) return;

    syncPrintPageOrientation(docPreviewMode);
    sheet.innerHTML = "";
    const settings = state.settings || {};
    if (docPreviewMode === "billt" && window.buildBillTDocument) {
      sheet.appendChild(window.buildBillTDocument(docPreviewShipment, settings));
    } else if (window.buildInvoiceDocument) {
      sheet.appendChild(window.buildInvoiceDocument(docPreviewShipment, settings));
    }

    if (tabInv) {
      const active = docPreviewMode === "invoice";
      tabInv.className = active ? "btn btn-sm btn-primary" : "btn btn-sm btn-secondary";
      tabInv.setAttribute("aria-selected", String(active));
    }
    if (tabBt) {
      const active = docPreviewMode === "billt";
      tabBt.className = active ? "btn btn-sm btn-primary" : "btn btn-sm btn-secondary";
      tabBt.setAttribute("aria-selected", String(active));
    }
  }

  async function openDocumentPreview(shipmentOrId, mode = "invoice") {
    docPreviewMode = mode === "billt" ? "billt" : "invoice";
    try {
      const [docsReady, fetchedShipment] = await Promise.all([
        ensureDocumentsLoaded(),
        typeof shipmentOrId === "number" || typeof shipmentOrId === "string"
          ? apiFetch(`/api/shipments/${shipmentOrId}`)
          : Promise.resolve(shipmentOrId),
      ]);
      if (!docsReady) {
        showToast("Printable document module could not be loaded.", "error");
        return;
      }
      docPreviewShipment = fetchedShipment;
      renderDocumentPreview();
      openDialog("doc-print-dialog");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("doc-tab-invoice").addEventListener("click", () => {
    docPreviewMode = "invoice";
    renderDocumentPreview();
  });

  document.getElementById("doc-tab-billt").addEventListener("click", () => {
    docPreviewMode = "billt";
    renderDocumentPreview();
  });

  document.getElementById("doc-print-btn").addEventListener("click", () => {
    syncPrintPageOrientation(docPreviewMode);
    window.print();
  });

  function parseFilenameFromDisposition(headerVal, fallback) {
    if (!headerVal) return fallback;
    const match = /filename="?([^";]+)"?/i.exec(headerVal);
    return match && match[1] ? match[1] : fallback;
  }

  async function triggerFileDownload(url, fetchOpts, fallbackFilename) {
    const resp = await fetch(url, { ...fetchOpts, credentials: "same-origin" });
    if (!resp.ok) {
      const ctype = resp.headers.get("content-type") || "";
      const errData = ctype.includes("application/json") ? await resp.json().catch(() => ({})) : {};
      const err = new Error(errData.error || `Download failed (${resp.status})`);
      err.fields = errData.fields || {};
      throw err;
    }
    const blob = await resp.blob();
    const fname = parseFilenameFromDisposition(resp.headers.get("Content-Disposition"), fallbackFilename);
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objUrl), 1500);
  }

  function renderDetailInvoicesArea(s) {
    const box = document.getElementById("detail-invoices-area");
    if (!box) return;
    box.replaceChildren();
    const invs = Array.isArray(s.invoices) ? s.invoices.filter((i) => i.invoice_number || i.invoice_amount) : [];
    if (!invs.length) {
      box.appendChild(el("p", { className: "field-hint", textContent: "No invoices recorded for this shipment." }));
      return;
    }

    const totalAmt = invs.reduce((acc, inv) => acc + (Number(inv.invoice_amount) || 0), 0);
    const headRow = el("div", {
      style: "display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.55rem;",
    }, [
      el("span", {
        style: "font-weight:700;font-size:0.9rem;color:var(--falcon-purple);",
        textContent: `Total Invoice Value: ${formatMoney(totalAmt)} (${invs.length} invoice${invs.length > 1 ? "s" : ""})`,
      }),
      el("button", {
        type: "button",
        className: "btn btn-secondary btn-sm",
        textContent: "Download All Invoices (ZIP)",
      }),
    ]);
    headRow.querySelector("button").addEventListener("click", async () => {
      try {
        const hasIds = invs.every((i) => i.id);
        if (hasIds) {
          await triggerFileDownload(`/api/shipments/${s.id}/invoices/zip`, { method: "GET" }, `Falcon_Invoices_${s.awb}.zip`);
        } else {
          await triggerFileDownload(
            "/api/invoices/zip",
            {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
              body: JSON.stringify({ invoices: invs, shipment: s }),
            },
            `Falcon_Invoices_${s.awb}.zip`
          );
        }
        showToast("Downloaded all invoices ZIP.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
    box.appendChild(headRow);

    const listWrap = el("div", { style: "display:grid;gap:0.45rem;" });
    invs.forEach((inv, idx) => {
      const ewbs = Array.isArray(inv.eway_bills) && inv.eway_bills.length ? inv.eway_bills.join(", ") : "None";
      const dlBtn = el("button", {
        type: "button",
        className: "btn btn-pdf-dl btn-sm",
        textContent: `Invoice #${idx + 1} – Download PDF`,
      });
      dlBtn.addEventListener("click", async () => {
        try {
          if (inv.id) {
            await triggerFileDownload(
              `/api/shipments/${s.id}/invoices/${inv.id}/pdf`,
              { method: "GET" },
              `Falcon_Invoice_${inv.invoice_number || idx + 1}.pdf`
            );
          } else {
            await triggerFileDownload(
              "/api/invoices/pdf",
              {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
                body: JSON.stringify({ invoice_index: idx + 1, invoice: inv, shipment: s }),
              },
              `Falcon_Invoice_${inv.invoice_number || idx + 1}.pdf`
            );
          }
          showToast(`Downloaded Invoice #${idx + 1} PDF.`, "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      });

      listWrap.appendChild(
        el("div", { className: "detail-inv-row" }, [
          el("div", {}, [
            el("strong", {
              className: "awb-mono",
              textContent: `#${idx + 1} · ${inv.invoice_number || "Untitled"} — ${formatMoney(inv.invoice_amount)}`,
            }),
            el("div", { className: "field-hint", textContent: `E-Way Bill(s): ${ewbs}` }),
          ]),
          dlBtn,
        ])
      );
    });
    box.appendChild(listWrap);
  }

  function renderDetailReceiptArea(s, canWrite) {
    const area = document.getElementById("detail-receipt-area");
    area.innerHTML = "";

    if (s.has_receipt && s.receipt_url) {
      const card = el("div", { className: "panel", style: "background:var(--bg-surface);" });
      card.appendChild(
        el("p", {
          style: "margin:0 0 0.65rem;font-weight:600;",
          textContent: `Attached file: ${s.receipt_original_name || "receipt"}`,
        })
      );
      if (s.receipt_is_image) {
        card.appendChild(
          el("img", {
            src: `${s.receipt_url}?t=${Date.now()}`,
            alt: `Receipt for ${s.awb}`,
            className: "receipt-preview-img",
          })
        );
      }
      const btnRow = el("div", { style: "display:flex;gap:0.6rem;flex-wrap:wrap;align-items:center;" }, [
        el("a", {
          href: s.receipt_url,
          target: "_blank",
          rel: "noopener noreferrer",
          className: "btn btn-primary btn-sm",
          textContent: "View receipt",
        }),
      ]);
      if (canWrite) {
        const removeBtn = el("button", { type: "button", className: "btn btn-danger btn-sm", textContent: "Remove receipt" });
        removeBtn.addEventListener("click", () => {
          confirmAction(
            "Remove Receipt",
            `Remove the customer-visible receipt from ${s.awb}?`,
            async () => {
              const updated = await apiFetch(`/api/shipments/${s.id}/receipt`, { method: "DELETE" });
              updated.events = s.events;
              renderDetailDialog(updated);
              showToast("Receipt removed.", "success");
            }
          );
        });
        btnRow.appendChild(removeBtn);
      }
      card.appendChild(btnRow);
      area.appendChild(card);
    } else {
      area.appendChild(el("p", { className: "field-hint", textContent: "No receipt is currently attached to this shipment." }));
    }

    if (canWrite) {
      const uploadForm = el("form", { style: "margin-top:0.85rem;display:flex;gap:0.65rem;flex-wrap:wrap;align-items:center;" });
      const fileIn = el("input", {
        type: "file",
        accept: ".pdf,.png,.jpg,.jpeg,.webp",
        "aria-label": s.has_receipt ? "Replace receipt file" : "Upload receipt file",
        style: "max-width:340px;",
      });
      const upBtn = el("button", {
        type: "submit",
        className: "btn btn-secondary btn-sm",
        textContent: s.has_receipt ? "Replace receipt" : "Upload receipt",
      });
      uploadForm.append(fileIn, upBtn);
      uploadForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!fileIn.files || !fileIn.files[0]) {
          showToast("Choose a PNG, JPG, WEBP, or PDF file first.", "error");
          return;
        }
        const fd = new FormData();
        fd.append("receipt", fileIn.files[0]);
        upBtn.disabled = true;
        try {
          const updated = await apiFetch(`/api/shipments/${s.id}/receipt`, { method: "POST", body: fd });
          updated.events = s.events;
          renderDetailDialog(updated);
          showToast("Receipt uploaded.", "success");
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          upBtn.disabled = false;
        }
      });
      area.appendChild(uploadForm);
    }
  }

  document.getElementById("status-update-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const s = state.activeDetailShipment;
    if (!s) return;
    const btn = document.getElementById("detail-status-submit");
    const nextStatus = document.getElementById("detail-new-status").value;
    const nextLocation = document.getElementById("detail-status-location").value.trim();
    const nextNote = document.getElementById("detail-status-note").value.trim();
    const snapshot = { ...s, events: [...(s.events || [])] };
    renderDetailDialog({
      ...s,
      status: nextStatus,
      events: [
        ...(s.events || []),
        {
          id: -1,
          status: nextStatus,
          location: nextLocation || s.branch || "",
          note: nextNote || `Status updated to ${nextStatus}`,
          event_at: new Date().toISOString(),
        },
      ],
    });
    btn.disabled = true;
    try {
      const updated = await apiFetch(`/api/shipments/${s.id}/status`, {
        method: "POST",
        json: {
          status: nextStatus,
          location: nextLocation,
          note: nextNote,
        },
      });
      renderDetailDialog(updated);
      showToast(`Status updated to ${updated.status}.`, "success");
      refreshActiveViews();
    } catch (err) {
      renderDetailDialog(snapshot);
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("detail-edit-btn").addEventListener("click", () => {
    if (!state.activeDetailShipment) return;
    const s = state.activeDetailShipment;
    closeDialog("detail-dialog");
    openShipmentForm(s);
  });

  document.getElementById("detail-archive-btn").addEventListener("click", () => {
    const s = state.activeDetailShipment;
    if (!s) return;
    promptShipmentArchiveToggle(s);
  });

  document.getElementById("detail-delete-btn").addEventListener("click", () => {
    const s = state.activeDetailShipment;
    if (!s) return;
    promptShipmentPermanentDelete(s);
  });

  // ---------- Create / Edit Shipment Form (Dynamic Multi-Invoice & Multi-Parcel) ----------

  const shipmentForm = document.getElementById("shipment-form");
  const sfBookingType = document.getElementById("sf-booking-type");
  const sfIsCod = document.getElementById("sf-is-cod");
  const sfCodWrap = document.getElementById("sf-cod-amount-wrap");
  const sfReceipt = document.getElementById("sf-receipt");
  const sfAdvToggle = document.getElementById("sf-advanced-toggle");
  const sfAdvSection = document.getElementById("sf-advanced-section");
  const sfPiecesInput = document.getElementById("sf-pieces");
  const sfWeightInput = document.getElementById("sf-weight");
  const sfInvoicesList = document.getElementById("sf-invoices-list");
  const sfParcelsList = document.getElementById("sf-parcels-list");

  const sfScanConsignorBtn = document.getElementById("sf-scan-consignor-btn");
  const sfScanReceiverBtn = document.getElementById("sf-scan-receiver-btn");
  const addrScanTitle = document.getElementById("addr-scan-title");
  const addrCamBtn = document.getElementById("addr-cam-btn");
  const addrUploadBtn = document.getElementById("addr-upload-btn");
  const addrUploadFile = document.getElementById("addr-upload-file");
  const addrMobileCamFile = document.getElementById("addr-mobile-cam-file");
  const addrCamWrap = document.getElementById("addr-cam-wrap");
  const addrCamVideo = document.getElementById("addr-cam-video");
  const addrCamCapture = document.getElementById("addr-cam-capture");
  const addrCamClose = document.getElementById("addr-cam-close");
  const addrCropWrap = document.getElementById("addr-crop-wrap");
  const addrCropStage = document.getElementById("addr-crop-stage");
  const addrCropCanvas = document.getElementById("addr-crop-canvas");
  const addrCropBox = document.getElementById("addr-crop-box");
  const addrCropReset = document.getElementById("addr-crop-reset");
  const addrCropDone = document.getElementById("addr-crop-done");
  const addrScanStatus = document.getElementById("addr-scan-status");

  let tesseractLoadPromise = null;
  let tesseractWorkerPromise = null;
  let addrCamStream = null;
  let activeAddrTarget = "consignor";
  let addrSourceCanvas = null;
  let addrCropNorm = { x: 0.08, y: 0.15, w: 0.84, h: 0.65 };
  let isScanningAddress = false;

  function setAddrScanStatus(msg, tone = "info") {
    if (!addrScanStatus) return;
    if (!msg) {
      addrScanStatus.hidden = true;
      addrScanStatus.textContent = "";
      addrScanStatus.className = "sf-receipt-scan-status";
      return;
    }
    addrScanStatus.hidden = false;
    addrScanStatus.textContent = msg;
    addrScanStatus.className = `sf-receipt-scan-status is-${tone}`;
  }

  function stopAddrCamera() {
    if (addrCamStream) {
      addrCamStream.getTracks().forEach((t) => t.stop());
      addrCamStream = null;
    }
    if (addrCamVideo) addrCamVideo.srcObject = null;
    if (addrCamWrap) addrCamWrap.hidden = true;
  }

  function ensureTesseractLoaded() {
    if (window.Tesseract && typeof window.Tesseract.createWorker === "function") {
      return Promise.resolve(true);
    }
    if (tesseractLoadPromise) return tesseractLoadPromise;
    tesseractLoadPromise = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = "/static/js/vendor/tesseract/tesseract.min.js?v=1";
      s.async = true;
      s.onload = () => resolve(Boolean(window.Tesseract && typeof window.Tesseract.createWorker === "function"));
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
    return tesseractLoadPromise;
  }

  async function getAddressOcrWorker() {
    if (tesseractWorkerPromise) return tesseractWorkerPromise;
    const loaded = await ensureTesseractLoaded();
    if (!loaded) {
      throw new Error("Unable to load the offline OCR scanner library.");
    }
    const base = `${window.location.origin}/static/js/vendor/tesseract`;
    tesseractWorkerPromise = window.Tesseract.createWorker("eng", 1, {
      workerPath: `${base}/worker.min.js`,
      corePath: `${base}/tesseract-core-lstm.js`,
      langPath: base,
      workerBlobURL: false,
      gzip: true,
      errorHandler: (err) => {
        tesseractWorkerPromise = null;
        if (window.console && typeof window.console.error === "function") {
          window.console.error("Address OCR worker error:", err);
        }
      },
    }).catch((err) => {
      tesseractWorkerPromise = null;
      throw err;
    });
    return tesseractWorkerPromise;
  }

  async function drawSourceToCanvas(source) {
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    let srcW = 0;
    let srcH = 0;
    let cleanupUrl = null;
    let drawable = source;

    if (source instanceof HTMLVideoElement) {
      srcW = source.videoWidth || 1280;
      srcH = source.videoHeight || 720;
    } else if (source instanceof Blob) {
      cleanupUrl = URL.createObjectURL(source);
      drawable = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => reject(new Error("Could not decode the selected image."));
        img.src = cleanupUrl;
      });
      srcW = drawable.naturalWidth || drawable.width || 1280;
      srcH = drawable.naturalHeight || drawable.height || 720;
    } else {
      throw new Error("Unsupported image source.");
    }

    try {
      const maxDim = 2400;
      const scale = Math.min(1, maxDim / Math.max(srcW, srcH, 1));
      canvas.width = Math.max(1, Math.round(srcW * scale));
      canvas.height = Math.max(1, Math.round(srcH * scale));
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(drawable, 0, 0, canvas.width, canvas.height);
      return canvas;
    } finally {
      if (cleanupUrl) URL.revokeObjectURL(cleanupUrl);
    }
  }

  function renderAddrCropBox() {
    if (!addrCropBox || !addrCropCanvas) return;
    const rect = addrCropCanvas.getBoundingClientRect();
    const cw = rect.width || addrCropStage.clientWidth || 1;
    const ch = rect.height || addrCropStage.clientHeight || 1;
    const left = Math.round(addrCropNorm.x * cw);
    const top = Math.round(addrCropNorm.y * ch);
    const width = Math.max(24, Math.round(addrCropNorm.w * cw));
    const height = Math.max(24, Math.round(addrCropNorm.h * ch));
    addrCropBox.style.left = `${left}px`;
    addrCropBox.style.top = `${top}px`;
    addrCropBox.style.width = `${width}px`;
    addrCropBox.style.height = `${height}px`;
  }

  async function loadImageIntoAddrCropper(source) {
    setAddrScanStatus("", "info");
    try {
      addrSourceCanvas = await drawSourceToCanvas(source);
      addrCropCanvas.width = addrSourceCanvas.width;
      addrCropCanvas.height = addrSourceCanvas.height;
      const ctx = addrCropCanvas.getContext("2d");
      ctx.drawImage(addrSourceCanvas, 0, 0);
      addrCropNorm = { x: 0.08, y: 0.15, w: 0.84, h: 0.65 };
      addrCropWrap.hidden = false;
      requestAnimationFrame(renderAddrCropBox);
      setAddrScanStatus("Drag the crop corners over the address area, then click Done.", "info");
    } catch (err) {
      setAddrScanStatus(err.message || "Could not load photo into cropper.", "error");
    }
  }

  if (addrCropBox && addrCropStage) {
    let dragState = null;
    const minNorm = 0.08;

    addrCropBox.addEventListener("pointerdown", (e) => {
      if (!addrSourceCanvas) return;
      e.preventDefault();
      const handleEl = e.target.closest("[data-handle]");
      const mode = handleEl ? handleEl.getAttribute("data-handle") : "move";
      const rect = addrCropCanvas.getBoundingClientRect();
      dragState = {
        mode,
        startX: e.clientX,
        startY: e.clientY,
        stageW: rect.width || 1,
        stageH: rect.height || 1,
        init: { ...addrCropNorm },
        pointerId: e.pointerId,
      };
      if (addrCropBox.setPointerCapture) {
        try {
          addrCropBox.setPointerCapture(e.pointerId);
        } catch (_err) {
          // Ignore if synthetic event without pointerId
        }
      }
    });

    addrCropBox.addEventListener("pointermove", (e) => {
      if (!dragState) return;
      const dx = (e.clientX - dragState.startX) / dragState.stageW;
      const dy = (e.clientY - dragState.startY) / dragState.stageH;
      const { x, y, w, h } = dragState.init;
      const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

      if (dragState.mode === "move") {
        addrCropNorm = {
          x: clamp(x + dx, 0, 1 - w),
          y: clamp(y + dy, 0, 1 - h),
          w,
          h,
        };
      } else {
        let nx = x;
        let ny = y;
        let nw = w;
        let nh = h;
        if (dragState.mode.includes("w")) {
          const nextX = clamp(x + dx, 0, x + w - minNorm);
          nw = w + (x - nextX);
          nx = nextX;
        }
        if (dragState.mode.includes("e")) {
          nw = clamp(w + dx, minNorm, 1 - nx);
        }
        if (dragState.mode.includes("n")) {
          const nextY = clamp(y + dy, 0, y + h - minNorm);
          nh = h + (y - nextY);
          ny = nextY;
        }
        if (dragState.mode.includes("s")) {
          nh = clamp(h + dy, minNorm, 1 - ny);
        }
        addrCropNorm = { x: nx, y: ny, w: nw, h: nh };
      }
      renderAddrCropBox();
    });

    const endDrag = (e) => {
      if (!dragState) return;
      if (addrCropBox.releasePointerCapture && e.pointerId !== undefined) {
        try {
          addrCropBox.releasePointerCapture(e.pointerId);
        } catch (_err) {
          // Ignore
        }
      }
      dragState = null;
    };
    addrCropBox.addEventListener("pointerup", endDrag);
    addrCropBox.addEventListener("pointercancel", endDrag);
    window.addEventListener("resize", () => {
      if (!addrCropWrap.hidden) renderAddrCropBox();
    });
  }

  function applyParsedAddressToTarget(target, ext) {
    if (!ext || typeof ext !== "object") return;
    const prefix = target === "receiver" ? "sf-receiver" : "sf-consignor";
    const setVal = (suffix, val) => {
      if (!val) return;
      const input = document.getElementById(`${prefix}-${suffix}`);
      if (input) input.value = String(val);
    };
    setVal("name", ext.name);
    setVal("phone", ext.phone);
    setVal("email", ext.email);
    setVal("city", ext.city);
    setVal("pincode", ext.pincode);
    setVal("state", ext.state);
    setVal("address", ext.address);
  }

  function openAddressScanner(target) {
    activeAddrTarget = target === "receiver" ? "receiver" : "consignor";
    stopAddrCamera();
    addrSourceCanvas = null;
    if (addrCropWrap) addrCropWrap.hidden = true;
    setAddrScanStatus("", "info");
    if (addrScanTitle) {
      addrScanTitle.textContent =
        activeAddrTarget === "receiver"
          ? "Scan & Crop Recipient (Consignee) Address"
          : "Scan & Crop Sender (Consignor) Address";
    }
    openDialog("addr-scan-dialog");
  }

  if (sfScanConsignorBtn) {
    sfScanConsignorBtn.addEventListener("click", () => openAddressScanner("consignor"));
  }
  if (sfScanReceiverBtn) {
    sfScanReceiverBtn.addEventListener("click", () => openAddressScanner("receiver"));
  }

  if (addrCamBtn) {
    addrCamBtn.addEventListener("click", async () => {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        if (addrMobileCamFile) addrMobileCamFile.click();
        return;
      }
      try {
        stopAddrCamera();
        if (addrCropWrap) addrCropWrap.hidden = true;
        setAddrScanStatus("Starting camera...", "info");
        addrCamStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
          audio: false,
        });
        addrCamVideo.srcObject = addrCamStream;
        await addrCamVideo.play();
        addrCamWrap.hidden = false;
        setAddrScanStatus("Point at the address and click Capture Photo to crop.", "info");
      } catch (_err) {
        stopAddrCamera();
        if (addrMobileCamFile) {
          setAddrScanStatus("Opening device camera photo picker...", "info");
          addrMobileCamFile.click();
        } else {
          setAddrScanStatus("Camera unavailable or denied. Use Upload Photo instead.", "error");
        }
      }
    });
  }

  if (addrCamClose) {
    addrCamClose.addEventListener("click", () => {
      stopAddrCamera();
      setAddrScanStatus("", "info");
    });
  }

  if (addrCamCapture) {
    addrCamCapture.addEventListener("click", async () => {
      if (!addrCamVideo || !addrCamVideo.videoWidth) {
        setAddrScanStatus("Camera feed is still starting. Wait a moment.", "error");
        return;
      }
      const frame = await drawSourceToCanvas(addrCamVideo);
      stopAddrCamera();
      addrSourceCanvas = frame;
      addrCropCanvas.width = frame.width;
      addrCropCanvas.height = frame.height;
      addrCropCanvas.getContext("2d").drawImage(frame, 0, 0);
      addrCropNorm = { x: 0.08, y: 0.15, w: 0.84, h: 0.65 };
      addrCropWrap.hidden = false;
      requestAnimationFrame(renderAddrCropBox);
      setAddrScanStatus("Crop tightly around the address block, then click Done.", "info");
    });
  }

  if (addrUploadBtn && addrUploadFile) {
    addrUploadBtn.addEventListener("click", () => addrUploadFile.click());
    addrUploadFile.addEventListener("change", async () => {
      const f = addrUploadFile.files && addrUploadFile.files[0];
      addrUploadFile.value = "";
      if (!f) return;
      stopAddrCamera();
      await loadImageIntoAddrCropper(f);
    });
  }

  if (addrMobileCamFile) {
    addrMobileCamFile.addEventListener("change", async () => {
      const f = addrMobileCamFile.files && addrMobileCamFile.files[0];
      addrMobileCamFile.value = "";
      if (!f) return;
      await loadImageIntoAddrCropper(f);
    });
  }

  if (addrCropReset) {
    addrCropReset.addEventListener("click", () => {
      addrCropNorm = { x: 0.03, y: 0.03, w: 0.94, h: 0.94 };
      renderAddrCropBox();
    });
  }

  if (addrCropDone) {
    addrCropDone.addEventListener("click", async () => {
      if (!addrSourceCanvas || isScanningAddress) return;
      isScanningAddress = true;
      addrCropDone.disabled = true;
      addrCamBtn.disabled = true;
      addrUploadBtn.disabled = true;
      setAddrScanStatus("Reading cropped address text (first scan may take a few seconds)...", "info");

      try {
        const sx = Math.max(0, Math.round(addrCropNorm.x * addrSourceCanvas.width));
        const sy = Math.max(0, Math.round(addrCropNorm.y * addrSourceCanvas.height));
        const sw = Math.max(16, Math.round(addrCropNorm.w * addrSourceCanvas.width));
        const sh = Math.max(16, Math.round(addrCropNorm.h * addrSourceCanvas.height));

        // Upscale small cropped regions so Tesseract reads fine printed address text accurately
        const minTargetW = 900;
        const scale = sw < minTargetW ? Math.min(3, minTargetW / sw) : 1;
        const cropCanvas = document.createElement("canvas");
        cropCanvas.width = Math.max(1, Math.round(sw * scale));
        cropCanvas.height = Math.max(1, Math.round(sh * scale));
        const cctx = cropCanvas.getContext("2d");
        cctx.fillStyle = "#ffffff";
        cctx.fillRect(0, 0, cropCanvas.width, cropCanvas.height);
        cctx.drawImage(addrSourceCanvas, sx, sy, sw, sh, 0, 0, cropCanvas.width, cropCanvas.height);

        const ocrResult = await Promise.race([
          (async () => {
            const worker = await getAddressOcrWorker();
            return worker.recognize(cropCanvas);
          })(),
          new Promise((_, reject) =>
            setTimeout(() => reject(new Error("Address scan timed out. Please retry with a clearer crop.")), 35000)
          ),
        ]);
        const rawText = (ocrResult && ocrResult.data && ocrResult.data.text) || "";
        if (!rawText.trim()) {
          setAddrScanStatus("No readable text in the cropped region. Adjust the crop and try again.", "error");
          return;
        }

        const parsed = await apiFetch("/api/shipments/parse-address", {
          method: "POST",
          json: { ocr_text: rawText, target: activeAddrTarget },
        });
        applyParsedAddressToTarget(activeAddrTarget, parsed.extracted);
        const label = activeAddrTarget === "receiver" ? "Recipient (Consignee)" : "Sender (Consignor)";
        showToast(`Auto-filled ${label} address (${parsed.filled_count} fields).`, "success");
        closeDialog("addr-scan-dialog");
      } catch (err) {
        setAddrScanStatus(err.message || "Address scan failed. Retry or enter manually.", "error");
      } finally {
        isScanningAddress = false;
        addrCropDone.disabled = false;
        addrCamBtn.disabled = false;
        addrUploadBtn.disabled = false;
      }
    });
  }

  let sfInvoiceRows = [{ invoice_number: "", invoice_amount: "", eway_bills: [""] }];
  let sfParcelRows = [{ length: "", width: "", height: "", weight_per_box: "", box_count: "1" }];
  let isSubmittingShipment = false;

  function formatInrSummary(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return "₹0";
    return "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  function formatWeightSummary(val) {
    const n = Number(val);
    if (!Number.isFinite(n) || n <= 0) return "0";
    return String(Number(n.toFixed(3)));
  }

  function computeLiveSummary() {
    let totalBoxes = 0;
    let totalWeight = 0;
    sfParcelRows.forEach((p) => {
      const boxes = Math.trunc(Number(p.box_count));
      const wt = Number(p.weight_per_box);
      if (Number.isInteger(boxes) && boxes >= 1) totalBoxes += boxes;
      if (Number.isFinite(wt) && wt > 0 && Number.isInteger(boxes) && boxes >= 1) {
        totalWeight += wt * boxes;
      }
    });

    let totalInvoice = 0;
    const perInvoice = sfInvoiceRows.map((inv, idx) => {
      const amt = Number(inv.invoice_amount);
      const cleanAmt = Number.isFinite(amt) && amt >= 0 ? amt : 0;
      totalInvoice += cleanAmt;
      return { index: idx + 1, amount: cleanAmt };
    });

    return {
      totalBoxes,
      totalWeight: Number(totalWeight.toFixed(3)),
      totalInvoice: Number(totalInvoice.toFixed(2)),
      perInvoice,
    };
  }

  function syncLiveSummaryUI() {
    const stats = computeLiveSummary();

    const sumBoxes = document.getElementById("sf-sum-boxes");
    const sumInv = document.getElementById("sf-sum-inv");
    const sumWt = document.getElementById("sf-sum-wt");
    const sumMeta = document.getElementById("sf-sum-meta");
    if (sumBoxes) sumBoxes.textContent = String(stats.totalBoxes);
    if (sumInv) sumInv.textContent = formatInrSummary(stats.totalInvoice);
    if (sumWt) sumWt.textContent = formatWeightSummary(stats.totalWeight);
    if (sumMeta) {
      sumMeta.textContent = `${sfInvoiceRows.length} invoice${sfInvoiceRows.length > 1 ? "s" : ""} · ${sfParcelRows.length} parcel entr${sfParcelRows.length > 1 ? "ies" : "y"}`;
    }

    const pillsBox = document.getElementById("sf-invoice-breakdown-pills");
    const calcInvTotal = document.getElementById("sf-invoice-calc-total");
    if (pillsBox) {
      pillsBox.replaceChildren(
        ...stats.perInvoice.map((item) =>
          el("span", {
            className: "sf-breakdown-pill",
            textContent: `Invoice #${item.index} = ${formatInrSummary(item.amount)}`,
          })
        )
      );
    }
    if (calcInvTotal) calcInvTotal.textContent = formatInrSummary(stats.totalInvoice);

    const pBoxes = document.getElementById("sf-parcel-total-boxes");
    const pWeight = document.getElementById("sf-parcel-total-weight");
    if (pBoxes) pBoxes.textContent = String(stats.totalBoxes);
    if (pWeight) pWeight.textContent = `${formatWeightSummary(stats.totalWeight)} KG`;

    if (sfPiecesInput) sfPiecesInput.value = String(stats.totalBoxes);
    if (sfWeightInput) sfWeightInput.value = formatWeightSummary(stats.totalWeight);
  }

  function gatherShipmentContextForPdf() {
    const stats = computeLiveSummary();
    return {
      awb: document.getElementById("sf-awb").value.trim(),
      tracking_number: document.getElementById("sf-tracking-number").value.trim(),
      customer_reference: document.getElementById("sf-customer-ref").value.trim(),
      booking_date: document.getElementById("sf-booking-date").value,
      booking_type: sfBookingType.value,
      courier_company: document.getElementById("sf-courier").value.trim(),
      shipment_mode: document.getElementById("sf-mode").value,
      content_type: document.getElementById("sf-content-type").value,
      service_type: document.getElementById("sf-service-type").value,
      branch: document.getElementById("sf-branch").value.trim(),
      product_name: document.getElementById("sf-product-name").value.trim(),
      consignor_name: document.getElementById("sf-consignor-name").value.trim(),
      consignor_phone: document.getElementById("sf-consignor-phone").value.trim(),
      consignor_email: document.getElementById("sf-consignor-email").value.trim(),
      consignor_city: document.getElementById("sf-consignor-city").value.trim(),
      consignor_state: document.getElementById("sf-consignor-state").value.trim(),
      consignor_pincode: document.getElementById("sf-consignor-pincode").value.trim(),
      consignor_address: document.getElementById("sf-consignor-address").value.trim(),
      receiver_name: document.getElementById("sf-receiver-name").value.trim(),
      receiver_phone: document.getElementById("sf-receiver-phone").value.trim(),
      receiver_email: document.getElementById("sf-receiver-email").value.trim(),
      receiver_city: document.getElementById("sf-receiver-city").value.trim(),
      receiver_state: document.getElementById("sf-receiver-state").value.trim(),
      receiver_pincode: document.getElementById("sf-receiver-pincode").value.trim(),
      receiver_address: document.getElementById("sf-receiver-address").value.trim(),
      total_boxes: stats.totalBoxes,
      total_weight: stats.totalWeight,
    };
  }

  function validateInvoicesClientSide(indices = null) {
    const errors = {};
    const seen = new Set();
    const targets = indices || sfInvoiceRows.map((_, i) => i);
    // Track all numbers for duplicate detection
    sfInvoiceRows.forEach((inv, idx) => {
      const no = String(inv.invoice_number || "").trim();
      const norm = no.toLowerCase();
      if (targets.includes(idx)) {
        if (!no) {
          errors[`invoice_${idx}_number`] = `Invoice #${idx + 1} number cannot be empty.`;
        } else if (seen.has(norm)) {
          errors[`invoice_${idx}_number`] = `Duplicate invoice number '${no}'.`;
        }
        const rawAmt = String(inv.invoice_amount ?? "").trim();
        const amtNum = Number(rawAmt);
        if (rawAmt === "" || !Number.isFinite(amtNum) || amtNum < 0) {
          errors[`invoice_${idx}_amount`] = `Invoice #${idx + 1} amount must be 0 or higher.`;
        }
      }
      if (no) seen.add(norm);
    });
    return errors;
  }

  function validateParcelsClientSide() {
    const errors = {};
    if (!sfParcelRows.length) {
      errors.parcels = "At least one parcel dimension entry is required.";
      return errors;
    }
    sfParcelRows.forEach((p, idx) => {
      [["length", "Length"], ["width", "Width"], ["height", "Height"]].forEach(([key, lbl]) => {
        const val = Number(p[key]);
        if (!Number.isFinite(val) || val <= 0) {
          errors[`parcel_${idx}_${key}`] = `Parcel #${idx + 1} ${lbl} must be positive (> 0).`;
        }
      });
      const wt = Number(p.weight_per_box);
      if (!Number.isFinite(wt) || wt <= 0) {
        errors[`parcel_${idx}_weight`] = `Parcel #${idx + 1} weight per box must be greater than 0.`;
      }
      const boxes = Number(p.box_count);
      if (!Number.isInteger(boxes) || boxes < 1) {
        errors[`parcel_${idx}_boxes`] = `Parcel #${idx + 1} boxes must be a positive whole number.`;
      }
    });
    return errors;
  }

  function serializeInvoicesPayload() {
    return sfInvoiceRows.map((inv) => ({
      invoice_number: String(inv.invoice_number || "").trim(),
      invoice_amount: String(inv.invoice_amount ?? "").trim() === "" ? "" : Number(inv.invoice_amount),
      eway_bills: (Array.isArray(inv.eway_bills) ? inv.eway_bills : [""])
        .map((x) => String(x || "").trim().toUpperCase())
        .filter(Boolean),
    }));
  }

  function serializeParcelsPayload() {
    return sfParcelRows.map((p) => ({
      length: p.length,
      width: p.width,
      height: p.height,
      weight_per_box: p.weight_per_box,
      box_count: p.box_count,
    }));
  }

  async function downloadSingleInvoicePdf(idx) {
    clearShipmentFormErrors();
    const errs = validateInvoicesClientSide([idx]);
    if (Object.keys(errs).length) {
      showShipmentFormFieldErrors(errs);
      showToast(Object.values(errs)[0], "error");
      return;
    }
    const inv = serializeInvoicesPayload()[idx];
    try {
      await triggerFileDownload(
        "/api/invoices/pdf",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({
            invoice_index: idx + 1,
            invoice: inv,
            shipment: gatherShipmentContextForPdf(),
          }),
        },
        `Falcon_Invoice_${inv.invoice_number || idx + 1}.pdf`
      );
      showToast(`Downloaded Falcon_Invoice_${inv.invoice_number || idx + 1}.pdf`, "success");
    } catch (err) {
      showToast(err.message, "error");
      if (err.fields) showShipmentFormFieldErrors(err.fields);
    }
  }

  async function downloadAllInvoicesZip() {
    clearShipmentFormErrors();
    const errs = validateInvoicesClientSide(null);
    if (Object.keys(errs).length) {
      showShipmentFormFieldErrors(errs);
      showToast(Object.values(errs)[0], "error");
      return;
    }
    const allInvs = serializeInvoicesPayload();
    const ctx = gatherShipmentContextForPdf();
    try {
      await triggerFileDownload(
        "/api/invoices/zip",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({ invoices: allInvs, shipment: ctx }),
        },
        `Falcon_Invoices_${ctx.awb || "Shipment"}.zip`
      );
      showToast(`Downloaded ZIP with ${allInvs.length} invoice PDF${allInvs.length > 1 ? "s" : ""}.`, "success");
    } catch (err) {
      showToast(err.message, "error");
      if (err.fields) showShipmentFormFieldErrors(err.fields);
    }
  }

  function clearFieldErrorByName(name) {
    const inp = shipmentForm.querySelector(`[name="${name}"]`);
    if (inp) inp.removeAttribute("aria-invalid");
    const sp = shipmentForm.querySelector(`[data-error-for="${name}"]`);
    if (sp) {
      sp.hidden = true;
      sp.textContent = "";
    }
  }

  function renderInvoicesList() {
    if (!sfInvoicesList) return;
    sfInvoicesList.replaceChildren();
    sfInvoiceRows.forEach((inv, idx) => {
      if (!Array.isArray(inv.eway_bills) || !inv.eway_bills.length) {
        inv.eway_bills = [""];
      }
      const noId = `sf-inv-no-${idx}`;
      const amtId = `sf-inv-amt-${idx}`;

      const cardHead = el("div", { className: "sf-invoice-card-head" }, [
        el("span", { className: "sf-row-badge", textContent: `Invoice #${idx + 1}` }),
        el("div", { className: "sf-invoice-card-actions" }, []),
      ]);

      const dlBtn = el("button", {
        type: "button",
        className: "btn btn-pdf-dl btn-sm",
        textContent: `Invoice #${idx + 1} – Download PDF`,
      });
      dlBtn.addEventListener("click", () => downloadSingleInvoicePdf(idx));

      const remBtn = el("button", {
        type: "button",
        className: "btn btn-red-remove btn-sm",
        textContent: "−",
        title: `Remove Invoice #${idx + 1}`,
        "aria-label": `Remove Invoice ${idx + 1}`,
        disabled: sfInvoiceRows.length <= 1,
      });
      remBtn.addEventListener("click", () => {
        if (sfInvoiceRows.length <= 1) return;
        sfInvoiceRows.splice(idx, 1);
        renderInvoicesList();
        syncLiveSummaryUI();
      });

      const actionsEl = cardHead.querySelector(".sf-invoice-card-actions");
      actionsEl.appendChild(dlBtn);
      actionsEl.appendChild(remBtn);

      const noInput = el("input", {
        type: "text",
        id: noId,
        name: `invoice_${idx}_number`,
        className: "awb-mono",
        placeholder: `e.g. 122${idx + 3}`,
        value: inv.invoice_number ?? "",
        required: true,
      });
      noInput.addEventListener("input", () => {
        sfInvoiceRows[idx].invoice_number = noInput.value;
        clearFieldErrorByName(`invoice_${idx}_number`);
      });

      const amtInput = el("input", {
        type: "number",
        id: amtId,
        name: `invoice_${idx}_amount`,
        min: "0",
        step: "0.01",
        placeholder: "0.00",
        value: inv.invoice_amount ?? "",
        required: true,
      });
      amtInput.addEventListener("input", () => {
        sfInvoiceRows[idx].invoice_amount = amtInput.value;
        clearFieldErrorByName(`invoice_${idx}_amount`);
        syncLiveSummaryUI();
      });

      const fieldsGrid = el("div", { className: "form-grid-2" }, [
        el("div", { className: "field", style: "margin-bottom:0;" }, [
          el("label", { for: noId }, [`Invoice #${idx + 1} Number `, el("span", { className: "req-mark", textContent: "*" })]),
          noInput,
          el("span", { className: "field-error", "data-error-for": `invoice_${idx}_number`, hidden: true }),
        ]),
        el("div", { className: "field", style: "margin-bottom:0;" }, [
          el("label", { for: amtId }, [`Invoice #${idx + 1} Amount (INR ₹) `, el("span", { className: "req-mark", textContent: "*" })]),
          amtInput,
          el("span", { className: "field-error", "data-error-for": `invoice_${idx}_amount`, hidden: true }),
        ]),
      ]);

      // Multiple E-Way Bills sub-section
      const addEwbBtn = el("button", {
        type: "button",
        className: "btn btn-green-add btn-sm",
        textContent: "+ E-Way Bill",
      });
      addEwbBtn.addEventListener("click", () => {
        sfInvoiceRows[idx].eway_bills.push("");
        renderInvoicesList();
        const added = document.getElementById(`sf-inv-${idx}-ewb-${sfInvoiceRows[idx].eway_bills.length - 1}`);
        if (added) added.focus();
      });

      const ewbListEl = el("div", { className: "sf-ewb-list" });
      inv.eway_bills.forEach((ewbVal, eIdx) => {
        const ewbId = `sf-inv-${idx}-ewb-${eIdx}`;
        const ewbInp = el("input", {
          type: "text",
          id: ewbId,
          name: `invoice_${idx}_eway_${eIdx}`,
          className: "awb-mono",
          placeholder: `E-Way Bill #${eIdx + 1} (optional)`,
          "aria-label": `Invoice ${idx + 1} E-Way Bill ${eIdx + 1}`,
          value: ewbVal ?? "",
        });
        ewbInp.addEventListener("input", () => {
          sfInvoiceRows[idx].eway_bills[eIdx] = ewbInp.value;
          clearFieldErrorByName(`invoice_${idx}_eway_${eIdx}`);
        });

        const ewbRem = el("button", {
          type: "button",
          className: "btn btn-red-remove btn-sm",
          textContent: "−",
          title: `Remove E-Way Bill #${eIdx + 1}`,
          "aria-label": `Remove Invoice ${idx + 1} E-Way Bill ${eIdx + 1}`,
          disabled: inv.eway_bills.length <= 1 && !String(ewbVal || "").trim(),
        });
        ewbRem.addEventListener("click", () => {
          if (sfInvoiceRows[idx].eway_bills.length > 1) {
            sfInvoiceRows[idx].eway_bills.splice(eIdx, 1);
          } else {
            sfInvoiceRows[idx].eway_bills[0] = "";
          }
          renderInvoicesList();
        });

        const rowWrap = el("div", {}, [
          el("div", { className: "sf-ewb-row" }, [ewbInp, ewbRem]),
          el("span", { className: "field-error", "data-error-for": `invoice_${idx}_eway_${eIdx}`, hidden: true }),
        ]);
        ewbListEl.appendChild(rowWrap);
      });

      const ewbBox = el("div", { className: "sf-ewb-box" }, [
        el("div", { className: "sf-ewb-head" }, [
          el("span", { className: "sf-ewb-head-title", textContent: `E-Way Bill Number(s) — Invoice #${idx + 1}` }),
          addEwbBtn,
        ]),
        ewbListEl,
      ]);

      const card = el("div", { className: "sf-invoice-card" }, [cardHead, fieldsGrid, ewbBox]);
      sfInvoicesList.appendChild(card);
    });
  }

  function renderParcelsList() {
    if (!sfParcelsList) return;
    sfParcelsList.replaceChildren();
    sfParcelRows.forEach((p, idx) => {
      const subId = `sf-parcel-sub-${idx}`;
      const calcRowWeight = () => {
        const w = Number(sfParcelRows[idx].weight_per_box);
        const b = Math.trunc(Number(sfParcelRows[idx].box_count));
        return Number.isFinite(w) && w > 0 && Number.isInteger(b) && b >= 1 ? w * b : 0;
      };

      const makeNumericField = (key, labelText, placeholder, stepVal, errKey) => {
        const fieldId = `sf-parcel-${idx}-${key}`;
        const inp = el("input", {
          type: "number",
          id: fieldId,
          name: errKey,
          min: key === "box_count" ? "1" : "0.01",
          step: stepVal,
          placeholder,
          "aria-label": `Parcel ${idx + 1} ${labelText}`,
          value: p[key] ?? "",
          required: true,
        });
        inp.addEventListener("input", () => {
          sfParcelRows[idx][key] = inp.value;
          clearFieldErrorByName(errKey);
          const subNode = document.getElementById(subId);
          if (subNode) subNode.textContent = `${formatWeightSummary(calcRowWeight())} KG`;
          syncLiveSummaryUI();
        });
        return el("div", { className: "sf-parcel-field" }, [
          el("label", { for: fieldId, textContent: labelText }),
          inp,
          el("span", { className: "field-error", "data-error-for": errKey, hidden: true }),
        ]);
      };

      const remBtn = el("button", {
        type: "button",
        className: "btn btn-red-remove btn-sm",
        textContent: "−",
        title: `Remove Parcel Dimensions #${idx + 1}`,
        "aria-label": `Remove Parcel Dimensions ${idx + 1}`,
        disabled: sfParcelRows.length <= 1,
      });
      remBtn.addEventListener("click", () => {
        if (sfParcelRows.length <= 1) return;
        sfParcelRows.splice(idx, 1);
        renderParcelsList();
        syncLiveSummaryUI();
      });

      const rowHead = el("div", { className: "sf-parcel-row-head" }, [
        el("span", { className: "sf-row-badge", textContent: `Parcel #${idx + 1}` }),
      ]);

      const rowEl = el("div", { className: "sf-parcel-row" }, [
        rowHead,
        makeNumericField("length", "Length (cm)", "L", "0.1", `parcel_${idx}_length`),
        makeNumericField("width", "Width (cm)", "W", "0.1", `parcel_${idx}_width`),
        makeNumericField("height", "Height (cm)", "H", "0.1", `parcel_${idx}_height`),
        makeNumericField("weight_per_box", "Weight / Box (KG)", "KG", "0.01", `parcel_${idx}_weight`),
        makeNumericField("box_count", "Boxes", "Qty", "1", `parcel_${idx}_boxes`),
        el("div", { id: subId, className: "sf-parcel-subtotal", textContent: `${formatWeightSummary(calcRowWeight())} KG` }),
        el("div", { className: "sf-parcel-remove-cell" }, [remBtn]),
      ]);

      sfParcelsList.appendChild(rowEl);
    });
  }

  document.getElementById("sf-add-invoice-btn").addEventListener("click", () => {
    if (sfInvoiceRows.length >= 100) {
      showToast("Maximum 100 invoices supported per shipment.", "error");
      return;
    }
    sfInvoiceRows.push({ invoice_number: "", invoice_amount: "", eway_bills: [""] });
    renderInvoicesList();
    syncLiveSummaryUI();
    const nextInp = document.getElementById(`sf-inv-no-${sfInvoiceRows.length - 1}`);
    if (nextInp) nextInp.focus();
  });

  document.getElementById("sf-download-all-invoices-btn").addEventListener("click", downloadAllInvoicesZip);

  document.getElementById("sf-add-parcel-btn").addEventListener("click", () => {
    if (sfParcelRows.length >= 100) {
      showToast("Maximum 100 parcel entries supported per shipment.", "error");
      return;
    }
    sfParcelRows.push({ length: "", width: "", height: "", weight_per_box: "", box_count: "1" });
    renderParcelsList();
    syncLiveSummaryUI();
    const nextInp = document.getElementById(`sf-parcel-${sfParcelRows.length - 1}-length`);
    if (nextInp) nextInp.focus();
  });

  function syncBookingTypeAndCodUI() {
    const rateLabel = document.getElementById("sf-rate-label");
    rateLabel.textContent = "Freight / Shipment charge (₹, optional)";
    sfCodWrap.hidden = !sfIsCod.checked;
  }

  sfBookingType.addEventListener("change", syncBookingTypeAndCodUI);
  sfIsCod.addEventListener("change", syncBookingTypeAndCodUI);

  sfAdvToggle.addEventListener("click", () => {
    const expanded = sfAdvToggle.getAttribute("aria-expanded") === "true";
    sfAdvToggle.setAttribute("aria-expanded", String(!expanded));
    sfAdvSection.hidden = expanded;
    sfAdvToggle.textContent = expanded ? "Show advanced fields" : "Hide advanced fields";
  });

  sfReceipt.addEventListener("change", () => {
    const file = sfReceipt.files && sfReceipt.files[0];
    document.getElementById("sf-receipt-selected").textContent = file ? `Selected: ${file.name}` : "";
  });

  function generateAutoAwb() {
    const stamp = Date.now().toString().slice(-6);
    const rand = Math.floor(100 + Math.random() * 900);
    return `FLC-${stamp}${rand}`;
  }

  document.getElementById("sf-gen-awb").addEventListener("click", () => {
    document.getElementById("sf-awb").value = generateAutoAwb();
  });

  document.getElementById("sf-pickup-preset").addEventListener("change", (e) => {
    const id = Number(e.target.value);
    const addr = state.pickupAddresses.find((a) => a.id === id);
    if (!addr) return;
    document.getElementById("sf-consignor-city").value = addr.city;
    document.getElementById("sf-consignor-state").value = addr.state;
    document.getElementById("sf-consignor-country").value = addr.country;
    document.getElementById("sf-consignor-pincode").value = addr.pincode;
    document.getElementById("sf-consignor-address").value = addr.address;
  });

  function clearShipmentFormErrors() {
    document.getElementById("shipment-form-error").hidden = true;
    shipmentForm.querySelectorAll("[aria-invalid]").forEach((i) => i.removeAttribute("aria-invalid"));
    shipmentForm.querySelectorAll("[data-error-for]").forEach((span) => {
      span.hidden = true;
      span.textContent = "";
    });
  }

  function resolveShipmentFieldInput(field) {
    let input = shipmentForm.querySelector(`[name="${field}"]`);
    if (input) return input;
    const invM = String(field).match(/^invoice_(\d+)_(number|amount|eway_bills)$/);
    if (invM) {
      const idx = invM[1];
      if (invM[2] === "number") return document.getElementById(`sf-inv-no-${idx}`);
      if (invM[2] === "amount") return document.getElementById(`sf-inv-amt-${idx}`);
      return document.getElementById(`sf-inv-ewb-${idx}-0`);
    }
    const parM = String(field).match(/^parcel_(\d+)_(length|width|height|weight|boxes)$/);
    if (parM) {
      const col = parM[2] === "weight" ? "weight" : parM[2];
      return document.getElementById(`sf-parcel-${parM[1]}-${col}`);
    }
    return null;
  }

  function showShipmentFormFieldErrors(fields) {
    let firstInput = null;
    Object.entries(fields || {}).forEach(([field, msg]) => {
      const input = resolveShipmentFieldInput(field);
      if (input) {
        input.setAttribute("aria-invalid", "true");
        if (!firstInput) firstInput = input;
      }
      const errSpan = shipmentForm.querySelector(`[data-error-for="${field}"]`);
      if (errSpan) {
        errSpan.textContent = msg;
        errSpan.hidden = false;
      }
    });
    if (firstInput) {
      firstInput.scrollIntoView({ behavior: "smooth", block: "center" });
      try {
        firstInput.focus({ preventScroll: true });
      } catch (_e) {
        firstInput.focus();
      }
    }
  }

  function openShipmentForm(existing = null, prefillAwb = "") {
    clearShipmentFormErrors();
    shipmentForm.reset();
    state.editingShipmentId = existing ? existing.id : null;
    document.getElementById("shipment-form-title").textContent = existing ? `Edit ${existing.awb}` : "Create Shipment";
    document.getElementById("sf-receipt-selected").textContent = "";

    // Populate saved pickup presets
    const presetSel = document.getElementById("sf-pickup-preset");
    presetSel.innerHTML = "";
    presetSel.appendChild(el("option", { value: "", textContent: "Choose saved pickup address (optional)" }));
    state.pickupAddresses.forEach((a) => {
      presetSel.appendChild(el("option", { value: a.id, textContent: `${a.alias} — ${a.city} (${a.pincode})` }));
    });

    const todayIso = new Date().toISOString().slice(0, 10);
    const defs = state.settings || {};

    document.getElementById("sf-awb").value = existing ? existing.awb : (prefillAwb || generateAutoAwb());
    document.getElementById("sf-booking-date").value = existing ? existing.booking_date : todayIso;
    document.getElementById("sf-booking-type").value = existing ? existing.booking_type : "Cash";
    document.getElementById("sf-shipment-type").value = existing ? existing.shipment_type : "Domestic";
    document.getElementById("sf-courier").value = existing ? existing.courier_company : "Falcon";
    document.getElementById("sf-mode").value = existing ? existing.shipment_mode : defs.default_mode || "Air";
    document.getElementById("sf-content-type").value = existing ? existing.content_type : "NDOX";
    document.getElementById("sf-service-type").value = existing ? existing.service_type : defs.default_service || "Fasttrack";
    document.getElementById("sf-vehicle-number").value = existing ? existing.vehicle_number || "" : "";
    document.getElementById("sf-vehicle-type").value = existing ? existing.vehicle_type || "" : "";
    document.getElementById("sf-tracking-number").value = existing ? existing.tracking_number || "" : "";
    document.getElementById("sf-customer-ref").value = existing ? existing.customer_reference || "" : "";
    document.getElementById("sf-status").value = existing ? existing.status : "Booked";
    document.getElementById("sf-delivery-date").value = existing ? existing.delivery_date || "" : "";
    document.getElementById("sf-branch").value = existing ? existing.branch : defs.default_branch || "Pune";

    document.getElementById("sf-consignor-name").value = existing ? existing.consignor_name : "";
    document.getElementById("sf-consignor-phone").value = existing ? existing.consignor_phone : "";
    document.getElementById("sf-consignor-email").value = existing ? existing.consignor_email : "";
    document.getElementById("sf-consignor-city").value = existing ? existing.consignor_city : "";
    document.getElementById("sf-consignor-pincode").value = existing ? existing.consignor_pincode : "";
    document.getElementById("sf-consignor-state").value = existing ? existing.consignor_state : "";
    document.getElementById("sf-consignor-country").value = existing ? existing.consignor_country : "India";
    document.getElementById("sf-consignor-address").value = existing ? existing.consignor_address : "";

    document.getElementById("sf-receiver-name").value = existing ? existing.receiver_name : "";
    document.getElementById("sf-receiver-phone").value = existing ? existing.receiver_phone : "";
    document.getElementById("sf-receiver-email").value = existing ? existing.receiver_email : "";
    document.getElementById("sf-receiver-city").value = existing ? existing.receiver_city : "";
    document.getElementById("sf-receiver-pincode").value = existing ? existing.receiver_pincode : "";
    document.getElementById("sf-receiver-state").value = existing ? existing.receiver_state : "";
    document.getElementById("sf-receiver-country").value = existing ? existing.receiver_country : "India";
    document.getElementById("sf-receiver-address").value = existing ? existing.receiver_address : "";

    document.getElementById("sf-rate").value = existing && existing.rate !== null ? existing.rate : "";
    document.getElementById("sf-is-cod").checked = existing ? Boolean(existing.is_cod) : false;
    document.getElementById("sf-cod-amount").value = existing && existing.cod_amount ? existing.cod_amount : "";
    document.getElementById("sf-internal-note").value = existing ? existing.internal_note : "";

    // Dynamic Invoices & E-Way Bills
    if (existing && Array.isArray(existing.invoices) && existing.invoices.length) {
      sfInvoiceRows = existing.invoices.map((inv) => ({
        invoice_number: inv.invoice_number || "",
        invoice_amount:
          inv.invoice_amount !== null && inv.invoice_amount !== undefined ? String(inv.invoice_amount) : "",
        eway_bills:
          Array.isArray(inv.eway_bills) && inv.eway_bills.length
            ? inv.eway_bills.map((x) => String(x || ""))
            : [""],
      }));
    } else if (existing && (existing.invoice_no || existing.invoice_val !== null || existing.eway_bill_no)) {
      const ewbs = existing.eway_bill_no
        ? String(existing.eway_bill_no).split(",").map((x) => x.trim()).filter(Boolean)
        : [];
      sfInvoiceRows = [
        {
          invoice_number: existing.invoice_no || "",
          invoice_amount: existing.invoice_val !== null && existing.invoice_val !== undefined ? String(existing.invoice_val) : "0",
          eway_bills: ewbs.length ? ewbs : [""],
        },
      ];
    } else {
      sfInvoiceRows = [{ invoice_number: "", invoice_amount: "", eway_bills: [""] }];
    }
    renderInvoicesList();

    // Dynamic Parcel Dimensions (each entry: L, W, H, weight of ONE box, number of boxes)
    if (existing && Array.isArray(existing.parcels) && existing.parcels.length) {
      sfParcelRows = existing.parcels.map((p) => ({
        length: p.length !== null && p.length !== undefined ? String(p.length) : "",
        width: p.width !== null && p.width !== undefined ? String(p.width) : "",
        height: p.height !== null && p.height !== undefined ? String(p.height) : "",
        weight_per_box: p.weight_per_box !== null && p.weight_per_box !== undefined ? String(p.weight_per_box) : "",
        box_count: p.box_count !== null && p.box_count !== undefined ? String(p.box_count) : "1",
      }));
    } else if (existing) {
      const legacyBoxes = Math.max(1, Number(existing.pieces || 1));
      const legacyPerBox = existing.actual_weight ? Number((Number(existing.actual_weight) / legacyBoxes).toFixed(3)) : "";
      const firstBox =
        Array.isArray(existing.box_dimensions) && existing.box_dimensions.length ? existing.box_dimensions[0] : {};
      sfParcelRows = [
        {
          length: existing.length || firstBox.length || "",
          width: existing.width || firstBox.width || "",
          height: existing.height || firstBox.height || "",
          weight_per_box: legacyPerBox ? String(legacyPerBox) : "",
          box_count: String(legacyBoxes),
        },
      ];
    } else {
      sfParcelRows = [{ length: "", width: "", height: "", weight_per_box: "", box_count: "1" }];
    }
    renderParcelsList();
    syncLiveSummaryUI();

    // Advanced
    document.getElementById("sf-product-name").value = existing ? existing.product_name : "";
    document.getElementById("sf-risk-cover").value = existing ? existing.risk_cover_type : "Company";
    document.getElementById("sf-other-charges").value = existing ? existing.other_charges : 0;
    document.getElementById("sf-fuel-charge").checked = existing ? Boolean(existing.is_fuel_charge_applied) : false;

    const existingReceiptBox = document.getElementById("sf-existing-receipt");
    existingReceiptBox.innerHTML = "";
    if (existing && existing.has_receipt && existing.receipt_url) {
      existingReceiptBox.hidden = false;
      existingReceiptBox.appendChild(
        el("span", {
          className: "field-hint",
          textContent: `Current receipt: ${existing.receipt_original_name || "attached"} — `,
        })
      );
      existingReceiptBox.appendChild(
        el("a", { href: existing.receipt_url, target: "_blank", rel: "noopener noreferrer", textContent: "View current file" })
      );
    } else {
      existingReceiptBox.hidden = true;
    }

    sfAdvSection.hidden = true;
    sfAdvToggle.setAttribute("aria-expanded", "false");
    sfAdvToggle.textContent = "Show advanced fields";
    syncBookingTypeAndCodUI();
    openDialog("shipment-form-dialog");
  }

  ["topbar-create-btn", "overview-create-btn", "shipments-create-btn"].forEach((id) => {
    document.getElementById(id).addEventListener("click", () => openShipmentForm(null));
  });

  async function submitShipmentForm(action) {
    if (isSubmittingShipment) return;
    clearShipmentFormErrors();

    const clientErrors = {
      ...validateInvoicesClientSide(null),
      ...validateParcelsClientSide(),
    };
    if (Object.keys(clientErrors).length) {
      const formErr = document.getElementById("shipment-form-error");
      const firstSpecific = Object.values(clientErrors)[0] || "Please fix the highlighted fields.";
      formErr.textContent = firstSpecific;
      formErr.hidden = false;
      showToast(firstSpecific, "error");
      showShipmentFormFieldErrors(clientErrors);
      return;
    }

    const saveBtn = document.getElementById("sf-save-btn");
    const bookBtn = document.getElementById("shipment-form-submit");
    const clearBtn = document.getElementById("sf-clear-btn");
    isSubmittingShipment = true;
    saveBtn.disabled = true;
    bookBtn.disabled = true;
    clearBtn.disabled = true;

    if (action === "save_and_book") {
      document.getElementById("sf-status").value = "Booked";
    }

    const stats = computeLiveSummary();
    const fd = new FormData(shipmentForm);
    fd.set("booking_action", action);
    fd.set("pieces", String(stats.totalBoxes));
    fd.set("actual_weight", String(stats.totalWeight));
    fd.set("is_cod", sfIsCod.checked ? "1" : "0");
    fd.set("is_fuel_charge_applied", document.getElementById("sf-fuel-charge").checked ? "1" : "0");
    fd.set("invoices", JSON.stringify(serializeInvoicesPayload()));
    fd.set("parcels", JSON.stringify(serializeParcelsPayload()));
    if (!sfReceipt.files || !sfReceipt.files[0]) {
      fd.delete("receipt");
    }

    const url = state.editingShipmentId ? `/api/shipments/${state.editingShipmentId}` : "/api/shipments";
    const method = state.editingShipmentId ? "PUT" : "POST";

    try {
      const saved = await apiFetch(url, { method, body: fd });
      closeDialog("shipment-form-dialog");
      const verb = action === "save_and_book" ? "Saved & Booked" : state.editingShipmentId ? "Updated" : "Saved";
      showToast(`${verb} ${saved.awb} (${saved.total_boxes} boxes · ₹${saved.total_invoice_amount} · ${saved.total_weight} kg).`, "success");
      refreshActiveViews();
    } catch (err) {
      const formErr = document.getElementById("shipment-form-error");
      const firstSpecific = (err.fields && Object.values(err.fields)[0]) || err.message;
      formErr.textContent = firstSpecific;
      formErr.hidden = false;
      showToast(firstSpecific, "error");
      showShipmentFormFieldErrors(err.fields);
    } finally {
      isSubmittingShipment = false;
      saveBtn.disabled = false;
      bookBtn.disabled = false;
      clearBtn.disabled = false;
    }
  }

  shipmentForm.addEventListener("input", (e) => {
    const tgt = e.target;
    if (tgt && tgt.hasAttribute && tgt.hasAttribute("aria-invalid")) {
      tgt.removeAttribute("aria-invalid");
    }
  });

  shipmentForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitShipmentForm("save_and_book");
  });

  document.getElementById("sf-save-btn").addEventListener("click", () => {
    submitShipmentForm("save");
  });

  document.getElementById("sf-clear-btn").addEventListener("click", () => {
    confirmAction(
      "Clear Shipment Form",
      "Clear all entered shipment details, invoices, E-Way bills, and parcel dimensions? Calculated totals will be reset to zero.",
      () => {
        clearShipmentFormErrors();
        shipmentForm.reset();
        const todayIso = new Date().toISOString().slice(0, 10);
        const defs = state.settings || {};
        document.getElementById("sf-booking-date").value = todayIso;
        document.getElementById("sf-booking-type").value = "Cash";
        document.getElementById("sf-shipment-type").value = "Domestic";
        document.getElementById("sf-courier").value = "Falcon";
        document.getElementById("sf-mode").value = defs.default_mode || "Air";
        document.getElementById("sf-content-type").value = "NDOX";
        document.getElementById("sf-service-type").value = defs.default_service || "Fasttrack";
        document.getElementById("sf-status").value = "Booked";
        document.getElementById("sf-branch").value = defs.default_branch || "Pune";
        document.getElementById("sf-consignor-country").value = "India";
        document.getElementById("sf-receiver-country").value = "India";
        document.getElementById("sf-risk-cover").value = "Company";
        document.getElementById("sf-other-charges").value = 0;
        document.getElementById("sf-receipt-selected").textContent = "";
        sfInvoiceRows = [{ invoice_number: "", invoice_amount: "", eway_bills: [""] }];
        sfParcelRows = [{ length: "", width: "", height: "", weight_per_box: "", box_count: "1" }];
        renderInvoicesList();
        renderParcelsList();
        syncLiveSummaryUI();
        syncBookingTypeAndCodUI();
        showToast("Form cleared and totals reset.", "info");
      }
    );
  });

  // ---------- Bulk Excel Upload ----------

  const bulkDropzone = document.getElementById("bulk-dropzone");
  const bulkFileInput = document.getElementById("bulk-file-input");
  const bulkFileName = document.getElementById("bulk-file-name");
  const bulkPreviewBtn = document.getElementById("bulk-preview-btn");
  const bulkCommitBtn = document.getElementById("bulk-commit-btn");
  const bulkError = document.getElementById("bulk-error");
  const bulkSummary = document.getElementById("bulk-summary");
  const bulkPreviewWrap = document.getElementById("bulk-preview-wrap");
  const bulkPreviewBody = document.getElementById("bulk-preview-body");
  const bulkSelectAll = document.getElementById("bulk-select-all");

  function setBulkFile(file) {
    state.bulkFile = file || null;
    bulkFileName.textContent = file ? `Selected: ${file.name}` : "No file selected yet";
    bulkPreviewBtn.disabled = !file;
    bulkError.hidden = true;
    bulkSummary.hidden = true;
    bulkPreviewWrap.hidden = true;
    bulkCommitBtn.disabled = true;
    state.bulkPreviewRows = [];
  }

  document.getElementById("open-bulk-btn").addEventListener("click", () => {
    bulkFileInput.value = "";
    setBulkFile(null);
    openDialog("bulk-dialog");
  });

  bulkDropzone.addEventListener("click", () => bulkFileInput.click());
  bulkDropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      bulkFileInput.click();
    }
  });
  bulkDropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    bulkDropzone.classList.add("is-dragover");
  });
  bulkDropzone.addEventListener("dragleave", () => bulkDropzone.classList.remove("is-dragover"));
  bulkDropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    bulkDropzone.classList.remove("is-dragover");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setBulkFile(e.dataTransfer.files[0]);
    }
  });
  bulkFileInput.addEventListener("change", () => setBulkFile(bulkFileInput.files && bulkFileInput.files[0]));

  bulkPreviewBtn.addEventListener("click", async () => {
    if (!state.bulkFile) return;
    bulkError.hidden = true;
    bulkSummary.hidden = true;
    bulkPreviewBtn.disabled = true;
    const fd = new FormData();
    fd.append("file", state.bulkFile);

    try {
      const res = await apiFetch("/api/shipments/import/preview", { method: "POST", body: fd });
      state.bulkPreviewRows = res.rows || [];
      bulkSummary.textContent =
        `Sheet "${res.sheet_name}": ${res.total_rows} row(s) scanned — ` +
        `${res.valid_rows} valid, ${res.invalid_rows} with errors.`;
      bulkSummary.hidden = false;

      bulkPreviewBody.innerHTML = "";
      state.bulkPreviewRows.forEach((row, idx) => {
        const cb = el("input", {
          type: "checkbox",
          className: "bulk-row-cb",
          "aria-label": `Select row ${row.row_number} (${row.awb || "missing AWB"})`,
        });
        cb.dataset.index = String(idx);
        cb.disabled = !row.valid;
        cb.checked = Boolean(row.valid);
        cb.addEventListener("change", updateBulkCommitState);

        const valCell = el("td");
        if (row.valid) {
          valCell.appendChild(el("span", { className: "status-chip status-Delivered", textContent: "Valid" }));
        } else {
          valCell.appendChild(el("span", { className: "status-chip status-Exception", textContent: "Invalid" }));
          valCell.appendChild(
            el("div", {
              style: "margin-top:0.3rem;font-size:0.8rem;color:var(--status-danger-fg);",
              textContent: (row.errors || []).join(" · "),
            })
          );
        }

        bulkPreviewBody.appendChild(
          el("tr", {}, [
            el("td", {}, [cb]),
            el("td", { textContent: String(row.row_number) }),
            el("td", {
              className: "awb-mono",
              textContent: row.awb ? `${row.awb}${row.awb_autogenerated ? " (auto)" : ""}` : "—",
            }),
            el("td", { textContent: row.consignor_name || "—" }),
            el("td", { textContent: row.receiver_name || "—" }),
            el("td", { textContent: row.courier_company || "—" }),
            el("td", { textContent: formatMoney(row.rate) }),
            valCell,
          ])
        );
      });

      bulkSelectAll.checked = res.valid_rows > 0;
      bulkPreviewWrap.hidden = false;
      updateBulkCommitState();
    } catch (err) {
      bulkError.textContent = err.message;
      bulkError.hidden = false;
    } finally {
      bulkPreviewBtn.disabled = false;
    }
  });

  function updateBulkCommitState() {
    const checked = document.querySelectorAll(".bulk-row-cb:checked").length;
    bulkCommitBtn.disabled = checked === 0;
    bulkCommitBtn.textContent = checked > 0 ? `Import ${checked} selected row${checked === 1 ? "" : "s"}` : "Import selected valid rows";
  }

  bulkSelectAll.addEventListener("change", () => {
    document.querySelectorAll(".bulk-row-cb:not(:disabled)").forEach((cb) => {
      cb.checked = bulkSelectAll.checked;
    });
    updateBulkCommitState();
  });

  bulkCommitBtn.addEventListener("click", async () => {
    const selected = [];
    document.querySelectorAll(".bulk-row-cb:checked").forEach((cb) => {
      const idx = Number(cb.dataset.index);
      const row = state.bulkPreviewRows[idx];
      if (row && row.valid) selected.push(row);
    });
    if (!selected.length) return;
    bulkCommitBtn.disabled = true;
    bulkError.hidden = true;
    try {
      const res = await apiFetch("/api/shipments/import/commit", {
        method: "POST",
        json: { rows: selected },
      });
      closeDialog("bulk-dialog");
      showToast(`Imported ${res.imported_count} shipment(s).`, "success");
      refreshActiveViews();
    } catch (err) {
      bulkError.textContent = err.message;
      bulkError.hidden = false;
      bulkCommitBtn.disabled = false;
    }
  });

  // ---------- Users & Team ----------

  const usersShowArchived = document.getElementById("users-show-archived");
  const userForm = document.getElementById("user-form");

  async function loadUsers() {
    const banner = document.getElementById("users-permission-banner");
    const wrap = document.getElementById("users-table-wrap");
    const addBtn = document.getElementById("add-user-btn");
    if (!isAdmin()) {
      banner.hidden = false;
      wrap.hidden = true;
      addBtn.hidden = true;
      return;
    }
    banner.hidden = true;
    wrap.hidden = false;
    addBtn.hidden = false;

    const tbody = document.getElementById("users-table-body");
    renderTableSkeleton(tbody, 6, 3);
    try {
      const inc = usersShowArchived.checked ? "1" : "0";
      const data = await apiFetch(`/api/users?include_deleted=${inc}`);
      clearTableBusy(tbody);
      tbody.replaceChildren();
      (data.users || []).forEach((u) => {
        const isArchived = Boolean(u.deleted_at);
        const statusChip = isArchived
          ? el("span", { className: "status-chip status-RTO", textContent: "Archived" })
          : u.is_active
          ? el("span", { className: "status-chip status-Delivered", textContent: "Active" })
          : el("span", { className: "status-chip status-Exception", textContent: "Inactive" });

        const btns = [];
        if (!isArchived) {
          const editBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", textContent: "Edit" });
          editBtn.addEventListener("click", () => openUserForm(u));
          btns.push(editBtn);

          if (u.id !== state.user.id) {
            const archBtn = el("button", { type: "button", className: "btn btn-danger btn-sm", textContent: "Remove access" });
            archBtn.addEventListener("click", () => {
              confirmAction(
                "Remove Team Access",
                `Archive ${u.name} (${u.email})? They will no longer be able to sign in, and you can restore them later.`,
                async () => {
                  await apiFetch(`/api/users/${u.id}`, { method: "DELETE" });
                  showToast(`Archived ${u.name}.`, "success");
                  loadUsers();
                }
              );
            });
            btns.push(archBtn);
          }
        } else {
          const restBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", textContent: "Restore" });
          restBtn.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/users/${u.id}/restore`, { method: "POST" });
              showToast(`Restored ${u.name}.`, "success");
              loadUsers();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
          btns.push(restBtn);
        }

        tbody.appendChild(
          el("tr", {}, [
            el("th", { scope: "row", textContent: u.name }),
            el("td", { dataset: { label: "Email" }, textContent: u.email }),
            el("td", { dataset: { label: "Phone" }, textContent: u.phone || "—" }),
            el("td", { dataset: { label: "Branch" }, textContent: u.branch }),
            el("td", { dataset: { label: "Role" }, textContent: u.role }),
            el("td", { dataset: { label: "Status" } }, [statusChip]),
            el("td", { dataset: { label: "Actions" } }, [
              el("div", { style: "display:flex;gap:0.4rem;flex-wrap:wrap;" }, btns),
            ]),
          ])
        );
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  usersShowArchived.addEventListener("change", loadUsers);

  function openUserForm(existing = null) {
    state.editingUserId = existing ? existing.id : null;
    document.getElementById("user-form-error").hidden = true;
    document.getElementById("user-dialog-title").textContent = existing ? `Edit ${existing.name}` : "Add Team Member";
    document.getElementById("uf-name").value = existing ? existing.name : "";
    document.getElementById("uf-email").value = existing ? existing.email : "";
    document.getElementById("uf-phone").value = existing ? existing.phone || "" : "";
    document.getElementById("uf-branch").value = existing ? existing.branch : "Pune";
    document.getElementById("uf-role").value = existing ? existing.role : "operator";
    document.getElementById("uf-active").checked = existing ? Boolean(existing.is_active) : true;
    document.getElementById("uf-password").value = "";
    document.getElementById("uf-password-label").textContent = existing
      ? "Reset password (leave blank to keep current)"
      : "Initial password (8+ characters) *";
    openDialog("user-dialog");
  }

  document.getElementById("add-user-btn").addEventListener("click", () => openUserForm(null));

  userForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("user-form-error");
    errEl.hidden = true;
    const body = {
      name: document.getElementById("uf-name").value.trim(),
      email: document.getElementById("uf-email").value.trim(),
      phone: document.getElementById("uf-phone").value.trim(),
      branch: document.getElementById("uf-branch").value.trim(),
      role: document.getElementById("uf-role").value,
      is_active: document.getElementById("uf-active").checked,
      password: document.getElementById("uf-password").value,
    };
    const url = state.editingUserId ? `/api/users/${state.editingUserId}` : "/api/users";
    const method = state.editingUserId ? "PUT" : "POST";
    try {
      await apiFetch(url, { method, json: body });
      closeDialog("user-dialog");
      showToast(state.editingUserId ? "Team member updated." : "Team member added.", "success");
      loadUsers();
    } catch (err) {
      const detail = err.fields && Object.keys(err.fields).length ? Object.values(err.fields).join(" ") : err.message;
      errEl.textContent = detail;
      errEl.hidden = false;
    }
  });

  // ---------- Settings & Pickup Addresses ----------

  async function loadSettings() {
    try {
      const data = await apiFetch("/api/settings");
      state.settings = data.settings;
      state.pickupAddresses = data.pickup_addresses || [];

      const s = data.settings;
      document.getElementById("set-workspace-name").value = s.workspace_name;
      document.getElementById("set-support-email").value = s.support_email;
      document.getElementById("set-support-phone").value = s.support_phone;
      document.getElementById("set-support-address").value = s.support_address;
      document.getElementById("set-default-branch").value = s.default_branch;
      document.getElementById("set-default-mode").value = s.default_mode;
      document.getElementById("set-default-service").value = s.default_service;
      document.getElementById("set-awb-copies").value = s.awb_print_copies;

      const canEditSettings = isAdmin();
      document.getElementById("save-settings-btn").hidden = !canEditSettings;
      document.getElementById("settings-form").querySelectorAll("input,select,textarea").forEach((ctrl) => {
        ctrl.disabled = !canEditSettings;
      });
      document.getElementById("add-pickup-btn").hidden = !isOperatorOrAdmin();

      renderPickupAddresses();
      renderGdriveSettings(data.gdrive || null);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function formatStorageSize(bytes) {
    const n = Number(bytes);
    if (!Number.isFinite(n) || n <= 0) return "";
    const tb = 1024 ** 4;
    const gb = 1024 ** 3;
    const mb = 1024 ** 2;
    if (n >= tb) return `${(n / tb).toFixed(2)} TB`;
    if (n >= gb) return `${(n / gb).toFixed(1)} GB`;
    return `${(n / mb).toFixed(1)} MB`;
  }

  async function loadGdriveBackupsList() {
    const wrap = document.getElementById("gd-backups-wrap");
    const list = document.getElementById("gd-backups-list");
    if (!wrap || !list || !isAdmin()) return;
    try {
      const data = await apiFetch("/api/settings/gdrive/backups");
      const rows = data.backups || [];
      wrap.hidden = false;
      list.innerHTML = "";
      if (!rows.length) {
        list.appendChild(
          el("div", {
            className: "field-hint",
            textContent: "No receipts backed up to Google Drive yet. Upload or sync existing receipts above.",
          })
        );
        return;
      }
      rows.forEach((b) => {
        const sizeTxt = b.size_bytes ? `${Math.max(1, Math.round(b.size_bytes / 1024))} KB` : "";
        const statusTxt = b.status === "shipment_deleted" ? "Kept (shipment deleted)" : "Active";
        const rowEl = el("div", { className: "detail-inv-row" }, [
          el("div", {}, [
            el("strong", { className: "awb-mono", textContent: b.awb }),
            document.createTextNode(` · ${b.original_name}`),
            el("div", {
              className: "field-hint",
              textContent: [sizeTxt, statusTxt, formatDateTime(b.created_at)].filter(Boolean).join(" · "),
            }),
          ]),
          el("a", {
            href: b.drive_web_link || "https://drive.google.com",
            target: "_blank",
            rel: "noopener noreferrer",
            className: "btn btn-secondary btn-sm",
            textContent: "Open in Drive ↗",
          }),
        ]);
        list.appendChild(rowEl);
      });
    } catch (_err) {
      wrap.hidden = true;
    }
  }

  function renderGdriveSettings(gd) {
    const panel = document.getElementById("gdrive-settings-panel");
    if (!panel) return;
    const canAdmin = isAdmin();
    panel.hidden = !canAdmin;
    if (!canAdmin || !gd) return;

    const badge = document.getElementById("gd-status-badge");
    const summaryBox = document.getElementById("gd-summary-box");
    const setupNote = document.getElementById("gd-setup-note");
    const connectBtn = document.getElementById("gd-connect-btn");
    const openFolderBtn = document.getElementById("gd-open-folder-btn");
    const syncBtn = document.getElementById("gd-sync-btn");
    const disconnectBtn = document.getElementById("gd-disconnect-btn");
    const fb = document.getElementById("gd-feedback");

    const params = new URLSearchParams(window.location.search);
    if (params.get("gdrive") === "connected") {
      fb.className = "alert alert-success";
      fb.textContent = "Google Drive linked! New receipts now save straight to your Google Drive backup folder.";
      fb.hidden = false;
      history.replaceState(null, "", "/app/settings");
    } else if (params.get("gdrive_error")) {
      fb.className = "alert alert-error";
      fb.textContent = `Google Drive link error: ${params.get("gdrive_error")}`;
      fb.hidden = false;
      history.replaceState(null, "", "/app/settings");
    }

    if (gd.connected) {
      badge.className = "status-chip status-Delivered";
      badge.textContent = "Connected";
      const quotaTxt =
        gd.quota_limit_bytes
          ? ` (${formatStorageSize(gd.quota_usage_bytes)} used of ${formatStorageSize(gd.quota_limit_bytes)})`
          : "";
      summaryBox.textContent =
        `Linked account: ${gd.account_email || "Google Account"}${quotaTxt} · Folder: ${gd.folder_name || "Falcon Logistics Receipts Backup"} · ` +
        `${gd.backed_up_count || 0} receipt(s) backed up, ${gd.pending_sync_count || 0} waiting in local DB.`;
      setupNote.hidden = true;
      connectBtn.hidden = true;
      openFolderBtn.hidden = false;
      openFolderBtn.href = gd.folder_url || "https://drive.google.com";
      syncBtn.hidden = false;
      syncBtn.textContent =
        gd.pending_sync_count > 0
          ? `Sync ${gd.pending_sync_count} DB Receipt${gd.pending_sync_count === 1 ? "" : "s"} to Drive`
          : "Sync Existing DB Receipts to Drive";
      disconnectBtn.hidden = gd.source !== "settings";
      loadGdriveBackupsList();
    } else if (gd.oauth_ready) {
      badge.className = "status-chip status-Booked";
      badge.textContent = "Ready to link";
      summaryBox.textContent = `Google OAuth client is configured. Click Link Google Account below to store receipts on your 5 TB Drive (${gd.pending_sync_count || 0} existing receipt(s) ready to sync after linking).`;
      setupNote.hidden = true;
      connectBtn.hidden = false;
      openFolderBtn.hidden = true;
      syncBtn.hidden = true;
      disconnectBtn.hidden = true;
      document.getElementById("gd-backups-wrap").hidden = true;
    } else {
      badge.className = "status-chip status-In-Transit";
      badge.textContent = "Setup needed";
      summaryBox.textContent = "Receipts are currently stored inside Neon Postgres until Google Drive OAuth credentials are configured.";
      setupNote.hidden = false;
      setupNote.textContent =
        `Add GOOGLE_DRIVE_CLIENT_ID and GOOGLE_DRIVE_CLIENT_SECRET to Vercel / .env, add redirect URI "${gd.callback_url || "/api/settings/gdrive/callback"}" in Google Cloud Console, then click Link Google Account.`;
      connectBtn.hidden = true;
      openFolderBtn.hidden = true;
      syncBtn.hidden = true;
      disconnectBtn.hidden = true;
      document.getElementById("gd-backups-wrap").hidden = true;
    }
  }

  document.getElementById("gd-sync-btn")?.addEventListener("click", async () => {
    const btn = document.getElementById("gd-sync-btn");
    const fb = document.getElementById("gd-feedback");
    btn.disabled = true;
    fb.hidden = true;
    try {
      const res = await apiFetch("/api/settings/gdrive/sync", { method: "POST", json: {} });
      fb.className = "alert alert-success";
      fb.textContent = `Synced ${res.synced_count} receipt(s) to Google Drive${res.failed_count ? ` (${res.failed_count} failed)` : ""}.`;
      fb.hidden = false;
      renderGdriveSettings(res.gdrive);
    } catch (err) {
      fb.className = "alert alert-error";
      fb.textContent = err.message;
      fb.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("gd-disconnect-btn")?.addEventListener("click", () => {
    confirmAction(
      "Unlink Google Drive?",
      "Unlink your Google account from uploading new receipts? Already backed-up files remain safely on Google Drive.",
      async () => {
        const res = await apiFetch("/api/settings/gdrive/disconnect", { method: "POST", json: {} });
        showToast("Google Drive account unlinked.", "info");
        renderGdriveSettings(res.gdrive);
      }
    );
  });

  document.getElementById("gd-refresh-backups-btn")?.addEventListener("click", loadGdriveBackupsList);

  function renderPickupAddresses() {
    const list = document.getElementById("pickup-list");
    list.innerHTML = "";
    if (!state.pickupAddresses.length) {
      list.appendChild(el("div", { className: "empty-state", textContent: "No pickup addresses saved yet." }));
      return;
    }
    const canWrite = isOperatorOrAdmin();
    state.pickupAddresses.forEach((a) => {
      const card = el("div", { className: "panel", style: "background:var(--bg-surface);" });
      const head = el("div", { style: "display:flex;justify-content:space-between;align-items:center;gap:0.5rem;" }, [
        el("strong", { textContent: a.alias }),
      ]);
      if (a.is_default) {
        head.appendChild(el("span", { className: "status-chip status-Booked", textContent: "Default" }));
      }
      card.appendChild(head);
      card.appendChild(
        el("p", {
          style: "margin:0.35rem 0 0;font-size:0.9rem;color:var(--ink-secondary);",
          textContent: `${a.address}, ${a.city}, ${a.state} ${a.pincode}, ${a.country}`,
        })
      );
      if (canWrite) {
        const editBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", textContent: "Edit" });
        editBtn.addEventListener("click", () => openPickupForm(a));
        const delBtn = el("button", { type: "button", className: "btn btn-danger btn-sm", textContent: "Delete" });
        delBtn.addEventListener("click", () => {
          confirmAction("Delete Pickup Address", `Delete "${a.alias}"?`, async () => {
            await apiFetch(`/api/pickup-addresses/${a.id}`, { method: "DELETE" });
            showToast("Pickup address deleted.", "success");
            loadSettings();
          });
        });
        card.appendChild(el("div", { style: "margin-top:0.65rem;display:flex;gap:0.5rem;" }, [editBtn, delBtn]));
      }
      list.appendChild(card);
    });
  }

  document.getElementById("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fb = document.getElementById("settings-feedback");
    fb.hidden = true;
    try {
      const res = await apiFetch("/api/settings", {
        method: "PUT",
        json: {
          workspace_name: document.getElementById("set-workspace-name").value.trim(),
          support_email: document.getElementById("set-support-email").value.trim(),
          support_phone: document.getElementById("set-support-phone").value.trim(),
          support_address: document.getElementById("set-support-address").value.trim(),
          default_branch: document.getElementById("set-default-branch").value.trim(),
          default_mode: document.getElementById("set-default-mode").value,
          default_service: document.getElementById("set-default-service").value,
          awb_print_copies: Number(document.getElementById("set-awb-copies").value),
          hero_bg_opacity: state.settings && state.settings.hero_bg_opacity != null ? Number(state.settings.hero_bg_opacity) : 24,
        },
      });
      state.settings = res.settings;
      fb.className = "alert alert-success";
      fb.textContent = "Workspace settings saved.";
      fb.hidden = false;
    } catch (err) {
      const detail = err.fields && Object.keys(err.fields).length ? Object.values(err.fields).join(" ") : err.message;
      fb.className = "alert alert-error";
      fb.textContent = detail;
      fb.hidden = false;
    }
  });

  // ---------- Home Page Settings (Hero Background, Opacity & Slider Images) ----------

  function updateHomepageBgPreview(opacityVal, imageUrl = null) {
    const clamped = Math.max(0, Math.min(100, Number.isFinite(Number(opacityVal)) ? Math.round(Number(opacityVal)) : 24));
    const input = document.getElementById("hp-bg-opacity");
    const badge = document.getElementById("hp-bg-opacity-value");
    const previewImg = document.getElementById("hp-bg-preview-img");
    if (input) input.value = String(clamped);
    if (badge) badge.textContent = `${clamped}%`;
    if (previewImg) {
      previewImg.style.opacity = String(clamped / 100);
      if (imageUrl) previewImg.src = imageUrl;
    }
  }

  document.getElementById("hp-bg-opacity").addEventListener("input", (e) => {
    updateHomepageBgPreview(e.target.value);
  });

  document.getElementById("hp-bg-file").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    const status = document.getElementById("hp-bg-file-status");
    if (!file) return;
    if (status) status.textContent = `Selected: ${file.name} (click Save to publish)`;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        updateHomepageBgPreview(document.getElementById("hp-bg-opacity").value, reader.result);
      }
    };
    reader.readAsDataURL(file);
  });

  function applyHomepagePayloadToUi(data) {
    state.homepage = data;
    updateHomepageBgPreview(data.hero_bg_opacity, data.hero_bg_url);
    document.getElementById("hp-bg-reset-btn").hidden = !data.hero_bg_is_custom;
    document.getElementById("hp-bg-file").value = "";
    document.getElementById("hp-bg-file-status").textContent = data.hero_bg_is_custom
      ? "Using custom uploaded background image."
      : "Currently using default Falcon fleet backdrop.";
  }

  async function loadHomepageSettings() {
    if (!isAdmin()) return;
    try {
      const data = await apiFetch("/api/homepage-settings");
      applyHomepagePayloadToUi(data);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("hp-bg-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fb = document.getElementById("hp-bg-feedback");
    const saveBtn = document.getElementById("hp-bg-save-btn");
    fb.hidden = true;
    saveBtn.disabled = true;
    try {
      const fd = new FormData();
      fd.append("hero_bg_opacity", String(Number(document.getElementById("hp-bg-opacity").value)));
      const fileInput = document.getElementById("hp-bg-file");
      if (fileInput.files && fileInput.files[0]) {
        fd.append("background_image", fileInput.files[0]);
      }
      const updated = await apiFetch("/api/homepage-settings/background", { method: "POST", body: fd });
      applyHomepagePayloadToUi(updated);
      if (state.settings) state.settings.hero_bg_opacity = updated.hero_bg_opacity;
      fb.className = "alert alert-success";
      fb.textContent = "Home page background and opacity updated.";
      fb.hidden = false;
    } catch (err) {
      fb.className = "alert alert-error";
      fb.textContent = err.message;
      fb.hidden = false;
    } finally {
      saveBtn.disabled = false;
    }
  });

  document.getElementById("hp-bg-reset-btn").addEventListener("click", async () => {
    const fb = document.getElementById("hp-bg-feedback");
    const resetBtn = document.getElementById("hp-bg-reset-btn");
    fb.hidden = true;
    resetBtn.disabled = true;
    try {
      const fd = new FormData();
      fd.append("hero_bg_opacity", String(Number(document.getElementById("hp-bg-opacity").value)));
      fd.append("reset_image", "true");
      const updated = await apiFetch("/api/homepage-settings/background", { method: "POST", body: fd });
      applyHomepagePayloadToUi(updated);
      showToast("Hero background image restored to default.", "success");
    } catch (err) {
      fb.className = "alert alert-error";
      fb.textContent = err.message;
      fb.hidden = false;
    } finally {
      resetBtn.disabled = false;
    }
  });

  function openPickupForm(existing = null) {
    state.editingPickupId = existing ? existing.id : null;
    document.getElementById("pickup-form-error").hidden = true;
    document.getElementById("pickup-dialog-title").textContent = existing ? "Edit Pickup Address" : "Add Pickup Address";
    document.getElementById("pf-alias").value = existing ? existing.alias : "";
    document.getElementById("pf-address").value = existing ? existing.address : "";
    document.getElementById("pf-city").value = existing ? existing.city : "";
    document.getElementById("pf-state").value = existing ? existing.state : "";
    document.getElementById("pf-pincode").value = existing ? existing.pincode : "";
    document.getElementById("pf-country").value = existing ? existing.country : "India";
    document.getElementById("pf-default").checked = existing ? Boolean(existing.is_default) : false;
    openDialog("pickup-dialog");
  }

  document.getElementById("add-pickup-btn").addEventListener("click", () => openPickupForm(null));

  document.getElementById("pickup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("pickup-form-error");
    errEl.hidden = true;
    const body = {
      alias: document.getElementById("pf-alias").value.trim(),
      address: document.getElementById("pf-address").value.trim(),
      city: document.getElementById("pf-city").value.trim(),
      state: document.getElementById("pf-state").value.trim(),
      pincode: document.getElementById("pf-pincode").value.trim(),
      country: document.getElementById("pf-country").value.trim(),
      is_default: document.getElementById("pf-default").checked,
    };
    const url = state.editingPickupId ? `/api/pickup-addresses/${state.editingPickupId}` : "/api/pickup-addresses";
    const method = state.editingPickupId ? "PUT" : "POST";
    try {
      await apiFetch(url, { method, json: body });
      closeDialog("pickup-dialog");
      showToast("Pickup address saved.", "success");
      loadSettings();
    } catch (err) {
      const detail = err.fields && Object.keys(err.fields).length ? Object.values(err.fields).join(" ") : err.message;
      errEl.textContent = detail;
      errEl.hidden = false;
    }
  });

  // ---------- Confirmation Dialog & Refresh ----------

  function confirmAction(title, msg, onConfirm) {
    document.getElementById("confirm-dialog-title").textContent = title;
    document.getElementById("confirm-dialog-msg").textContent = msg;
    state.confirmCallback = onConfirm;
    openDialog("confirm-dialog");
  }

  document.getElementById("confirm-dialog-ok").addEventListener("click", async () => {
    const fn = state.confirmCallback;
    state.confirmCallback = null;
    closeDialog("confirm-dialog");
    if (fn) {
      try {
        await fn();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  function refreshActiveViews() {
    if (state.activeSection === "overview") loadOverview();
    else if (state.activeSection === "shipments") loadShipments();
  }

  initSession();
});
