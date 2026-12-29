"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("track-form");
  const awbInput = document.getElementById("awb-input");
  const submitBtn = document.getElementById("track-submit-btn");
  const inputErrorEl = document.getElementById("track-input-error");
  const loadingEl = document.getElementById("track-loading");
  const errorEl = document.getElementById("track-error");
  const skeletonEl = document.getElementById("track-skeleton");
  const resultEl = document.getElementById("track-result");
  let lastStatusMsg = "";

  const resAwb = document.getElementById("res-awb");
  const resStatus = document.getElementById("res-status");
  const resRoute = document.getElementById("res-route");
  const resCourier = document.getElementById("res-courier");
  const resBookingDate = document.getElementById("res-booking-date");
  const resDeliveryWrap = document.getElementById("res-delivery-wrap");
  const resDeliveryDate = document.getElementById("res-delivery-date");
  const resJourney = document.getElementById("res-journey");
  const resTimeline = document.getElementById("res-timeline");
  const resReceiptCard = document.getElementById("res-receipt-card");
  const resReceiptName = document.getElementById("res-receipt-name");
  const resReceiptImg = document.getElementById("res-receipt-img");
  const resReceiptLink = document.getElementById("res-receipt-link");

  function statusClass(status) {
    return "status-chip status-" + String(status || "").replace(/\s+/g, "-");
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

  function clearFeedback() {
    inputErrorEl.hidden = true;
    inputErrorEl.textContent = "";
    awbInput.removeAttribute("aria-invalid");
    errorEl.hidden = true;
    errorEl.textContent = "";
  }

  function renderResult(data) {
    resAwb.textContent = data.awb;
    resStatus.textContent = data.status;
    resStatus.className = statusClass(data.status);
    resRoute.textContent = `${data.origin} → ${data.destination}`;
    resCourier.textContent = `${data.courier_company} (${data.shipment_mode} · ${data.service_type})`;
    resBookingDate.textContent = data.booking_date;

    if (data.delivery_date) {
      resDeliveryWrap.hidden = false;
      resDeliveryDate.textContent = data.delivery_date;
    } else {
      resDeliveryWrap.hidden = true;
    }

    const events = Array.isArray(data.events) ? data.events : [];
    if (window.renderFalconJourney) {
      window.renderFalconJourney(resJourney, data.status, events);
    }

    resTimeline.innerHTML = "";
    const lastIdx = events.length - 1;
    events.forEach((ev, idx) => {
      const li = document.createElement("li");
      li.className = "timeline-item" + (idx === lastIdx ? " is-latest" : "");

      const dot = document.createElement("span");
      dot.className = "timeline-dot";
      dot.setAttribute("aria-hidden", "true");

      const head = document.createElement("div");
      head.className = "timeline-head";

      const st = document.createElement("span");
      st.className = "timeline-status";
      st.textContent = ev.status;

      const tm = document.createElement("span");
      tm.className = "timeline-time";
      tm.textContent = formatTimestamp(ev.event_at);

      head.append(st, tm);

      const detail = document.createElement("p");
      detail.className = "timeline-detail";
      const parts = [];
      if (ev.location) parts.push(ev.location);
      if (ev.note) parts.push(ev.note);
      detail.textContent = parts.join(" — ");

      li.append(dot, head, detail);
      resTimeline.appendChild(li);
    });

    if (data.has_receipt && data.receipt_url) {
      resReceiptCard.hidden = false;
      resReceiptName.textContent = data.receipt_name || "Attached shipment receipt";
      resReceiptLink.href = data.receipt_url;
      if (data.receipt_is_image) {
        resReceiptImg.src = data.receipt_url;
        resReceiptImg.hidden = false;
      } else {
        resReceiptImg.removeAttribute("src");
        resReceiptImg.hidden = true;
      }
    } else {
      resReceiptCard.hidden = true;
      resReceiptImg.removeAttribute("src");
      resReceiptImg.hidden = true;
    }

    resultEl.hidden = false;
  }

  async function lookupAwb(rawAwb) {
    clearFeedback();
    const awb = String(rawAwb || "").trim().toUpperCase();
    if (!awb) {
      inputErrorEl.textContent = "Please enter an AWB number to track.";
      inputErrorEl.hidden = false;
      awbInput.setAttribute("aria-invalid", "true");
      awbInput.focus();
      resultEl.hidden = true;
      return;
    }

    awbInput.value = awb;
    const statusMsg = `Looking up shipment ${awb}`;
    loadingEl.textContent = statusMsg === lastStatusMsg ? `${statusMsg}\u00A0` : statusMsg;
    lastStatusMsg = statusMsg;
    if (skeletonEl) skeletonEl.hidden = false;
    submitBtn.disabled = true;
    resultEl.hidden = true;

    try {
      const resp = await fetch(`/api/public/track/${encodeURIComponent(awb)}`);
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        errorEl.textContent = payload.error || "Unable to find a shipment with that AWB.";
        errorEl.hidden = false;
        return;
      }
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set("awb", awb);
      window.history.replaceState({}, "", nextUrl);
      renderResult(payload);
    } catch (_err) {
      errorEl.textContent = "Network error while looking up shipment. Please try again.";
      errorEl.hidden = false;
    } finally {
      loadingEl.textContent = "";
      if (skeletonEl) skeletonEl.hidden = true;
      submitBtn.disabled = false;
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    lookupAwb(awbInput.value);
  });

  awbInput.addEventListener("input", () => {
    if (!inputErrorEl.hidden) {
      clearFeedback();
    }
  });

  if (awbInput.value.trim()) {
    lookupAwb(awbInput.value);
  }
});
