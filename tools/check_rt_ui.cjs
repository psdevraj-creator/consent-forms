// Verify all radiotherapy forms load, signatures are drawable pads, patient fields
// auto-fill from page 1 / final confirmation, and PDF building works from the UI.
// Requires the local mirror server on :8096 and generated prototype/data files.
//   $env:NODE_PATH = (npm root -g); node tools/check_rt_ui.cjs
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const catalogue = JSON.parse(
  fs.readFileSync(path.join(ROOT, "assets", "catalogue.json"), "utf8"),
);
const rtIds = catalogue.forms
  .filter((entry) => entry.id.startsWith("rt-"))
  .map((entry) => entry.id);
const outDir = path.join(ROOT, "target", "print-test");
const baseUrl = "http://127.0.0.1:8096/prototype/mirror.html?id=";

async function drawSquiggle(page, selector) {
  const canvas = page.locator(selector);
  await canvas.scrollIntoViewIfNeeded();
  const box = await canvas.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  await page.mouse.move(cx - 45, cy + 8);
  await page.mouse.down();
  await page.mouse.move(cx - 25, cy - 12, { steps: 5 });
  await page.mouse.move(cx - 5, cy + 10, { steps: 5 });
  await page.mouse.move(cx + 18, cy - 12, { steps: 5 });
  await page.mouse.move(cx + 42, cy + 5, { steps: 5 });
  await page.mouse.up();
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    acceptDownloads: true,
    viewport: { width: 1100, height: 1000 },
  });
  const report = { forms: {}, failures: [] };

  for (const id of rtIds) {
    const page = await context.newPage();
    const runtime = [];
    page.on("pageerror", (error) => runtime.push(error.message));
    await page.goto(baseUrl + encodeURIComponent(id), { waitUntil: "load" });
    await page.waitForFunction(() => window.__ready === true || window.__error, null, {
      timeout: 30000,
    });
    const state = await page.evaluate(() => {
      const data = window.__data;
      const fields = [];
      for (const p of data.pages) {
        for (const b of p.blocks || []) {
          if (b.kind === "field") fields.push({ ...b, page: p.number });
        }
      }
      const signatureFields = fields.filter((f) => /sign/i.test(f.label || ""));
      const initialsFields = fields.filter((f) =>
        /^patient initials$/i.test((f.label || "").trim().replace(/:$/, "")),
      );
      const patientNameFields = fields.filter((f) =>
        /^patient name$/i.test((f.label || "").trim().replace(/:$/, "")),
      );
      const identifierFields = fields.filter((f) =>
        /^patient unique identifier$/i.test((f.label || "").trim().replace(/:$/, "")),
      );
      const status = (list) =>
        list.map((f) => {
          const el = document.querySelector(
            `input[data-field="${f.key}"], textarea[data-field="${f.key}"], canvas[data-field="${f.key}"]`,
          );
          return {
            key: f.key,
            page: f.page,
            form: f.form,
            tag: el ? el.tagName : null,
            type: el ? el.getAttribute("type") : null,
            readOnly: el ? Boolean(el.readOnly) : null,
            auto: el
              ? el.closest(".field")?.classList.contains("auto-filled") || false
              : null,
          };
        });
      return {
        error: window.__error || null,
        title: data.name,
        signatureFields: status(signatureFields),
        initialsFields: status(initialsFields),
        patientNameFields: status(patientNameFields),
        identifierFields: status(identifierFields),
      };
    });
    report.forms[id] = state;
    if (state.error) report.failures.push(`${id}: load error ${state.error}`);
    if (state.signatureFields.some((f) => f.tag !== "CANVAS")) {
      report.failures.push(
        `${id}: signature field is not a canvas pad: ${JSON.stringify(state.signatureFields)}`,
      );
    }
    if (state.initialsFields.length > 1) {
      const first = state.initialsFields[0];
      const last = state.initialsFields[state.initialsFields.length - 1];
      if (first.readOnly !== true)
        report.failures.push(`${id}: first initials field is editable`);
      if (last.readOnly !== false)
        report.failures.push(`${id}: last initials field is read-only`);
      if (
        state.initialsFields.some(
          (f, i) => i < state.initialsFields.length - 1 && (!f.readOnly || !f.auto),
        )
      ) {
        report.failures.push(`${id}: earlier initials fields are not auto-filled`);
      }
    }
    if (state.patientNameFields.length > 1) {
      if (state.patientNameFields[0].readOnly !== false)
        report.failures.push(`${id}: page 1 patient name is read-only`);
      if (state.patientNameFields.slice(1).some((f) => !f.readOnly || !f.auto)) {
        report.failures.push(`${id}: later patient name fields are not auto-filled`);
      }
    }
    if (runtime.length)
      report.failures.push(`${id}: page errors ${runtime.join(" | ")}`);

    if (["rt-hn-lower", "rt-brachytherapy", "rt-sarcoma-cap"].includes(id)) {
      // Exercise auto-fill: page 1 name/ID; final initials; draw on all signature pads.
      const firstP1Name = page.locator(
        `input[data-field="${state.patientNameFields[0].key}"]`,
      );
      await firstP1Name.fill("Test Radiotherapy Patient");
      if (state.identifierFields.length) {
        await page
          .locator(`input[data-field="${state.identifierFields[0].key}"]`)
          .fill("HOSP-123456");
      }
      const masterInitials = page.locator(
        `input[data-field="${state.initialsFields[state.initialsFields.length - 1].key}"]`,
      );
      await masterInitials.fill("TP");
      const initialsAfter = await page.evaluate(() => {
        return [
          ...document.querySelectorAll(
            ".field.auto-filled input[data-field], input[data-field]",
          ),
        ].map((el) => ({
          key: el.dataset.field,
          value: el.value,
          readOnly: el.readOnly,
        }));
      });
      const initialsValues = initialsAfter.filter((entry) =>
        state.initialsFields.some((f) => f.key === entry.key),
      );
      if (
        initialsValues.length > 1 &&
        initialsValues.some((entry) => entry.value !== "TP")
      ) {
        report.failures.push(
          `${id}: auto-filled initials mismatch ${JSON.stringify(initialsValues)}`,
        );
      }
      const nameAfter = await page.evaluate(
        (keys) =>
          keys.map(
            (key) => document.querySelector(`input[data-field="${key}"]`)?.value || "",
          ),
        state.patientNameFields.map((f) => f.key),
      );
      if (nameAfter.some((value) => value !== "Test Radiotherapy Patient")) {
        report.failures.push(
          `${id}: auto-filled patient names mismatch ${JSON.stringify(nameAfter)}`,
        );
      }
      for (const sig of state.signatureFields) {
        await drawSquiggle(page, `canvas.pad[data-field="${sig.key}"]`);
      }

      // Click the real "Print two copies" button and verify a PDF opens, with no alert.
      const dialogs = [];
      page.on("dialog", async (dialog) => {
        dialogs.push(dialog.message());
        await dialog.dismiss();
      });
      const popupPromise = page.waitForEvent("popup", { timeout: 45000 });
      await page.locator("#print-button").click();
      const popup = await popupPromise;
      await popup.close();
      const printBytes = await page.evaluate(
        () => (window.__lastPdfBytes || []).length,
      );
      const printHeader = await page.evaluate(() =>
        String.fromCharCode(...(window.__lastPdfBytes || []).slice(0, 5)),
      );
      if (printBytes < 10000 || printHeader !== "%PDF-") {
        report.failures.push(
          `${id}: print PDF invalid (${printBytes} bytes, header ${printHeader})`,
        );
      }
      if (dialogs.length)
        report.failures.push(`${id}: print alert ${dialogs.join(" | ")}`);

      // Save / email download and verify PDF header and size.
      const downloadPromise = page.waitForEvent("download", { timeout: 45000 });
      await page.locator("#email-button").click();
      const download = await downloadPromise;
      const filename = download.suggestedFilename();
      const saved = path.join(outDir, `${id}-${filename}`);
      await download.saveAs(saved);
      const bytes = fs.readFileSync(saved);
      if (bytes.length < 10000 || bytes.slice(0, 5).toString() !== "%PDF-") {
        report.failures.push(
          `${id}: invalid downloaded PDF (${bytes.length} bytes)`,
        );
      }
      report.forms[id].print = { filename, bytes: bytes.length, printBytes };
    }
    await page.close();
  }

  await browser.close();
  console.log(JSON.stringify(report, null, 2));
  process.exit(report.failures.length ? 1 : 0);
})();
