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
    container.append(header, wrap);

    const targetPct = Math.round((activeIdx / (STAGES.length - 1)) * 100);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        fillBar.style.inlineSize = `${targetPct}%`;
      });
    });
  };
})();
