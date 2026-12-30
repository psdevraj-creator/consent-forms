# Paywall, pricing and licensing — paused plan (30 December 2026)

**Status:** proposed only; nothing built or launched. The app is currently paused and the paid
launch is blocked on written permission from the rights holders below. This is a planning record,
not legal advice.

## Scope

Focus only on the consent-forms app. Leave the rest of the existing dpsoncology.com pages alone
for now. When a paid app replaces the current consent page, archive/redirect the old public
consent files on Hostinger so the paywall cannot be bypassed.

## Agreed commercial model

### Individual practitioners (web)

| Country group | Price |
|---|---|
| Low income (Group 1) | Free |
| Middle income (Group 2) | £2/month or £20/year |
| High income (standard) | £10/month or £100/year |

- **30-day free trial, no card at signup.** Trial starts server-side per verified account
  (Google sign-in or verified email) and is limited to one trial per account. Do not ask for a
  card up front — the user explicitly rejected that as friction.
- Keep both monthly and annual plans.
- Country groups are the **same three groups used by the existing subscriptions** on the
  dpsoncology.com site (Group 1 = 44 low-income/funded countries; Group 2 = 37 subsidised
  countries; everyone else standard). The group lists live in the other project's
  `pubmed-search/app/geo.py`; do not duplicate or diverge silently.
- Individual account sharing must be prevented server-side: Firebase Auth alone allows multiple
  simultaneous sessions. Use one active server-side session per account (a new login invalidates
  the previous session; multiple tabs in the same browser count as one session). Every gated
  form/PDF request must check the active session.

### Hospital / departmental package (Windows)

| Country group | Annual price |
|---|---|
| Low income (Group 1) | Free, by approval |
| Middle income (Group 2) | £200/year |
| High income (standard) | £1,000/year |

- Unlimited clinicians and devices; no clinician accounts. One hospital admin/licence contact.
- **Annual invoice and purchase order** workflow (not self-serve card checkout). Verify country
  from the hospital's billing address/PO, not IP.
- Licence tailored to the licensed hospital and should not work if leaked to another hospital.
  Primary binding: Microsoft Entra tenant ID(s) and/or Windows/AD domain(s) checked by the app
  and/or activation service; signed annual licence file with expiry and periodic check-in
  (offline grace period). Because there are no clinician logins, a standalone/non-domain PC needs
  a fallback (e.g. admin-approved device activation) or the licence cannot be reliably
  distinguished from a leaked copy.
- Worldwide onboarding form should cover: legal hospital/trust name; country and billing
  address; billing contact and invoice email; PO/VAT details; licence admin contact; Entra
  tenant ID(s) and domain(s), multiple sites/tenants, Intune-managed yes/no, VDI/Citrix/RDS
  yes/no, standalone fallback; tier; declarations/terms/privacy acceptance.
- Delivery: one signed MSIX package; hospitals normally deploy via Intune as a line-of-business
  app (Microsoft Store for Business retired in 2023). A public Microsoft Store listing is
  optional. Current Microsoft Store policy 7.20 permits non-game PC apps to use a secure
  third-party purchase API, but review/privacy/support rules still apply.

## Proposed technical architecture (not built)

- **Front end:** Firebase Hosting; paid form JSON/PDF assets must not be public static files.
  Store them privately and serve through Cloud Run/Functions/Cloud Storage signed URLs only
  after an entitlement/session check.
- **Payments:** Stripe Billing (subscriptions, trials), Stripe Tax, Stripe Invoicing for
  hospital invoices/PO references, Stripe Customer Portal. Stripe secrets stay server-side.
- **Identity/entitlements:** Firebase Auth for individual accounts and hospital licence-admin
  login; Firestore for entitlements/licence records; Cloud Run/Functions for Stripe webhooks,
  session checks and licence activation. Watch the existing cross-project Firestore trap
  documented in the global paid-app runbook.
- **Privacy:** patient answers stay in the browser; PDF generation/printing remains local. The
  server must never receive patient names, DOB, identifiers, answers or signatures. Update the
  page's privacy sentence when licence checks are added — "nothing sent by this page" would
  become inaccurate; say only licence/session metadata is sent.
- **Old Hostinger consent page:** archive/redirect only when the paid version goes live.

## Licensing / copyright findings (checked 30 December 2026)

The product reproduces the national consent forms. Public availability is **not** the same as
permission for commercial redistribution. Relevant public terms:

### RCR (radiotherapy consent forms)

