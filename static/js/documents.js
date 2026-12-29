"use strict";

(function (global) {
  // Standard ISO/IEC 15417 Code 128 symbol bar/space module widths (0..106)
  const CODE128_PATTERNS = [
    "212222","222122","222221","121223","121322","131222","122213","122312","132212","221213",
    "221312","231212","112232","122132","122231","113222","123122","123221","223211","221132",
    "221231","213212","223112","312131","311222","321122","321221","312212","322112","322211",
    "212123","212321","232121","111323","131123","131321","112313","132113","132311","211313",
    "231113","231311","112133","112331","132131","113123","113321","133121","313121","211331",
    "231131","213113","213311","213131","311123","311321","331121","312113","312311","332111",
    "314111","221411","431111","111224","111422","121124","121421","141122","141221","112214",
    "112412","122114","122411","142112","142211","241211","221114","413111","241112","134111",
    "111242","121142","121241","114212","124112","124211","411212","421112","421211","212141",
    "214121","412121","111143","111341","131141","114113","114311","411113","411311","113141",
    "114131","311141","411131","211412","211214","211232","2331112"
  ];

  function encodeCode128B(rawText) {
    const text = String(rawText || "FALCON").replace(/[^\x20-\x7e]/g, "") || "FALCON";
    const startCode = 104; // Start Code B
    const codes = [startCode];
    let checksum = startCode;
    for (let i = 0; i < text.length; i += 1) {
      const code = text.charCodeAt(i) - 32;
      codes.push(code);
      checksum += code * (i + 1);
    }
    codes.push(checksum % 103);
    codes.push(106); // Stop pattern

    const modules = [];
    codes.forEach((c) => {
      const pat = CODE128_PATTERNS[c] || CODE128_PATTERNS[0];
      for (let i = 0; i < pat.length; i += 1) {
        modules.push(Number(pat[i]));
      }
    });
    return { text, modules };
  }

  function renderCode128Svg(rawText, opts = {}) {
    const height = opts.height || 54;
    const quiet = opts.quietModules || 10;
    const { text, modules } = encodeCode128B(rawText);
    const totalBarModules = modules.reduce((a, b) => a + b, 0);
    const totalWidth = totalBarModules + quiet * 2;

    const svgNs = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNs, "svg");
    svg.setAttribute("viewBox", `0 0 ${totalWidth} ${height}`);
    svg.setAttribute("class", opts.className || "barcode-svg");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Barcode for AWB ${text}`);

    const bg = document.createElementNS(svgNs, "rect");
    bg.setAttribute("x", "0");
    bg.setAttribute("y", "0");
    bg.setAttribute("width", String(totalWidth));
    bg.setAttribute("height", String(height));
    bg.setAttribute("fill", "#FFFFFF");
    svg.appendChild(bg);

    let x = quiet;
    modules.forEach((w, idx) => {
      if (idx % 2 === 0) {
        const bar = document.createElementNS(svgNs, "rect");
        bar.setAttribute("x", String(x));
        bar.setAttribute("y", "0");
        bar.setAttribute("width", String(w));
        bar.setAttribute("height", String(height));
        bar.setAttribute("fill", "#000000");
        svg.appendChild(bar);
      }
      x += w;
    });
    return svg;
  }

  function dEl(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined) continue;
      if (k === "className") node.className = v;
      else if (k === "textContent") node.textContent = v;
      else node.setAttribute(k, String(v));
    }
    for (const ch of children) {
      if (typeof ch === "string") node.appendChild(document.createTextNode(ch));
      else if (ch) node.appendChild(ch);
    }
    return node;
  }

  function formatShortDate(isoDate) {
    if (!isoDate) return "";
    const parts = String(isoDate).slice(0, 10).split("-");
    if (parts.length !== 3) return isoDate;
    const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (Number.isNaN(d.getTime())) return isoDate;
    return d.toLocaleDateString("en-US", { month: "short", day: "2-digit", year: "numeric" });
  }

  function formatBillTDate(isoDate) {
    if (!isoDate) return "";
    const parts = String(isoDate).slice(0, 10).split("-");
    if (parts.length !== 3) return isoDate;
    const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (Number.isNaN(d.getTime())) return isoDate;
    return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "2-digit", year: "numeric" });
  }

  function formatNumberClean(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return "";
    return Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2)));
  }

  function resolveOfficeAddress(cfg) {
    const raw = cfg && cfg.support_address ? String(cfg.support_address).trim() : "";
    if (!raw || raw.includes("422/2217") || /tukaram/i.test(raw)) {
      return "Kashish Pride, Spine Road, Moshi, Pune, India - 412105";
    }
    return raw;
  }

  function buildInvoiceDocument(shipment, settings) {
    const s = shipment || {};
    const cfg = settings || {};
    const companyName = cfg.workspace_name || "Falcon Couriers";
    const supportPhone = cfg.support_phone || "+91 9028 63 7494";
    const supportAddress = resolveOfficeAddress(cfg);
    const pieces = Math.max(1, Number(s.pieces || 1));

    const shipperLines = [
      `${s.consignor_name || "—"}${s.consignor_pincode ? `, Pin- ${s.consignor_pincode}` : ""}`,
      [s.consignor_address, s.consignor_city, s.consignor_state].filter(Boolean).join(", "),
      `Mobile No.: ${s.consignor_phone || ""}`,
    ].filter(Boolean);

    const receiverCityLine = [s.receiver_pincode, s.receiver_city, s.receiver_state].filter(Boolean).join(", ");
    const receiverLines = [
      [s.receiver_name, s.receiver_address].filter(Boolean).join(", "),
      receiverCityLine,
      `Mobile No.: ${s.receiver_phone || ""}`,
    ].filter(Boolean);

    const header = dEl("div", { className: "inv-header" }, [
      dEl("div", { className: "inv-shipped-by" }, [
        dEl("span", { textContent: "Shipped" }),
        dEl("div", {}, [
          document.createTextNode("by: "),
          dEl("span", { className: "inv-brand-accent", textContent: "Falcon" }),
        ]),
      ]),
      dEl("div", { className: "inv-company-meta" }, [
        dEl("strong", { textContent: `${companyName} - ${supportPhone}` }),
        dEl("div", { textContent: supportAddress }),
        dEl("div", { className: "inv-date-line", textContent: `Invoice Date — ${formatShortDate(s.booking_date)}` }),
      ]),
    ]);

    const addressGrid = dEl("div", { className: "inv-address-grid" }, [
      dEl("div", { className: "inv-box" }, [
        dEl("div", { className: "inv-box-title", textContent: "Shipper Name:" }),
        ...shipperLines.map((line) => dEl("div", { className: "inv-box-line", textContent: line })),
      ]),
      dEl("div", { className: "inv-box" }, [
        dEl("div", { className: "inv-box-title", textContent: "Receiver Address:" }),
        ...receiverLines.map((line) => dEl("div", { className: "inv-box-line", textContent: line })),
      ]),
    ]);

    const barcodeWrap = dEl("div", { className: "inv-barcode-wrap" }, [
      renderCode128Svg(s.awb || "", { height: 54, className: "inv-barcode-svg" }),
      dEl("div", { className: "inv-awb-caption", textContent: s.awb || "" }),
    ]);

    const productLabel = s.product_name ? `${s.product_name} × ${pieces}` : `× ${pieces}`;
    const specGrid = dEl("div", { className: "inv-spec-table" }, [
      dEl("div", { className: "inv-spec-cell", textContent: `Product : ${productLabel}` }),
      dEl("div", { className: "inv-spec-cell", textContent: `Weight: ${formatNumberClean(s.actual_weight) || "0"} (kgs)` }),
      dEl("div", { className: "inv-spec-cell", textContent: `Box Qty : ${pieces}/${pieces}` }),
      dEl("div", { className: "inv-spec-cell", textContent: "Box No : 1" }),
    ]);

    return dEl("div", { className: "inv-sheet" }, [header, addressGrid, barcodeWrap, specGrid]);
  }

  function formatDMYDate(isoDate) {
    if (!isoDate) return "";
    const parts = String(isoDate).slice(0, 10).split("-");
    if (parts.length !== 3) return String(isoDate);
    return `${parts[2]}-${parts[1]}-${parts[0]}`;
  }

  function formatDecMoney(val) {
    if (val === null || val === undefined || val === "") return "";
    const n = Number(val);
    if (!Number.isFinite(n)) return "";
    return n.toFixed(2);
  }

  function buildSingleBillTCopy(shipment, settings, copyLabel, pageNum, totalPages) {
    const s = shipment || {};
    const cfg = settings || {};
    const companyName = (cfg.workspace_name || "Falcon Logistics").toUpperCase();
    const supportAddress = resolveOfficeAddress(cfg);
    const supportEmail = cfg.support_email || "contact@falconlogistic.in";
    const supportPhone = cfg.support_phone || "+91 9028 63 7494";

    const originText = (s.consignor_city || s.branch || "Pune").toUpperCase();
    const destText = (s.receiver_city || s.receiver_pincode || "—").toUpperCase();
    const dateText = formatDMYDate(s.booking_date) || "—";
    const pieces = Math.max(1, Number(s.pieces || 1));
    const pkgLabel = `${pieces} ${s.content_type === "DOX" ? "DOX" : "BOX"}`;
    const actualWtText = `${formatNumberClean(s.actual_weight) || "0"} kg`;
    const boxDims = Array.isArray(s.box_dimensions) ? s.box_dimensions : [];
    const dimText = boxDims.length
      ? boxDims
          .map((b, i) => {
            const parts = [b.length, b.width, b.height].map((v) => formatNumberClean(v) || "—");
            const cnt = b.box_count && Number(b.box_count) > 1 ? ` ×${Number(b.box_count)}` : "";
            return `B${i + 1}: ${parts.join("×")}${cnt}`;
          })
          .join(", ") + " cm"
      : s.length && s.width && s.height
      ? `${formatNumberClean(s.length)}×${formatNumberClean(s.width)}×${formatNumberClean(s.height)} cm`
      : "Not Applicable";

    const consignorAddr = [
      s.consignor_address,
      s.consignor_city,
      s.consignor_state,
      s.consignor_pincode,
    ]
      .filter(Boolean)
      .join(", ");
    const consigneeAddr = [
      s.receiver_address,
      s.receiver_city,
      s.receiver_state,
      s.receiver_pincode,
    ]
      .filter(Boolean)
      .join(", ");

    const rateNum = s.rate !== null && s.rate !== undefined && s.rate !== "" ? Number(s.rate) : null;
    const otherNum = s.other_charges ? Number(s.other_charges) : 0;
    const totalNum = rateNum !== null ? rateNum + (Number.isFinite(otherNum) ? otherNum : 0) : null;
    const freightHeadText = rateNum !== null ? formatDecMoney(rateNum) : "QUOTATION";
    const totalFreightText = totalNum !== null ? formatDecMoney(totalNum) : "TO BE BILLED";
    const riskHeading =
      s.risk_cover_type === "Client"
        ? "OWNER RISKS"
        : s.risk_cover_type === "No Risk"
        ? "NO RISK COVER"
        : "CARRIER RISKS";
    const taxPayableBy = s.booking_type === "FOD" ? "CONSIGNEE" : "CONSIGNOR";
    const basisText = (s.booking_type || "Cash").toUpperCase();
    const isPodCopy = copyLabel === "POD COPY";

    // Top letterhead with big left-corner Falcon logo + centered jurisdiction & details
    const letterhead = dEl("div", { className: "lr-letterhead" }, [
      dEl("div", { className: "lr-logo-corner" }, [
        dEl("img", { src: "/static/falcon-logo.png", alt: companyName, className: "lr-brand-logo" }),
      ]),
      dEl("div", { className: "lr-brand-center" }, [
        dEl("div", {
          className: "lr-jurisdiction",
          textContent: `SUBJECT TO ${(s.branch || "PUNE").toUpperCase()} JURISDICTION`,
        }),
        dEl("div", { className: "lr-brand-name", textContent: companyName }),
        dEl("div", {
          className: "lr-brand-tagline",
          textContent: "All Types Of Courier, Cargo, Express & Dedicated Fleet Logistics",
        }),
        dEl("div", { className: "lr-office-line", textContent: `Office : ${supportAddress}` }),
        dEl("div", {
          className: "lr-contact-line",
          textContent: `Mob.: ${supportPhone}   Email : ${supportEmail}   WEB : https://falconlogistic.in`,
        }),
      ]),
      dEl("div", { className: "lr-logo-spacer", "aria-hidden": "true" }),
    ]);

    // Upper 3-column section
    const upperLeft = dEl("div", { className: "lr-upper-left" }, [
      dEl("div", { className: "lr-truck-box" }, [
        dEl("div", { className: "lr-truck-no" }, [
          dEl("span", { className: "lr-kv-label", textContent: "TRUCK NO :" }),
          dEl("span", { className: "lr-kv-val", textContent: s.vehicle_number || "—" }),
        ]),
        dEl("div", { className: "lr-vehicle-type" }, [
          dEl("span", { className: "lr-kv-label", textContent: "Vehicle Type :" }),
          dEl("strong", { className: "lr-kv-val", textContent: s.vehicle_type || "—" }),
        ]),
      ]),
      dEl("div", { className: "lr-caution-block" }, [
        dEl("div", { className: "lr-caution-title", textContent: "CAUTION" }),
        dEl("div", {
          className: "lr-caution-copy",
          textContent:
            "The Consignment Will Not Be Delivered Routed / Re-Booked Without Consignee Bank's Written Permission. Will Be Delivered At The Destination.",
        }),
      ]),
      dEl("div", { className: "lr-cn-box" }, [
        dEl("div", { textContent: "CONSIGNMENT NOTE" }),
        dEl("div", { textContent: `LR NO : ${s.awb || "—"}` }),
      ]),
    ]);

    const lrNo = s.awb || "—";
    const trackingNo = s.tracking_number || s.awb || "—";
    const upperMid = dEl("div", { className: "lr-upper-mid" }, [
      dEl("div", { className: "lr-risk-title", textContent: riskHeading }),
      dEl("div", { className: "lr-barcode-wrap" }, [
        renderCode128Svg(s.awb || "", { height: 34, className: "lr-barcode-svg" }),
        dEl("div", { className: "lr-barcode-meta" }, [
          dEl("span", { textContent: `LR No: ${lrNo}` }),
          dEl("span", { textContent: `Tracking No: ${trackingNo}` }),
        ]),
      ]),
      dEl("div", { className: "lr-ins-heading", textContent: "INSURANCE" }),
      dEl("div", { className: "lr-insurance-box" }, [
        dEl("div", { textContent: "The Customer Has Stated That :" }),
        dEl("div", { textContent: "He Has Not Insured The Consignment OR" }),
        dEl("div", { textContent: "He Has Insured The Consignment Company" }),
        dEl("div", { className: "lr-ins-grid" }, [
          dEl("div", { className: "lr-ins-pair" }, [
            dEl("span", { textContent: "Policy No. :" }),
            dEl("span", { className: "lr-ins-rule", "aria-hidden": "true" }),
          ]),
          dEl("div", { className: "lr-ins-pair" }, [
            dEl("span", { textContent: "Date :" }),
            dEl("span", { className: "lr-ins-rule", "aria-hidden": "true" }),
          ]),
          dEl("div", { className: "lr-ins-pair" }, [
            dEl("span", { textContent: "Amount :" }),
            dEl("span", { className: "lr-ins-rule", "aria-hidden": "true" }),
          ]),
          dEl("div", { className: "lr-ins-pair" }, [
            dEl("span", { textContent: "Risk :" }),
            dEl("span", { className: "lr-ins-rule", "aria-hidden": "true" }),
          ]),
        ]),
      ]),
      dEl("div", {
        className: `lr-copy-banner${isPodCopy ? " is-pod" : ""}`,
        textContent: copyLabel,
      }),
    ]);

    const upperRight = dEl("div", { className: "lr-upper-right" }, [
      dEl("div", { className: "lr-gstin-box" }, [
        dEl("div", { textContent: "Consignor GSTIN :" }),
        dEl("div", { textContent: "Consignee GSTIN :" }),
      ]),
      dEl("div", { className: "lr-notice-box" }, [
        document.createTextNode(
          "The Consignment Covered By This Set Of Special Lorry Receipt Form Shall Be Stored At The Destination Under The Control Of The Transport Operator & Shall Be Delivered To Or To The Order Of The Consignee Bank Whose Name Is Mentioned In The Lorry Receipt. Under No Circumstances Shall It Be Delivered To Anyone Without The Written Authority From The Consignee Bank Or Its Order Endorsed On The Consignee Copy Or On Separate Letter Of Authority."
        ),
      ]),
      dEl("div", { className: "lr-meta-rows" }, [
        dEl("div", { className: "lr-meta-row" }, [
          dEl("span", { className: "lr-meta-lbl", textContent: "DATE :" }),
          dEl("div", { className: "lr-meta-val", textContent: dateText }),
        ]),
        dEl("div", { className: "lr-meta-row" }, [
          dEl("span", { className: "lr-meta-lbl", textContent: "FROM :" }),
          dEl("div", { className: "lr-meta-val", textContent: originText }),
        ]),
        dEl("div", { className: "lr-meta-row" }, [
          dEl("span", { className: "lr-meta-lbl", textContent: "TO :" }),
          dEl("div", { className: "lr-meta-val", textContent: destText }),
        ]),
      ]),
    ]);

    const upperGrid = dEl("div", { className: "lr-upper-grid" }, [upperLeft, upperMid, upperRight]);

    // Consignor & Consignee parties strip
    const partiesBlock = dEl("div", { className: "lr-parties-block" }, [
      dEl("div", { className: "lr-party-line" }, [
        dEl("strong", { textContent: `CONSIGNOR NAME & ADDRESS : ${s.consignor_name || "—"}` }),
      ]),
      dEl("div", { className: "lr-addr-sub" }, [
        document.createTextNode([consignorAddr, s.consignor_phone ? `Mob: ${s.consignor_phone}` : ""].filter(Boolean).join(" · ") || "—"),
      ]),
      dEl("div", { className: "lr-dispatch-line" }, [
        document.createTextNode(`Dispatch From : ${s.branch || originText}`),
      ]),
      dEl("div", { className: "lr-party-line" }, [
        dEl("strong", { textContent: `CONSIGNEE NAME & ADDRESS : ${s.receiver_name || "—"}` }),
      ]),
      dEl("div", { className: "lr-addr-sub" }, [
        document.createTextNode([consigneeAddr, s.receiver_phone ? `Mob: ${s.receiver_phone}` : ""].filter(Boolean).join(" · ") || "—"),
      ]),
    ]);

    // Goods, Weight, Rate & Freight Table (aligned with physical docket rows)
    const isFod = s.booking_type === "FOD";
    const codNum = s.is_cod && Number(s.cod_amount || 0) > 0 ? Number(s.cod_amount) : 0;
    const subTotalText = totalNum !== null ? formatDecMoney(totalNum) : "";
    const rateRows = [
      { label: "Courier Charges", val: freightHeadText },
      { label: "Fuel Charge", val: s.is_fuel_charge_applied ? "Appl." : "" },
      { label: "Risk Coverage Charges", val: "" },
      { label: "To pay Charges", val: otherNum > 0 && isFod ? formatDecMoney(otherNum) : "" },
      { label: "COD Charges", val: codNum > 0 ? formatDecMoney(codNum) : "" },
      { label: "ODA Charges", val: otherNum > 0 && !isFod ? formatDecMoney(otherNum) : "" },
      { label: "Sub Total", val: subTotalText, isSubtotal: true },
      { label: "CGST", val: "" },
      { label: "SGST", val: "" },
      { label: "IGST", val: "" },
      { label: "Total", val: totalFreightText, isTotal: true },
    ];

    const thead = dEl("thead", {}, [
      dEl("tr", {}, [
        dEl("th", { rowspan: "2", className: "lr-th-pkg", textContent: "No. Of Packages" }),
        dEl("th", { rowspan: "2", className: "lr-th-desc", textContent: "Description" }),
        dEl("th", { colspan: "2", className: "lr-th-wt", textContent: "Weight" }),
        dEl("th", { rowspan: "2", className: "lr-th-rate", textContent: "Rate" }),
        dEl("th", { rowspan: "2", className: "lr-th-freight", textContent: "Freight" }),
      ]),
      dEl("tr", {}, [
        dEl("th", { className: "lr-th-wt-sub", textContent: "Actual" }),
        dEl("th", { className: "lr-th-wt-sub", textContent: "Charged" }),
      ]),
    ]);

    const descCell = dEl("td", { rowspan: String(rateRows.length), className: "lr-td-desc" }, [
      dEl("div", { className: "lr-desc-inner" }, [
        dEl("div", { className: "lr-desc-main" }, [
          dEl("div", { className: "lr-desc-title", textContent: s.product_name || "CONSIGNMENT MATERIAL" }),
          dEl("div", {
            className: "lr-desc-sub",
            textContent: `${s.courier_company || "Falcon"} · ${s.shipment_mode || "Surface"} (${s.service_type || "Fasttrack"}) · Dim: ${dimText}`,
          }),
        ]),
        dEl("div", { className: "lr-desc-inv" }, [
          dEl("div", { textContent: `INVOICE NO. : ${s.invoice_no || "—"}` }),
          dEl("div", { textContent: `INVOICE DATE. : ${dateText}` }),
        ]),
      ]),
    ]);

    const tbody = dEl("tbody", {});
    rateRows.forEach((rr, idx) => {
      const tr = dEl("tr", {});
      if (idx === 0) {
        tr.appendChild(dEl("td", { rowspan: String(rateRows.length), className: "lr-td-pkg", textContent: pkgLabel }));
        tr.appendChild(descCell);
        tr.appendChild(dEl("td", { rowspan: String(rateRows.length), className: "lr-td-wt", textContent: actualWtText }));
        tr.appendChild(dEl("td", { rowspan: String(rateRows.length), className: "lr-td-wt", textContent: actualWtText }));
      }
      tr.appendChild(
        dEl("td", {
          className: `lr-td-rate-lbl${rr.isTotal ? " is-total" : ""}${rr.isSubtotal ? " is-subtotal" : ""}`,
          textContent: rr.label,
        })
      );
      tr.appendChild(
        dEl("td", {
          className: `lr-td-freight-val${rr.isTotal ? " is-total" : ""}${rr.isSubtotal ? " is-subtotal" : ""}`,
          textContent: rr.val,
        })
      );
      tbody.appendChild(tr);
    });

    const goodsTable = dEl("table", { className: "lr-goods-table" }, [thead, tbody]);

    // Bottom Strip
    const sigBlock = isPodCopy
      ? dEl("div", { className: "lr-sign-cell is-pod" }, [
          dEl("div", { className: "lr-pod-row" }, [
            dEl("strong", { textContent: "Receiver's Name :" }),
            dEl("span", { className: "lr-pod-rule", "aria-hidden": "true" }),
          ]),
          dEl("div", { className: "lr-pod-row" }, [
            dEl("strong", { textContent: "Phone :" }),
            dEl("span", { className: "lr-pod-rule", "aria-hidden": "true" }),
          ]),
          dEl("div", { className: "lr-pod-stamp-box", textContent: "Receiver's Signature & Stamp" }),
        ])
      : dEl("div", { className: "lr-sign-cell" }, [
          dEl("div", { className: "lr-seal-badge" }, [
            dEl("img", { src: "/static/falcon-logo.png", alt: "", className: "lr-seal-logo" }),
          ]),
          dEl("div", { className: "lr-sign-label", textContent: "Signature" }),
        ]);

    const footerBlock = dEl("div", { className: "lr-footer-block" }, [
      dEl("div", { className: "lr-footer-left" }, [
        dEl("div", { className: "lr-footer-row" }, [
          dEl("div", {}, [
            dEl("div", {}, [dEl("strong", { textContent: "COURIER : " }), document.createTextNode(`${s.courier_company || "Falcon"} (${s.shipment_mode || "Surface"})`)]),
            dEl("div", {}, [dEl("strong", { textContent: "GSTIN : " }), document.createTextNode("27ACGPT8526L1ZW")]),
          ]),
          dEl("div", {}, [
            dEl("div", { textContent: `CONTENT : ${s.content_type || "NDOX"}` }),
            dEl("div", { textContent: `SERVICE : ${s.service_type || "Fasttrack"}` }),
          ]),
          dEl("div", {}, [
            dEl("div", {}, [dEl("strong", { textContent: "TAX PAYABLE BY : " }), document.createTextNode(taxPayableBy)]),
            dEl("div", {}, [dEl("strong", { textContent: "E-WAY BILL NO : " }), document.createTextNode(s.eway_bill_no || "")]),
          ]),
        ]),
        dEl("div", { className: "lr-footer-row lr-footer-row-2" }, [
          dEl("div", {}, [
            dEl("strong", { textContent: "VALUE : " }),
            document.createTextNode(
              s.invoice_val !== null && s.invoice_val !== undefined && s.invoice_val !== ""
                ? `Rs. ${formatNumberClean(s.invoice_val)}`
                : "AS PER INVOICE"
            ),
          ]),
          dEl("div", {
            textContent: s.is_cod
              ? `COD Collectable : Rs. ${formatNumberClean(s.cod_amount)}`
              : "Delivery Charges Subject to Verified Weight",
          }),
          dEl("div", {}, [
            dEl("strong", { textContent: "Basis Of Booking : " }),
            document.createTextNode(basisText),
          ]),
        ]),
      ]),
      sigBlock,
    ]);

    const frame = dEl("div", { className: "lr-frame" }, [
      letterhead,
      upperGrid,
      partiesBlock,
      goodsTable,
      footerBlock,
    ]);

    const pageFoot = dEl("div", {
      className: "lr-page-foot",
      textContent: `PAGE ${pageNum} OF ${totalPages}`,
    });

    return dEl("article", { className: "bt-copy-card lr-copy-card" }, [frame, pageFoot]);
  }

  function buildBillTDocument(shipment, settings) {
    const cfg = settings || {};
    const copies = Math.max(3, Math.min(4, Number(cfg.awb_print_copies || 3)));
    const labels = ["SENDER'S COPY", "ACCOUNT'S COPY", "POD COPY", "RECEIVER'S COPY"];
    const wrap = dEl("div", { className: "bt-sheet-stack lr-sheet-stack" });

    for (let i = 0; i < copies; i += 1) {
      if (i > 0) {
        wrap.appendChild(dEl("div", { className: "bt-cut-line", "aria-hidden": "true" }));
      }
      wrap.appendChild(buildSingleBillTCopy(shipment, cfg, labels[i] || `COPY ${i + 1}`, i + 1, copies));
    }
    return wrap;
  }

  global.encodeCode128B = encodeCode128B;
  global.renderCode128Svg = renderCode128Svg;
  global.buildInvoiceDocument = buildInvoiceDocument;
  global.buildBillTDocument = buildBillTDocument;
})(window);
