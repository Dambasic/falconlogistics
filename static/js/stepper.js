"use strict";

(function () {
  const STAGES = [
    { key: "Booked", label: "Booked" },
    { key: "Picked Up", label: "Picked Up" },
    { key: "In Transit", label: "In Transit" },
    { key: "Out for Delivery", label: "Out for Delivery" },
    { key: "Delivered", label: "Delivered" },
  ];

  function formatShortTime(iso) {
    if (!iso) return "";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return "";
    return dt.toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function makeSvgEl(tag, attrs = {}, children = []) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    });
    children.forEach((c) => {
      if (c) node.appendChild(c);
    });
    return node;
  }

  function buildCargoVehicleSvg(isDelivered, isAlert) {
    const boxColor = isDelivered ? "#177245" : isAlert ? "#b42318" : "#383080";
    const cabColor = isDelivered ? "#249c62" : isAlert ? "#e04f44" : "#FB9662";
    return makeSvgEl(
      "svg",
      {
        class: "journey-vehicle-svg",
        viewBox: "0 0 54 28",
        width: "46",
        height: "24",
        fill: "none",
        "aria-hidden": "true",
      },
      [
        makeSvgEl("line", {
          x1: "1",
          y1: "11",
          x2: "6",
          y2: "11",
          stroke: cabColor,
          "stroke-width": "1.8",
          "stroke-linecap": "round",
          class: "journey-speed-line",
        }),
        makeSvgEl("line", {
          x1: "3",
          y1: "16",
          x2: "7",
          y2: "16",
          stroke: boxColor,
          "stroke-width": "1.6",
          "stroke-linecap": "round",
          class: "journey-speed-line is-delayed",
        }),
        // Cargo trailer box
        makeSvgEl("rect", {
          x: "9",
          y: "4",
          width: "26",
          height: "16",
          rx: "2.5",
          fill: boxColor,
        }),
        // Accent stripe on cargo container
        makeSvgEl("rect", {
          x: "9",
          y: "14.5",
          width: "26",
          height: "2.4",
          fill: cabColor,
          opacity: "0.9",
        }),
        // Express F mark on cargo trailer
        makeSvgEl("path", {
          d: "M15 8.2h6v1.6h-4.1v1.4h3.5v1.5h-3.5v1.3H15V8.2z",
          fill: "#ffffff",
          opacity: "0.95",
        }),
        // Truck cab
        makeSvgEl("path", {
          d: "M35.5 8h7.2c1.1 0 2 .6 2.6 1.5l3.1 4.6c.4.6.6 1.3.6 2v3.9H35.5V8z",
          fill: cabColor,
        }),
        // Windshield
        makeSvgEl("path", {
          d: "M38 9.8h4.1c.6 0 1.2.3 1.5.8l2.1 3.1H38V9.8z",
          fill: "#eef2ff",
        }),
        // Chassis bar
        makeSvgEl("rect", { x: "9", y: "19", width: "40.5", height: "2.2", rx: "1", fill: "#231f4d" }),
        // Wheels
        makeSvgEl("circle", { cx: "17.5", cy: "22.5", r: "3.4", fill: "#1f2433", stroke: "#ffffff", "stroke-width": "1.2" }),
        makeSvgEl("circle", { cx: "17.5", cy: "22.5", r: "1.2", fill: "#cbd5e1" }),
        makeSvgEl("circle", { cx: "42", cy: "22.5", r: "3.4", fill: "#1f2433", stroke: "#ffffff", "stroke-width": "1.2" }),
        makeSvgEl("circle", { cx: "42", cy: "22.5", r: "1.2", fill: "#cbd5e1" }),
      ]
    );
  }

  function makeEl(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === "className") node.className = v;
      else if (k === "textContent") node.textContent = v;
      else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    });
    children.forEach((c) => {
      if (typeof c === "string") node.appendChild(document.createTextNode(c));
      else if (c) node.appendChild(c);
    });
    return node;
  }

  window.renderFalconJourney = function renderFalconJourney(container, status, events) {
    if (!container) return;
    container.innerHTML = "";

    const eventTimes = {};
    (events || []).forEach((ev) => {
      if (ev && ev.status && ev.event_at) {
        eventTimes[ev.status] = ev.event_at;
      }
    });

    const isAlert = status === "Exception" || status === "RTO";
    const isDelivered = status === "Delivered";
    let activeIdx = STAGES.findIndex((s) => s.key === status);
    if (activeIdx === -1) {
      activeIdx = 0;
      for (let i = (events || []).length - 1; i >= 0; i--) {
        const found = STAGES.findIndex((s) => s.key === events[i].status);
        if (found !== -1) {
          activeIdx = found;
          break;
        }
      }
    }

    const stageNumber = activeIdx + 1;
    const pillText = isAlert
      ? `Stage ${stageNumber} of 5 · ${status}`
      : isDelivered
      ? "Stage 5 of 5 · Delivered"
      : `Stage ${stageNumber} of 5 · ${STAGES[activeIdx].label}`;

    const pillClass =
      "journey-stage-pill" + (isDelivered ? " is-delivered" : isAlert ? " is-alert" : "");

    const header = makeEl("div", { className: "journey-header" }, [
      makeEl("div", {}, [
        makeEl("strong", { textContent: "5-Step Delivery Journey", style: "font-size:1rem;" }),
        makeEl("div", {
          style: "font-size:0.84rem;color:var(--ink-muted);",
          textContent: isAlert
            ? `Shipment currently flagged as ${status} after stage ${stageNumber}.`
            : isDelivered
            ? "All 5 delivery stages completed."
            : `Your package is at stage ${stageNumber} of 5.`,
        }),
      ]),
      makeEl("span", { className: pillClass, textContent: pillText }),
    ]);

    const fillClass =
      "journey-track-fill" + (isDelivered ? " is-delivered" : isAlert ? " is-alert" : "");
    const fillBar = makeEl("div", { className: fillClass });
    const trackBg = makeEl("div", { className: "journey-track-bg", "aria-hidden": "true" }, [fillBar]);

    const vehicleClass =
      "journey-vehicle" +
      (isDelivered ? " is-delivered" : isAlert ? " is-alert" : " is-moving");
    const vehicle = makeEl("div", { className: vehicleClass }, [
      buildCargoVehicleSvg(isDelivered, isAlert),
    ]);
    const vehicleLane = makeEl("div", { className: "journey-vehicle-lane", "aria-hidden": "true" }, [
      vehicle,
    ]);

    const list = makeEl("ol", {
      className: "journey-stepper",
      "aria-label": "5-step shipment progress",
    });

    STAGES.forEach((stage, idx) => {
      const completed = isDelivered ? true : idx < activeIdx;
      const isCurrent = !isDelivered && idx === activeIdx;

      let stepClass = "journey-step ";
      if (isDelivered) stepClass += idx === 4 ? "is-delivered" : "is-completed";
      else if (completed) stepClass += "is-completed";
      else if (isCurrent) stepClass += isAlert ? "is-exception" : "is-current";
      else stepClass += "is-pending";

      const nodeText = completed || isDelivered ? "✓" : isCurrent && isAlert ? "!" : String(idx + 1);
      const recorded = formatShortTime(eventTimes[stage.key]);
      let subText = "Pending";
      if (isCurrent) {
        const alertTime = formatShortTime(eventTimes[status]);
        subText = isAlert
          ? `${status}${alertTime ? ` · ${alertTime}` : ""}`
          : recorded || "Current stage";
      } else if (completed || isDelivered) {
        subText = recorded || "Completed";
      }

      const li = makeEl("li", { className: stepClass }, [
        makeEl("div", { className: "journey-node", "aria-hidden": "true", textContent: nodeText }),
        makeEl("div", {}, [
          makeEl("div", { className: "journey-step-title", textContent: stage.label }),
          makeEl("div", { className: "journey-step-sub", textContent: subText }),
        ]),
      ]);
      if (isCurrent || (isDelivered && idx === 4)) {
        li.setAttribute("aria-current", "step");
      }
      list.appendChild(li);
    });

    const wrap = makeEl("div", { className: "journey-stepper-wrap" }, [trackBg, list]);
    container.append(header, vehicleLane, wrap);

    const targetPct = Math.round((activeIdx / (STAGES.length - 1)) * 100);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        fillBar.style.inlineSize = `${targetPct}%`;
        vehicle.style.insetInlineStart = `${targetPct}%`;
      });
    });
  };
})();
