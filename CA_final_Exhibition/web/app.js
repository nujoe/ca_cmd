document.addEventListener("DOMContentLoaded", () => {
  const container = document.getElementById("receipt-rows-container");
  const renderedEventIds = new Set();

  function isTdRow(rowData) {
    return Boolean(
      rowData &&
      (rowData.source?.system === "/project1/glyph_grid_system" ||
        String(rowData.event_id || "").startsWith("glyph-row-")) &&
      Array.isArray(rowData.elements) &&
      rowData.elements.length === 3 &&
      rowData.elements.every(
        el => el.type === "glyph" && el.mask_grid === 36 && Array.isArray(el.mask) && el.mask.length
      )
    );
  }

  function renderGlyphBitmap(el, cell) {
    const mask = Array.isArray(el.mask) ? el.mask : [];
    if (!mask.length) {
      return;
    }

    const width = Math.max(...mask.map(line => String(line).length), 36);
    const height = mask.length;
    const bitmap = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    bitmap.classList.add("glyph-bitmap");
    bitmap.setAttribute("viewBox", `0 0 ${width} ${height}`);
    bitmap.setAttribute("preserveAspectRatio", "none");
    bitmap.setAttribute("shape-rendering", "crispEdges");
    bitmap.setAttribute("aria-hidden", "true");

    mask.forEach((line, y) => {
      [...String(line)].forEach((pixel, x) => {
        if (pixel !== "1") {
          return;
        }
        const module = document.createElementNS("http://www.w3.org/2000/svg", "rect");
        module.setAttribute("x", String(x));
        module.setAttribute("y", String(y));
        module.setAttribute("width", "1");
        module.setAttribute("height", "1");
        module.setAttribute("fill", "#000000");
        bitmap.appendChild(module);
      });
    });
    cell.appendChild(bitmap);
  }

  function createGlyphCell(el) {
    const cell = document.createElement("div");
    cell.className = "glyph-cell";
    cell.setAttribute("data-type", el.type);

    if (el.type === "glyph") {
      renderGlyphBitmap(el, cell);
    } else if (el.type === "text") {
      const textSpan = document.createElement("span");
      textSpan.className = "cell-value";
      textSpan.textContent = el.value;
      cell.appendChild(textSpan);
    } else if (el.type === "bar") {
      const pct = Math.min(Math.max(parseFloat(el.value) * 100, 0), 100);
      const barContainer = document.createElement("div");
      barContainer.className = "bar-container";
      const barFill = document.createElement("div");
      barFill.className = "bar-fill";
      barFill.style.width = `${pct}%`;
      barContainer.appendChild(barFill);

      const valSpan = document.createElement("span");
      valSpan.style.fontFamily = "monospace";
      valSpan.style.fontSize = "10px";
      valSpan.style.marginTop = "4px";
      valSpan.textContent = `${pct.toFixed(0)}%`;

      cell.appendChild(barContainer);
      cell.appendChild(valSpan);
    } else if (el.type === "marker") {
      const markerSpan = document.createElement("span");
      markerSpan.className = "cell-value";
      markerSpan.textContent = `[${el.value}]`;
      cell.appendChild(markerSpan);
    } else {
      const fallback = document.createElement("span");
      fallback.className = "cell-value";
      fallback.textContent = String(el.value || "");
      cell.appendChild(fallback);
    }

    return cell;
  }

  function renderReceiptRow(rowData, isLive = false) {
    if (!isTdRow(rowData) || renderedEventIds.has(rowData.event_id)) {
      return;
    }

    renderedEventIds.add(rowData.event_id);

    const rowElem = document.createElement("div");
    rowElem.className = "receipt-row";
    if (isLive) {
      rowElem.classList.add("new-entry");
    }

    rowElem.setAttribute("data-event-id", rowData.event_id);
    rowElem.setAttribute("data-web-row-index", rowData.web_row_index);

    if (Array.isArray(rowData.elements)) {
      rowData.elements.forEach(el => {
        rowElem.appendChild(createGlyphCell(el));
      });
    }

    // Insert at top of container (just below active slot frame) for incremental print feel
    if (isLive) {
      container.insertBefore(rowElem, container.firstChild);
    } else {
      // Historical initial load: append in order
      container.appendChild(rowElem);
    }
  }

  // 1. Initial REST Load
  async function loadInitialRows() {
    try {
      const res = await fetch("/api/receipt-rows");
      if (res.ok) {
        const rows = await res.json();
        if (Array.isArray(rows)) {
          rows.forEach(row => renderReceiptRow(row, false));
        }
      }
    } catch (err) {
      console.error("Failed to load initial rows:", err);
    }
  }

  // 2. Setup Real-time SSE Stream
  function initSSE() {
    const eventSource = new EventSource("/api/stream");

    eventSource.addEventListener("receipt_row", (e) => {
      try {
        const rowData = JSON.parse(e.data);
        renderReceiptRow(rowData, true);
      } catch (err) {
        console.error("Failed to parse SSE row data:", err);
      }
    });

    eventSource.onerror = () => {
      eventSource.close();
      setTimeout(initSSE, 3000);
    };
  }

  loadInitialRows().then(() => {
    initSSE();
  });
});