- [Terms of website use and disclaimer](https://www.rcr.ac.uk/terms-of-website-use-and-disclaimer/):
  material is copyrighted; you must not **publish or distribute any part of it for commercial
  purposes without obtaining a licence**; you must not **modify paper or digital copies without
  written consent**.
- [e-Consent position statement](https://www.rcr.ac.uk/news-policy/latest-updates/rcr-position-statement-on-radiotherapy-consent-forms-and-e-consent/):
  RCR **does not currently endorse ANY commercial e-consent platform** for delivering
  radiotherapy consent forms; it cannot approve or validate external electronic versions and
  cannot assure fidelity merely because a platform says it mirrors the forms. The responsible
  organisation must do local risk assessment/version-control governance.
- Contacts: `permissions@rcr.ac.uk` / `publications@rcr.ac.uk`. RCR's permissions page says
  excerpts may be used in publications/learning resources with citation, but wider use needs
  contact.

### CRUK (SACT consent forms)

- [Terms and conditions](https://www.cancerresearchuk.org/terms-and-conditions): use for
  information/personal reproduction only, **not for reproduction on any other website or for
  commercial gain**.
- [Consent forms for SACT](https://www.cancerresearchuk.org/health-professional/treatment-and-other-post-diagnosis-issues/consent-forms-for-sact-systemic-anti-cancer-therapy):
  the UK SACT Board endorses only the nationally governed CRUK-hosted forms; commercial
  electronic consent platforms may lack equivalent governance. Forms should be used in their
  entirety without modification; electronic versions should follow CRUK's e-consent guidance and
  include the appropriate disclaimer.
- [UK SACT Board position statement (October 2026)](https://www.uksactboard.org/_files/ugd/638ee8_a3f8574886be4fd081841387bd534fee.pdf):
  commercial digital forms are not endorsed; organisations using them must do a comprehensive
  local risk assessment and maintain governance/version control.
- **Guidance on Electronic Consent for SACT (v2, January 2024)**, page 10:
  - Unamended forms: CRUK logo and footer may be included if content is used in its entirety;
    format/font/colours may change, text/logo must stay unamended; follow brand guidelines and
    include the required disclaimer.
  - Amended forms: do not use CRUK logo/footer; include the specified visible disclaimer.
  - Notify the CRUK Project Lead Pharmacist if using the forms (contact listed on the CRUK SACT
    page: `alia.nizam1@nhs.net`).

### What this means

- **Paid launch requires written permission/licence from both RCR and CRUK** (separate rights
  holders). Start the permission request before building/taking payments. If one refuses, only
  launch the forms covered by permission.
- A **free, online-only, unmodified** version is the strongest permission request, but still
  needs written clearance: CRUK's terms prohibit reproduction on another website regardless of
  price, and RCR's terms grant only personal-use copying and restrict modification. A user
  checkbox ("personal use only", "user responsible for legal checks") is **not** a licence and
  does not waive the rights holders' claims. Do not rely on it.
- The app's current model — no clinical wording/order/tick changes; printed output overlays
  answers onto the original source PDF — is the strongest factual basis for a permission ask.
  Keep source/version/disclaimers visible and never claim RCR/CRUK/UK SACT Board endorsement.
- Re-check all terms before launch; they can change. Get legal advice on the final licence.

### Concentric Health precedent (informational)

Concentric Health's public pages show a partnership/governance route, not a mere "publicly
available" claim: RCR collaboration partner on the national radiotherapy templates project
(2021), named as a supplier in CRUK's e-consent guidance, structured templates based on CRUK/RCR
with local modification, NHS DTAC/PIF TICK/clinical safety documentation, G-Cloud/Softcat
procurement, and enterprise pricing (from ~£10k/year for 2,500 episodes; individual
£15/month). Their public pages do **not** publish the underlying copyright/licence agreement.
RCR's current position statement nevertheless says it does not endorse any commercial e-consent
platform.

## Next steps when resumed

1. **Permission first:** send RCR and CRUK a one-page proposal covering the exact-PDF overlay
   model, no clinical wording changes, browser-only patient data, source/version tracking,
   disclaimers, pricing/free low-income access, worldwide web + MSIX/Intune distribution, and
   ask for commercial reproduction/distribution terms, royalty/fee, approval process and
   attribution rules. Do not take payments before written clearance.
2. **Technical build (after clearance, or behind a disabled feature flag):** Firebase Hosting +
   Cloud Run/Functions + Firebase Auth + Firestore + Stripe Billing/Tax/Invoicing; private form
   assets; server-side single-session enforcement; hospital onboarding form; signed
   tenant/domain-bound annual licence; MSIX via Intune.
3. **Pilot:** test with 10–20 clinicians and one or two hospital pilots; verify signup/trial,
   session kicking, payment, invoices/PO, licence expiry and tenant mismatch.
4. **Fallback if permission is refused or too costly:** free online-only only if allowed; or use
   forms owned/commissioned by you; or a generic "bring your own PDF" filler without bundling
   RCR/CRUK content.
