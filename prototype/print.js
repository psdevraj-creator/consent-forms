// Print both copies onto the REAL source PDF.
//
// The form on screen is only the front end. When "Print both copies" is pressed the
// answers are written onto the publisher's own PDF at the printed positions:
//   - a tick (the same three-point pen tick as before) inside each ticked box;
//   - typed text on the printed write-in line it belongs to;
//   - the drawn signature in the printed signature line.
// The result is one PDF with two copies: the file copy, then the same form again with the
// vertical outlined "PATIENT COPY - FOR YOUR REFERENCE" stamp down the left edge of every
// page (as the previous version had — it sits in the empty left margin, never on top).
(function () {
  "use strict";

  const id = new URLSearchParams(location.search).get("id");

  async function fetchJson(path) {
    const response = await fetch(path);
    if (!response.ok) throw new Error("missing " + path);
    return response.json();
  }

  async function buildPrintPdf() {
    const mirror = await fetchJson("data/" + encodeURIComponent(id) + ".mirror.json");
    const boxData = await fetchJson("data/" + encodeURIComponent(id) + ".json");
    const source = await (await fetch("/forms/" + encodeURIComponent(id) + ".pdf")).arrayBuffer();

    // What the clinician entered.
    const ticked = new Set();
    document.querySelectorAll('input[type="checkbox"][data-box-id]').forEach((box) => {
      if (box.checked) ticked.add(box.dataset.boxId);
    });
    const values = {};
    document.querySelectorAll('input[data-field], textarea[data-field]').forEach((input) => {
      const value = (input.value || "").trim();
      if (value) values[input.dataset.field] = value;
    });
    const writeIns = {};
    document.querySelectorAll("input.write-in[data-write-in]").forEach((input) => {
      const value = (input.value || "").trim();
      if (value) writeIns[input.dataset.writeIn] = value;
    });
    const signatures = {};
    document.querySelectorAll("canvas.pad[data-field]").forEach((canvas) => {
      if (canvas.dataset.drawn === "1") {
        // Crop to the ink itself: the pad is much wider than a signature, so scaling the
        // whole canvas would shrink the writing to a speck.
        const width = canvas.width;
        const height = canvas.height;
        const pixels = canvas.getContext("2d").getImageData(0, 0, width, height).data;
        let minX = width;
        let minY = height;
        let maxX = -1;
        let maxY = -1;
        for (let y = 0; y < height; y += 1) {
          for (let x = 0; x < width; x += 1) {
            if (pixels[(y * width + x) * 4 + 3] > 16) {
              if (x < minX) minX = x;
              if (x > maxX) maxX = x;
              if (y < minY) minY = y;
              if (y > maxY) maxY = y;
            }
          }
        }
        if (maxX >= 0) {
          const pad = Math.max(2, Math.round(Math.min(width, height) * 0.04));
          minX = Math.max(0, minX - pad);
          minY = Math.max(0, minY - pad);
          maxX = Math.min(width - 1, maxX + pad);
          maxY = Math.min(height - 1, maxY + pad);
          const crop = document.createElement("canvas");
          crop.width = maxX - minX + 1;
          crop.height = maxY - minY + 1;
          crop
            .getContext("2d")
            .drawImage(canvas, minX, minY, crop.width, crop.height, 0, 0, crop.width, crop.height);
          signatures[canvas.dataset.field] = crop.toDataURL("image/png");
        }
      }
    });

    const { PDFDocument, StandardFonts, rgb, degrees } = PDFLib;
    const ink = rgb(0.05, 0.13, 0.24);
    const black = rgb(0, 0, 0);

    function fitText(font, text, maxWidth, startSize) {
      let size = startSize;
      while (size > 6 && font.widthOfTextAtSize(text, size) > maxWidth - 4) size -= 0.5;
      return size;
    }

    async function decorate(doc, patientCopy) {
      const font = await doc.embedFont(StandardFonts.Helvetica);
      const bold = await doc.embedFont(StandardFonts.HelveticaBold);

      // 1. Ticks, drawn inside the exact printed box that was ticked.
      for (const pageInfo of boxData.pages) {
        const page = doc.getPage(pageInfo.number - 1);
        for (const box of pageInfo.boxes) {
          if (!ticked.has(box.id)) continue;
          const x = box.x;
          const y = box.y;
          page.drawLine({
            start: { x: x - 3.0, y: y - 0.6 },
            end: { x: x - 0.8, y: y - 3.2 },
            thickness: 1.1,
            color: ink,
          });
          page.drawLine({
            start: { x: x - 0.8, y: y - 3.2 },
            end: { x: x + 3.6, y: y + 3.4 },
            thickness: 1.1,
            color: ink,
          });
        }
      }

      // 2. Typed fields, signatures and write-ins, on their printed lines.
      for (const pageInfo of mirror.pages) {
        const page = doc.getPage(pageInfo.number - 1);
        for (const block of pageInfo.blocks) {
          if (block.kind === "field" && block.pos) {
            const value = values[block.key];
            if (block.form === "signature") {
              const dataUrl = signatures[block.key];
              if (dataUrl) {
                const png = await doc.embedPng(dataUrl);
                const aspect = png.width / png.height;
                // Fill the printed signature line: as tall as the line allows, up to a
                // sensible width, never squashed — the pen's own proportions are kept.
                const maxHeight = 24;
                const maxWidth = Math.min(block.pos.w * 0.95, 220);
                let height = maxHeight;
                let width = height * aspect;
                if (width > maxWidth) {
                  width = maxWidth;
                  height = width / aspect;
                }
                page.drawImage(png, {
                  x: block.pos.x + 2,
                  y: block.pos.y + 2,
                  width: width,
                  height: height,
                });
              }
            } else if (value) {
              const size = fitText(font, value, block.pos.w, 9.5);
              page.drawText(value, {
                x: block.pos.x + 2,
                y: block.pos.y + 2,
                size: size,
                font: font,
                color: ink,
              });
            }
          }
          const items = block.kind === "choice_row" || block.kind === "ticks" ? block.items : [];
          for (const item of items) {
            if (Array.isArray(item.parts)) {
              for (const part of item.parts) {
                if (!part.blank) continue;
                const value = writeIns[item.id + "#" + part.blank.index];
                if (!value) continue;
                const pos = part.blank.pos;
                const size = fitText(font, value, pos.w, 9.5);
                page.drawText(value, {
                  x: pos.x + 2,
                  y: pos.y + 2,
                  size: size,
                  font: font,
                  color: ink,
                });
              }
              continue;
            }
            if (!item.write_in || !item.pos) continue;
            const value = writeIns[item.id];
            if (!value) continue;
            const size = fitText(font, value, item.pos.w, 9.5);
            page.drawText(value, {
              x: item.pos.x + 2,
              y: item.pos.y + 2,
              size: size,
              font: font,
              color: ink,
            });
          }
          const matrixRows = block.kind === "matrix" ? block.rows || [] : [];
          for (const row of matrixRows) {
            if (!row.write_in || !row.pos) continue;
            const value = writeIns[row.write_key];
            if (!value) continue;
            const size = fitText(font, value, row.pos.w, 9.5);
            page.drawText(value, {
              x: row.pos.x + 2,
              y: row.pos.y + 2,
              size: size,
              font: font,
              color: ink,
            });
          }
        }
      }

      // 3. The patient copy: the vertical outlined stamp down the left edge, every page.
      if (patientCopy) {
        const label = "PATIENT COPY - FOR YOUR REFERENCE";
        const size = 10;
        for (const page of doc.getPages()) {
          const { height } = page.getSize();
          const boxLeft = 7;
          const boxWidth = 27;
          const textLength = bold.widthOfTextAtSize(label, size) * 1.06;
          const boxHeight = Math.min(textLength + 34, height - 140);
          const boxBottom = (height - boxHeight) / 2;
          const baselineX = boxLeft + boxWidth - 9.5;
          const baselineY = boxBottom + (boxHeight - textLength) / 2;
          page.drawRectangle({
            x: boxLeft,
            y: boxBottom,
            width: boxWidth,
            height: boxHeight,
            borderColor: black,
            borderWidth: 1.1,
          });
          page.drawText(label, {
            x: baselineX,
            y: baselineY,
            size: size,
            font: bold,
            color: black,
            rotate: degrees(90),
          });
        }
      }
    }

    const fileCopy = await PDFDocument.load(source.slice(0));
    const patientCopy = await PDFDocument.load(source.slice(0));
    await decorate(fileCopy, false);
    await decorate(patientCopy, true);

    const combined = await PDFDocument.create();
    for (const doc of [fileCopy, patientCopy]) {
      const pages = await combined.copyPages(doc, doc.getPageIndices());
      pages.forEach((page) => combined.addPage(page));
    }
    return await combined.save();
  }

  async function printBothCopies() {
    const bytes = await buildPrintPdf();
    window.__lastPdfBytes = bytes;
    const blob = new Blob([bytes], { type: "application/pdf" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  function safeFilenamePart(text, fallback) {
    const cleaned = String(text || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^A-Za-z0-9]+/g, "-")
      .replace(/-+/g, "-")
      .replace(/^-+|-+$/g, "");
    return cleaned || fallback;
  }

  function patientSummary() {
    const data = window.__data || { pages: [] };
    const values = {};
    document.querySelectorAll("input[data-field], textarea[data-field]").forEach((input) => {
      values[input.dataset.field] = (input.value || "").trim();
    });
    let surname = "";
    let firstName = "";
    let fullName = "";
    let dob = "";
    for (const page of data.pages || []) {
      for (const block of page.blocks || []) {
        if (block.kind !== "field") continue;
        const value = values[block.key] || "";
        if (!value) continue;
        const label = (block.label || "").toLowerCase();
        if (/surname|family name/.test(label) && !surname) surname = value;
        else if (/first name/.test(label) && !firstName) firstName = value;
        else if (/patient name/.test(label) && !fullName) fullName = value;
        if (/date of birth|\bdob\b/.test(label) && !dob) dob = value;
      }
    }
    let patient = "";
    if (surname || firstName) patient = [firstName, surname].filter(Boolean).join(" ");
    if (!patient) patient = fullName;
    return { patient: patient || "Patient", dob };
  }

  function emailFileName(formName, patient) {
    const now = new Date();
    const stamp = [
      now.getFullYear(),
      String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0"),
    ].join("-");
    return [
      "ConsentForm",
      safeFilenamePart(formName, id || "form"),
      safeFilenamePart(patient, "Patient"),
      stamp,
    ].join("_") + ".pdf";
  }

  function buildEmailDraft(fileName, formName, patient, dob) {
    const subject = `Consent form: ${formName} – ${patient}`;
    const lines = [
      "Hello,",
      "",
      "Please find the completed consent form attached.",
      "",
      `Consent form: ${formName}`,
      `Patient: ${patient}`,
    ];
    if (dob) lines.push(`Date of birth: ${dob}`);
    lines.push(`File: ${fileName}`);
    lines.push("");
    lines.push("This page cannot attach files automatically: attach the downloaded PDF before sending.");
    lines.push("Please check the recipient — standard email is not secure.");
    return { subject, body: lines.join("\n") };
  }

  function downloadBytes(bytes, fileName) {
    const blob = new Blob([bytes], { type: "application/pdf" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  async function saveAndEmail() {
    const bytes = await buildPrintPdf();
    window.__lastPdfBytes = bytes;
    const data = window.__data || {};
    const nameNode = document.getElementById("form-name");
    const formName = data.name || (nameNode && nameNode.textContent) || id || "Consent form";
    const { patient, dob } = patientSummary();
    const fileName = emailFileName(formName, patient);
    const draft = buildEmailDraft(fileName, formName, patient, dob);
    window.__lastEmailDraft = { fileName, ...draft };
    downloadBytes(bytes, fileName);
    const mailto =
      "mailto:?subject=" +
      encodeURIComponent(draft.subject) +
      "&body=" +
      encodeURIComponent(draft.body);
    const link = document.createElement("a");
    link.href = mailto;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  window.__buildPrintPdf = buildPrintPdf;

  const button = document.getElementById("print-button");
  if (button) {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await printBothCopies();
      } catch (error) {
        window.alert("Could not build the PDF: " + error.message);
      } finally {
        button.disabled = false;
      }
    });
  }

  const emailButton = document.getElementById("email-button");
  if (emailButton) {
    emailButton.addEventListener("click", async () => {
      emailButton.disabled = true;
      try {
        await saveAndEmail();
      } catch (error) {
        window.alert("Could not build the PDF: " + error.message);
      } finally {
        emailButton.disabled = false;
      }
    });
  }
})();
