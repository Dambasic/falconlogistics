"use strict";

document.addEventListener("DOMContentLoaded", () => {
  // Mobile navigation drawer toggle
  const toggleBtn = document.getElementById("public-nav-toggle");
  const menu = document.getElementById("public-nav-menu");
  if (toggleBtn && menu) {
    toggleBtn.addEventListener("click", () => {
      const isOpen = menu.classList.toggle("is-open");
      toggleBtn.setAttribute("aria-expanded", String(isOpen));
    });

    menu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        menu.classList.remove("is-open");
        toggleBtn.setAttribute("aria-expanded", "false");
      });
    });
  }

  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Interactive Company Journey milestone selector & detail updater
  const timeline = document.getElementById("journey-timeline");
  if (timeline) {
    const cards = Array.from(timeline.querySelectorAll(".journey-card"));
    const panel = document.getElementById("journey-detail-panel");
    const jdYear = document.getElementById("jd-year");
    const jdPhase = document.getElementById("jd-phase");
    const jdSummary = document.getElementById("jd-summary");
    const jdOffices = document.getElementById("jd-offices");
    const jdCustomers = document.getElementById("jd-customers");
    const jdLoad = document.getElementById("jd-load");

    const activateCard = (target) => {
      cards.forEach((card) => {
        const selected = card === target;
        card.classList.toggle("is-active", selected);
        card.setAttribute("aria-selected", String(selected));
      });
      if (panel && jdYear && jdPhase && jdSummary && jdOffices && jdCustomers && jdLoad) {
        panel.classList.remove("is-updating");
        void panel.offsetWidth;
        panel.classList.add("is-updating");
        jdYear.textContent = target.dataset.year || "";
        jdPhase.textContent = target.dataset.phase || "";
        jdSummary.textContent = target.dataset.summary || "";
        jdOffices.textContent = target.dataset.offices || "";
        jdCustomers.textContent = target.dataset.customers || "";
        jdLoad.textContent = target.dataset.load || "";
      }
    };

    cards.forEach((card, index) => {
      card.addEventListener("click", () => activateCard(card));
      card.addEventListener("keydown", (event) => {
        if (event.key === "ArrowRight") {
          event.preventDefault();
          const next = cards[(index + 1) % cards.length];
          activateCard(next);
          next.focus();
        } else if (event.key === "ArrowLeft") {
          event.preventDefault();
          const prev = cards[(index - 1 + cards.length) % cards.length];
          activateCard(prev);
          prev.focus();
        }
      });
    });
  }

  // Subtle progressive scroll-reveal animations
  const revealNodes = Array.from(document.querySelectorAll("[data-reveal]"));
  if (revealNodes.length && "IntersectionObserver" in window && !reducedMotion) {
    document.documentElement.classList.add("has-reveal");
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -30px 0px" }
    );
    revealNodes.forEach((el) => observer.observe(el));
  } else {
    revealNodes.forEach((el) => el.classList.add("is-visible"));
  }
});
