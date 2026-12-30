// The page is the printed form. Each PDF page is drawn exactly as the publisher printed
// it, and every printed tick box gets one invisible control sitting on top of it, so a
// tick lands in the box the paper prints and nothing about the form is re-worded or
// re-ordered.
//
//   form.html?id=<form-id>             the page, as the clinician sees it
//   form.html?id=<form-id>&outline=1   the same, with each control outlined for review:
//                                      green = wired to the bundle, red = printed box with
//                                      no control in the bundle yet
(function () {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const id = params.get("id");
  const outline = params.get("outline") === "1";
  if (outline) document.body.classList.add("outline");

  const SCALE = 1.6;
  const nameEl = document.getElementById("form-name");
  const metaEl = document.getElementById("form-meta");
  const legendEl = document.getElementById("legend");
  const sheets = document.getElementById("sheets");

  function fail(message) {
    window.__error = String(message);
    metaEl.textContent = "failed: " + message;
  }

  async function main() {
    if (!id) throw new Error("no form id in the address");

    pdfjsLib.GlobalWorkerOptions.workerSrc =
      "/target/pdfjs/node_modules/pdfjs-dist/build/pdf.worker.min.js";

    const dataResponse = await fetch("data/" + encodeURIComponent(id) + ".json");
    if (!dataResponse.ok) throw new Error("no box data for " + id);
    const data = await dataResponse.json();

    nameEl.textContent = data.name;
    const total = data.pages.length;

    const doc = await pdfjsLib.getDocument("/forms/" + encodeURIComponent(id) + ".pdf").promise;

    let wired = 0;
    let unwired = 0;

    for (const pageData of data.pages) {
      const page = await doc.getPage(pageData.number);
      const viewport = page.getViewport({ scale: SCALE });

      const sheet = document.createElement("section");
      sheet.className = "sheet";
      sheet.dataset.page = pageData.number;
      sheet.style.width = viewport.width + "px";
      sheet.style.height = viewport.height + "px";

      const canvas = document.createElement("canvas");
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      canvas.style.width = viewport.width + "px";
      canvas.style.height = viewport.height + "px";
      sheet.appendChild(canvas);

      const context = canvas.getContext("2d");
      await page.render({ canvasContext: context, viewport: viewport }).promise;

      const layer = document.createElement("div");
      layer.className = "layer";

      for (const box of pageData.boxes) {
        const button = document.createElement("button");
        button.type = "button";
        // Every printed tick box is a working control. "new" marks a box the old bundle
        // does not carry: it is read from the PDF itself, with the wording printed beside it.
        button.className = "tick" + (box.in_bundle ? "" : " new");
        button.dataset.id = box.id;
        button.dataset.bundleKind = box.bundle_kind || "";
        button.dataset.bundleIndex = box.in_bundle ? String(box.bundle_index) : "";
        button.dataset.text = box.text || "";

        // PDF points, origin bottom-left -> CSS pixels, origin top-left.
        const width = box.w * SCALE;
        const height = box.h * SCALE;
        const centreX = box.x * SCALE;
        const centreY = (pageData.height - box.y) * SCALE;
        button.style.left = centreX - width / 2 + "px";
        button.style.top = centreY - height / 2 + "px";
        button.style.width = width + "px";
        button.style.height = height + "px";

        if (box.in_bundle) {
          wired += 1;
        } else {
          unwired += 1;
        }
        button.title = (box.in_bundle ? "" : "Read from the PDF: ") + (box.text || "");
        button.addEventListener("click", function () {
          const on = button.classList.toggle("on");
          button.setAttribute("aria-pressed", on ? "true" : "false");
        });

        layer.appendChild(button);
      }

      sheet.appendChild(layer);
      sheets.appendChild(sheet);
    }

    metaEl.textContent =
      total +
      " page" +
      (total === 1 ? "" : "s") +
      " · " +
      (wired + unwired) +
      " tick boxes (" +
      wired +
      " also in bundle, " +
      unwired +
      " read from PDF)";
    if (outline) {
      legendEl.textContent =
        "check mode: green = also in the old bundle; amber = read from the PDF (old bundle lacks it). Both are working controls.";
    }

    window.__data = data;
    window.__ready = true;
  }

  main().catch(fail);
})();
