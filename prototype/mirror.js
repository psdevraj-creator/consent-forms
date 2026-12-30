// Renders the mirror page for one form: the printed form's own sections, headings, wording
// and tick boxes, in the paper's order, as a web form with real controls.
//
//   mirror.html?id=<form-id>
(function () {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const id = params.get("id");
  const nameEl = document.getElementById("form-name");
  const reminderEl = document.getElementById("reminder");
  const printButton = document.getElementById("print-button");
  const emailButton = document.getElementById("email-button");
  const pagesEl = document.getElementById("pages");

  let reminderShown = false;
  function remind() {
    if (reminderShown || !reminderEl) return;
    reminderShown = true;
    reminderEl.hidden = false;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function signaturePad(clearButton, fieldKey) {
    const canvas = document.createElement("canvas");
    canvas.className = "pad";
    canvas.dataset.field = fieldKey;
    const context = canvas.getContext("2d");
    const size = () => {
      const ratio = window.devicePixelRatio || 1;
      const width = canvas.clientWidth || 300;
      const height = canvas.clientHeight || 58;
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.lineWidth = 2;
      context.lineCap = "round";
      context.lineJoin = "round";
      context.strokeStyle = "#10233f";
    };
    let drawing = false;
    canvas.addEventListener("pointerdown", (event) => {
      drawing = true;
      canvas.setPointerCapture(event.pointerId);
      const rect = canvas.getBoundingClientRect();
      context.beginPath();
      context.moveTo(event.clientX - rect.left, event.clientY - rect.top);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!drawing) return;
      const rect = canvas.getBoundingClientRect();
      context.lineTo(event.clientX - rect.left, event.clientY - rect.top);
      context.stroke();
      canvas.dataset.drawn = "1";
    });
    canvas.addEventListener("pointerup", () => {
      drawing = false;
      if (canvas.dataset.drawn === "1") remind();
    });
    clearButton.addEventListener("click", () => {
      context.clearRect(0, 0, canvas.width, canvas.height);
      delete canvas.dataset.drawn;
    });
    requestAnimationFrame(size);
    window.addEventListener("resize", size);
    return canvas;
  }

  function renderField(block) {
    const wrap = el("div", "field");
    wrap.dataset.field = block.key;
    if (!block.hide_label) wrap.appendChild(el("span", "label", block.label));
    if (block.form === "signature") {
      const padWrap = el("div", "pad-wrap");
      const clear = el("button", "btn pad-clear", "Clear");
      clear.type = "button";
      const canvas = signaturePad(clear, block.key);
      padWrap.appendChild(canvas);
      padWrap.appendChild(clear);
      wrap.appendChild(padWrap);
    } else if (block.multiline) {
      const input = document.createElement("textarea");
      input.rows = 2;
      input.setAttribute("aria-label", block.label);
      input.dataset.field = block.key;
      input.addEventListener("input", remind);
      wrap.appendChild(input);
    } else {
      const input = document.createElement("input");
      input.type = "text";
      input.setAttribute("aria-label", block.label);
      input.dataset.field = block.key;
      input.addEventListener("input", remind);
      wrap.appendChild(input);
    }
    return wrap;
  }

  function renderTick(entry) {
    const label = el("label", "tick");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.dataset.boxId = entry.id;
    label.appendChild(box);
    if (Array.isArray(entry.parts)) {
      for (const part of entry.parts) {
        if (part.text) label.appendChild(el("span", "", part.text));
        if (part.blank) {
          const input = document.createElement("input");
          input.type = "text";
          input.className = "write-in inline";
          input.dataset.writeIn = entry.id + "#" + part.blank.index;
          input.setAttribute("aria-label", "please state");
          input.size = 6;
          label.appendChild(input);
        }
      }
      return label;
    }
    label.appendChild(el("span", "", entry.text));
    if (entry.write_in) {
      const input = document.createElement("input");
      input.type = "text";
      input.className = "write-in";
      input.dataset.writeIn = entry.id;
      input.setAttribute("aria-label", "please state");
      label.appendChild(input);
    }
    return label;
  }

  function renderBlock(block) {
    switch (block.kind) {
      case "heading": {
        const colon = block.text.trim().endsWith(":");
        const heading = el(colon ? "h3" : "h2", "heading", block.text);
        if (block.hint) heading.appendChild(el("span", "hint", block.hint));
        if (/^Copy accepted by patient/i.test(block.text)) {
          const fragment = document.createDocumentFragment();
          fragment.appendChild(heading);
          const row = el("div", "yesno");
          for (const option of ["yes", "no"]) {
            const label = el("label");
            const radio = document.createElement("input");
            radio.type = "radio";
            radio.name = "copy-accepted";
            radio.value = option;
            label.appendChild(radio);
            label.appendChild(document.createTextNode(option));
            row.appendChild(label);
          }
          fragment.appendChild(row);
          return fragment;
        }
        return heading;
      }
      case "para": {
        if (block.text === "Patient identifier/label") return el("p", "note", block.text);
        if (/^Patient agreement to/i.test(block.text)) return el("h1", "form-title", block.text);
        return el("p", "para", block.text);
      }
      case "note":
        return el("p", "note", block.text);
      case "instruction": {
        const row = el("div", "instruction");
        row.appendChild(el("span", "box", "✓"));
        row.appendChild(el("span", "", block.text));
        return row;
      }
      case "ticks": {
        const fragment = document.createDocumentFragment();
        for (const entry of block.items) fragment.appendChild(renderTick(entry));
        return fragment;
      }
      case "choice_row": {
        const row = el("div", "choice-row");
        for (const entry of block.items) {
          const label = el("label", "choice");
          const box = document.createElement("input");
          box.type = "checkbox";
          box.dataset.boxId = entry.id;
          label.appendChild(box);
          label.appendChild(el("span", "", entry.text));
          if (entry.write_in) {
            const input = document.createElement("input");
            input.type = "text";
            input.className = "write-in";
            input.dataset.writeIn = entry.id;
            input.setAttribute("aria-label", entry.text || "please state");
            label.appendChild(input);
          }
          row.appendChild(label);
        }
        return row;
      }
      case "matrix": {
        const table = el("table", "matrix-table");
        const thead = document.createElement("thead");
        const headRow = document.createElement("tr");
        headRow.appendChild(el("th", "matrix-corner", ""));
        for (const column of block.columns || []) {
          const th = el("th", "matrix-head", "");
          th.appendChild(el("span", "", column.label || ""));
          if (column.note) th.appendChild(el("span", "matrix-note", column.note));
          headRow.appendChild(th);
        }
        thead.appendChild(headRow);
        table.appendChild(thead);
        const tbody = document.createElement("tbody");
        for (const row of block.rows || []) {
          const tr = document.createElement("tr");
          const itemCell = el("td", "matrix-item", "");
          itemCell.appendChild(document.createTextNode(row.text || ""));
          if (row.write_in) {
            const input = document.createElement("input");
            input.type = "text";
            input.className = "write-in";
            input.dataset.writeIn = row.write_key || "";
            input.setAttribute("aria-label", row.text || "please state");
            itemCell.appendChild(input);
          }
          tr.appendChild(itemCell);
          for (const cell of row.cells || []) {
            const td = el("td", "matrix-box", "");
            if (cell && cell.id) {
              const label = el("label", "matrix-check", "");
              const box = document.createElement("input");
              box.type = "checkbox";
              box.dataset.boxId = cell.id;
              label.appendChild(box);
              td.appendChild(label);
            }
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
        }
        table.appendChild(tbody);
        return table;
      }
      case "bands": {
        const table = el("table", "matrix-table bands-table");
        const tbody = document.createElement("tbody");
        for (const group of block.groups || []) {
          const items = group.items || [];
          items.forEach((entry, index) => {
            const tr = document.createElement("tr");
            if (index === 0) {
              const band = el("td", "band-cell", "");
              band.rowSpan = items.length;
              band.appendChild(el("span", "band-label", group.label || ""));
              if (group.note) band.appendChild(el("span", "matrix-note", group.note));
              tr.appendChild(band);
            }
            const cell = el("td", "band-item", "");
            const label = el("label", "tick", "");
            const box = document.createElement("input");
            box.type = "checkbox";
            box.dataset.boxId = entry.id;
            label.appendChild(box);
            label.appendChild(el("span", "", entry.text || ""));
            cell.appendChild(label);
            tr.appendChild(cell);
            tbody.appendChild(tr);
          });
        }
        table.appendChild(tbody);
        return table;
      }
      case "field":
        return renderField(block);
      case "footer": {
        const footer = el("div", "footer");
        const columns = block.columns || [block.lines || []];
        for (const lines of columns) {
          const column = el("div", "footer-col");
          column.textContent = lines.join("\n");
          footer.appendChild(column);
        }
        return footer;
      }
      case "page_number":
        return el("p", "page-number", block.text);
      default:
        return document.createDocumentFragment();
    }
  }

  // "Tick all side effects": a state-showing toggle. Empty when none are ticked, partly
  // marked when some are, ticked when all are. Its label never changes.
  function addTickAll(section) {
    const boxes = Array.from(section.querySelectorAll('input[type="checkbox"][data-box-id]'));
    const tools = el("div", "page-tools");
    const label = el("label", "tick-all");
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    label.appendChild(toggle);
    label.appendChild(document.createTextNode(" Tick all side effects"));
    tools.appendChild(label);
    section.insertBefore(tools, section.children[1] || null);

    const sync = () => {
      const checked = boxes.filter((box) => box.checked).length;
      toggle.checked = checked === boxes.length && boxes.length > 0;
      toggle.indeterminate = checked > 0 && checked < boxes.length;
    };
    toggle.addEventListener("change", () => {
      boxes.forEach((box) => {
        box.checked = toggle.checked;
      });
      sync();
    });
    boxes.forEach((box) => box.addEventListener("change", sync));
    sync();
  }

  // Radiotherapy forms repeat Patient name / Patient unique identifier at the top of
  // later pages and ask for Patient initials on several pages. Fill those from the
  // single entry (page 1 details; the final patient confirmation initials).
  function setupRadiotherapyAutofill(data) {
    const fields = [];
    data.pages.forEach((page, pageIndex) => {
      page.blocks.forEach((block) => {
        if (block.kind === "field" && block.pos) {
          fields.push({ ...block, pageIndex });
        }
      });
    });
    const norm = (label) => (label || "").trim().toLowerCase().replace(/:$/, "");
    const inputFor = (key) =>
      pagesEl.querySelector(
        'input[data-field="' +
          (window.CSS && CSS.escape ? CSS.escape(key) : key) +
          '"], textarea[data-field="' +
          (window.CSS && CSS.escape ? CSS.escape(key) : key) +
          '"]'
      );
    const rules = [
      { label: "patient name", pick: "first", hint: "Auto-filled from page 1" },
      {
        label: "patient unique identifier",
        pick: "first",
        hint: "Auto-filled from page 1",
      },
      {
        label: "patient initials",
        pick: "last",
        hint: "Auto-filled from the final confirmation",
      },
    ];
    rules.forEach((rule) => {
      const matches = fields.filter((field) => norm(field.label) === rule.label);
      if (matches.length < 2) return;
      const master =
        rule.pick === "last" ? matches[matches.length - 1] : matches[0];
      const masterInput = inputFor(master.key);
      if (!masterInput) return;
      matches.forEach((field) => {
        if (field.key === master.key) return;
        const input = inputFor(field.key);
        if (!input || input.tagName !== "INPUT") return;
        input.readOnly = true;
        input.tabIndex = -1;
        input.placeholder = rule.hint;
        input.setAttribute("aria-label", field.label + " (" + rule.hint + ")");
        const wrap = input.closest(".field");
        if (wrap) wrap.classList.add("auto-filled");
        const sync = () => {
          input.value = masterInput.value;
        };
        masterInput.addEventListener("input", sync);
        sync();
      });
    });
  }

  async function main() {
    if (!id) throw new Error("no form id in the address");
    const response = await fetch("data/" + encodeURIComponent(id) + ".mirror.json");
    if (!response.ok) throw new Error("no mirror data for " + id);
    const data = await response.json();

    nameEl.textContent = data.name;

    data.pages.forEach((page, pageIndex) => {
      const section = el("section", "page");
      section.dataset.page = page.number;
      section.appendChild(el("p", "page-label", "Page " + page.number + " of " + data.pages.length));

      const tickCount = page.blocks.reduce(
        (total, block) => total + (block.kind === "ticks" ? block.items.length : 0),
        0
      );
      const blocksHost = el("div", "page-body");
      for (const block of page.blocks) blocksHost.appendChild(renderBlock(block));
      section.appendChild(blocksHost);

      // The side-effect page gets the "Tick all side effects" toggle above its boxes.
      if (tickCount >= 15) addTickAll(section);
      pagesEl.appendChild(section);
      void pageIndex;
    });

    if ((id || "").startsWith("rt-")) setupRadiotherapyAutofill(data);

    if (printButton) printButton.disabled = false;
    if (emailButton) emailButton.disabled = false;
    window.__data = data;
    window.__ready = true;
  }

  main().catch((error) => {
    window.__error = String(error);
    nameEl.textContent = "failed: " + error;
  });
})();
