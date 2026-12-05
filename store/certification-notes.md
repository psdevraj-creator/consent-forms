# Notes for certification

Copy the section below into the "Notes for certification" box in Partner Center, filling
in the version and any change since the last submission.

---

## What the app is

A desktop form-filler for UK cancer consent forms. The clinician chooses a regimen; the
app shows that form's side effects, statements and choices; the clinician ticks what was
discussed; the app draws the ticks onto the publisher's own PDF and prints two copies.

It is not a medical device and makes no clinical recommendations. It does not replace the
consent conversation, and it does not decide anything for the clinician.

## How to test it (about four minutes, no account, no internet)

1. Install and launch. The first screen offers **Basic version** and **Full version**.
   Choose **Basic version**.
2. Choose **Systemic Anti-Cancer Therapy**, then a tumour site from the first list (for
   example **Breast**), then a regimen from the second list.
3. The form appears. Scroll to **Side effects** and tick three or four boxes. Scroll to
   **Statements and choices** and tick two.
4. Press **Print both copies**. The PDF opens in the PDF viewer installed on the machine.
   It contains two copies: the form, then the same form stamped PATIENT COPY down the left
   edge. Close the viewer without printing if you prefer.
5. Press **Save a copy**. A PDF appears in the Downloads folder.
6. Press **Back to the form list**, then choose **Radiotherapy** and a site (for example
   **Breast**), then a regimen. Repeat: tick two side effects and one statement, print,
   and confirm two copies.
7. Optional: on the first screen choose **Full version**. It asks you to accept
   responsibility before it will accept typing; after that, the patient details, the health
   professional's details and the signature panels can be filled in, and the printed PDF
   contains them.

Nothing needs to be entered for the app to work: no account, no sign-in, no key.

## Things a tester may notice, and why

- **There is no network traffic at all.** The app is designed that way: no server, no
  analytics, no update check. Every form is inside the package.
- **Two copies come out of one print.** That is deliberate: one for the notes, one for the
  patient.
- **The PATIENT COPY stamp runs vertically down the left edge.** A horizontal banner would
  be clipped, because some of the radiotherapy forms have less than a centimetre of top
  margin.
- **The interpreter and witness block is left blank even in the Full version.** It is
  completed by the interpreter or witness present at the appointment, so the app does not
  fill it.
- **The footer of the printed form carries a short code.** It is a fingerprint of what was
  ticked, so a filed form can be checked against what the app recorded on screen. It
  contains no patient identifiers.
- **The forms are the publishers' documents.** The systemic anti-cancer therapy forms are
  © Cancer Research UK; the radiotherapy forms are © The Royal College of Radiologists.
  They are reproduced inside the app for the purpose of filling them in, and the software
  is © Dr Dev Srinivasan under the Apache License 2.0. The listing says so, and so does the
  app.

## Age rating and category

The app is a professional document tool used by clinicians. It contains no user-generated
content, no social features, no advertising, no purchases inside the app, and no data
collection. Choose the closest category Partner Center offers for a clinical document
tool; the listing does not claim medical-device status.

## Contact for review

Dr Dev Srinivasan — dev.srinivasan@dpsoncology.com
