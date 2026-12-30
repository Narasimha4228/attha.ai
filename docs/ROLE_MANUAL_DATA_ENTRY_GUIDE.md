# Attha.ai — Every Role Guide ("What is What" & Manual Data Entry)

This guide explains **every single one of the 14 roles** in **Attha.ai**, what each role is responsible for, **exactly which sidebar module to open**, **what data to enter manually** (with realistic examples), **what each role is blocked from doing**, and **how to verify saved data**.

> **Live App:** https://attha-ai.vercel.app/  
> **Database:** MongoDB Atlas → database **`attha`**  
> **Mobile tip:** Tap **☰** (top-left) to open the sidebar drawer.  
> **Currency tip:** Always enter amounts in **normal INR rupees** (e.g., `50000`). The app automatically converts and stores integer paise (`5000000`).

---

## 1. At-a-Glance Summary — All 14 Roles

| # | Role Key | Signup Type | Plain-English Purpose | Main Modules Used for Manual Entry |
| ---: | --- | --- | --- | --- |
| 1 | `buyer` | Public | Company that wants parts manufactured | `Requirements`, `AI Matchmaking`, `RFQs & Quotations`, `Reverse Auctions`, `Vendor Evaluations`, `Contracts`, `Purchase Orders`, `Projects & Tasks`, `Milestone Approvals`, `Payments & UPI`, `Refunds & Disputes` |
| 2 | `vendor` | Public | Manufacturer / factory supplying parts | `Manufacturer Registry`, `RFQs & Quotations`, `Reverse Auctions`, `Purchase Orders`, `Projects & Tasks`, `Milestones`, `Quality & Inspection`, `Payments & UPI` (Beneficiaries) |
| 3 | `manufacturer` | Public | Legacy alias for `vendor` (identical access) | Same as `vendor` |
| 4 | `facilitation_centre` | Public | MSME helpdesk assisting workshops with onboarding/docs | `Facilitation Centres`, `Manufacturer Registry` (assist), `Requirements` (assist) |
| 5 | `engineering_consultant` | Public | Technical advisor (DFM, tolerances, drawings, audits) | `Consultants`, `Quality & Inspection`, `Vendor Evaluations`, `Milestone Approvals` |
| 6 | `quality_inspector` | Public | Independent QC/NDT inspector signing off quality | `Consultants`, `Quality & Inspection`, `Milestone Approvals` |
| 7 | `project_management_consultant` | Public | PMC advisor tracking schedule, tasks & milestones | `Consultants`, `Projects & Tasks`, `Milestones`, `Milestone Approvals` |
| 8 | `financial_consultant` | Public | Advisory finance reviewer on bids & costings | `Consultants`, `Vendor Evaluations`, `Commissions` (read) |
| 9 | `consultant` | Public | General consultant role (combined advisory access) | `Consultants`, `Quality & Inspection`, `Milestone Approvals` |
| 10 | `finance_partner` | Public | External banking/lending partner (read-only finance view) | `Payments & UPI`, `Commissions`, `Settlement & Ledger` (read-only) |
| 11 | `finance_officer` | Admin-only | Internal finance team controlling payouts & accounting | `Payments & UPI`, `Commissions`, `Settlement & Ledger`, `Refunds & Disputes` |
| 12 | `auditor` | Admin-only | Independent compliance & financial reviewer (read-only) | `Security & Audit`, `Settlement & Ledger`, `Analytics & KPIs`, `Contracts` |
| 13 | `security_officer` | Admin-only | Monitors access logs, alerts, risk & session revocations | `Security & Audit`, `Users & Roles` (read), `Auth & Sessions` |
| 14 | `administrator` | Admin-only | Full platform operator & master data owner | **All 29 modules** (`Users & Roles`, `Classifications`, `Admin & Integrations`, verification, etc.) |

---

## 2. How Roles Hand Off Work (End-to-End Flow)

```mermaid
flowchart LR
  Buyer["Buyer\nPosts Requirement, RFQ, Auction, Contract & PO"] --> Vendor["Vendor / Manufacturer\nSubmits Quote, Bid, Deliveries & Evidence"]
  Fac["Facilitation Centre\nHelps MSME Register & Upload Docs"] --> Vendor
  Vendor --> QC["Quality Inspector / Consultants\nPlans, Inspects & Closes NCRs"]
  QC --> Approvals["Independent Approvals\nBuyer + QC / PMC"]
  Approvals --> Finance["Finance Officer\nAuthorizes Payout, Commissions & Balanced Ledger"]
  Finance --> Audit["Auditor & Security Officer\nVerifies Audit Chain & Risks"]
```

---

## 3. Role-by-Role Guide (What is What + Manual Data Entry)

### Role 1: `buyer` — Buyer / Procurement Team
- **What is it?** The customer company outsourcing manufacturing (e.g., OEM, Tier-1, industrial buyer).
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Requirements** → click **＋ Create New**
     - Example: Title `CNC Machined Motor Housings`, Industry `Pumps, Valves & Hydraulics`, Process `CNC Machining`, Quantity `5000`, Material `Aluminium 6061/7075`, State `Maharashtra`, Budget (INR) `4500000`.
     - Optional row actions: add BOM items, technical specs, upload drawing metadata.
  2. **AI Matchmaking** → select your requirement → adjust the **7 weight sliders** if needed → run matching → **Shortlist** top vendors → submit feedback.
  3. **RFQs & Quotations** → click **＋ Create New**
     - Link your `requirement_id`, add title, instructions, due date, and invite shortlisted `vendor_id`s.
  4. **Reverse Auctions** → click **＋ Create New**
     - Enter title, `requirement_id`, ceiling amount (INR), minimum decrement (INR), bid deadline, and invite vendors.
     - After deadline: use row action **Award** with justification.
  5. **Vendor Evaluations** → click **＋ Create New**
     - Record technical / financial / quality scores against a vendor and requirement.
  6. **Contracts** → click **＋ Create New** → enter title, `requirement_id`, `vendor_id`, contract value (INR), payment & QC terms, start/end dates.
  7. **Purchase Orders** → click **＋ Create New** → link `contract_id`, `vendor_id`, PO amount (INR), delivery due date.
  8. **Projects & Tasks** → click **＋ Create New** → create the project and add tasks (title, priority, due date).
  9. **Milestone Approvals** → review inspector sign-off + vendor evidence → click **Approve / Reject** with comments.
  10. **Payments & UPI** → create a payment order tied to a project & milestone (authorization stays blocked until all approvals finish).
  11. **Refunds & Disputes** → file a refund request or open a dispute with description and claim amount (INR).
- **Cannot do:** Cannot verify vendors, cannot edit platform classifications, cannot post ledger journals, cannot bid on its own auction.
- **Atlas collections to check:** `requirements`, `match_results`, `rfqs`, `auctions`, `evaluations`, `contracts`, `purchase_orders`, `projects`, `tasks`, `milestone_approvals`, `payment_orders`, `refund_requests`, `disputes`.

---

### Role 2 & Role 3: `vendor` / `manufacturer` — Manufacturer / MSME Workshop
- **What is it?** The factory or supplier that manufactures the parts. (`manufacturer` is a legacy alias with identical permissions to `vendor`.)
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Manufacturer Registry** → click **＋ Create New** (or complete the Registration Wizard on first login)
     - Example: Company name `Precision Works Pvt Ltd`, Sector `Heavy & Precision Engineering`, Industry `Automobile`, State `Andhra Pradesh`, City `Visakhapatnam`, Processes (CSV) `CNC Machining, Welding`, Machinery (CSV) `Vertical Machining Centre (VMC), CMM`, Materials (CSV) `Stainless Steel 304/316`, Monthly capacity `10000`, Experience `12`.
     - Row actions: **Add Machine** (make, model, quantity, capacity), **Update Capacity** (monthly capacity + available %), add certifications/financial profile.
  2. **RFQs & Quotations** → find invited RFQ → click **Submit Quote**
     - Enter quoted amount (INR), lead time (days), technical notes. *(Other vendors' quotes stay hidden.)*
  3. **Reverse Auctions** → find invited auction → click **Place Bid** / **Revise Bid**
     - Enter bid amount (INR). Each revision **must strictly decrease** below your previous bid.
  4. **Purchase Orders** → find issued PO → click **Confirm**.
  5. **Projects & Tasks** → record **Deliveries** (batch number, quantity, unit, carrier, tracking reference, dispatch notes).
  6. **Milestones** → submit milestone evidence metadata and mark **Technically Complete**.
  7. **Quality & Inspection** → respond to non-conformances (NCRs) with corrective action details.
  8. **Payments & UPI → Beneficiaries tab** → register your bank account holder name, bank name, last 4 digits, IFSC, UPI VPA.
- **Cannot do:** Cannot see competitor RFQ quotes or auction bids, cannot self-verify its own factory, cannot approve its own milestone for payment, cannot authorize payments.
- **Atlas collections to check:** `vendors`, `companies`, `rfqs` (responses), `bids`, `purchase_orders`, `deliveries`, `milestones`, `beneficiaries`.

---

### Role 4: `facilitation_centre` — MSME Facilitation Centre
- **What is it?** Regional support desk that helps small workshops register, digitize documents, and participate on Attha.ai.
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Facilitation Centres** → click **＋ Create New**
     - Example: Name `Prakasam MSME Facilitation Centre`, State `Andhra Pradesh`, District `Prakasam`, Address `Industrial Park Road`, Contact email.
     - Add centre **Operators** (name, user ID, designation).
     - Create **Assistance Cases** when helping a vendor register or upload documents.
  2. **Manufacturer Registry** → assist workshops in filling company details, machinery, and capacity.
  3. **Requirements** → assist buyers/MSMEs with drafting briefs when requested.
- **Cannot do (strict boundary):** Cannot approve milestones, cannot sign contracts on behalf of participants, cannot authorize payouts.
- **Atlas collections to check:** `facilitation_centres`, `assistance_cases`, `vendors`.

---

### Role 5: `engineering_consultant` — Engineering Consultant
- **What is it?** Domain engineer advising on manufacturability (DFM/DFA), tolerances, tooling, drawings, and technical audits.
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Consultants** → click **＋ Create New** (category: `engineering`)
     - Specialisations (CSV): `CAD/CAM Programming, GD&T & Metrology`, Service regions: `Pan-India`, description, qualifications.
     - Under **Assignments**, respond (`accept`) to assigned projects and submit **Engineering Reports**.
  2. **Quality & Inspection** → record inspection checks, measurements, and observations when assigned.
  3. **Vendor Evaluations** → add technical evaluation scores and remarks.
  4. **Milestone Approvals** → record independent technical approval/rejection with comments.
- **Cannot do:** Cannot authorize payments, cannot modify ledger journals, cannot suspend users.
- **Atlas collections to check:** `consultants`, `consultant_assignments`, `inspections`, `evaluations`, `milestone_approvals`.

---

### Role 6: `quality_inspector` — Quality Inspector
- **What is it?** Independent QA/QC or NDT inspector verifying manufactured parts meet drawings and standards (ISO/IATF/AS9100).
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Consultants** → register profile (category: `quality`, specialisations like `NDT Inspection (UT / MPI / DPT / RT)`).
  2. **Quality & Inspection**
     - **Inspection Plans** → click **＋ Create New** (title, `project_id`, standards CSV `ISO 9001:2015, IATF 16949`, checklist items CSV).
     - **Inspections** → schedule or complete inspection (`passed` / `failed`), summary, certificate ID.
     - **Non-Conformances (NCRs)** → log defect title, severity (`low`/`medium`/`high`), description, corrective action; **Close NCR** once verified.
  3. **Milestone Approvals** → submit independent `quality_inspector` decision (`approved` / `rejected` + inspection notes).
- **Cannot do:** Cannot release/authorize money, cannot edit financial accounts, cannot self-approve as buyer.
- **Atlas collections to check:** `inspection_plans`, `inspections`, `non_conformances`, `milestone_approvals`.

---

### Role 7: `project_management_consultant` — PMC Consultant
- **What is it?** Program manager coordinating schedules, supplier expediting, tasks, and milestone tracking across active projects.
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Consultants** → register profile (category: `pmc`).
  2. **Projects & Tasks** → update task status, priority, due dates, progress (`0–100%`).
  3. **Milestones** → review submitted evidence and add review notes.
  4. **Milestone Approvals** → submit independent PMC decision when included in `required_approvers`.
- **Cannot do:** Cannot authorize bank payouts or modify user roles/admin configs.
- **Atlas collections to check:** `consultants`, `consultant_assignments`, `projects`, `tasks`, `milestones`, `milestone_approvals`.

---

### Role 8: `financial_consultant` — Financial Consultant
- **What is it?** Independent financial advisor evaluating supplier financial stability, creditworthiness, and bid pricing.
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:**
  1. **Consultants** → register profile (category: `financial`, service regions, qualifications).
  2. **Vendor Evaluations** → add financial evaluation score, turnover/credit remarks.
  3. **Commissions** → review commission rules (read).
- **Cannot do:** Cannot authorize payment orders, cannot create/modify ledger journals, cannot run admin endpoints.
- **Atlas collections to check:** `consultants`, `evaluations`.

---

### Role 9: `consultant` — General Consultant
- **What is it?** General-purpose advisory role combining engineering/quality consultant permissions.
- **Can sign up publicly?** Yes.
- **Exact manual data to enter:** Same core entry flows as `engineering_consultant` — register in **Consultants**, accept assignments, submit reports, record checks in **Quality & Inspection**, and record decisions in **Milestone Approvals**.
- **Cannot do:** Cannot access admin, security, or payment authorization controls.

---

### Role 10: `finance_partner` — External Finance Partner
- **What is it?** External bank, NBFC, or escrow partner monitoring payment flows, settlements, and ledger balances (**read-only** for sensitive execution).
- **Can sign up publicly?** Yes.
- **What to check / enter:**
  - Primarily **reads** `Payments & UPI`, `Commissions`, and `Settlement & Ledger` (trial balance, accounts, settlement records).
  - Keeps its own profile updated under `Auth & Sessions`.
- **Cannot do:** Cannot approve milestones, cannot alter commission rules, cannot run admin actions.

---

### Role 11: `finance_officer` — Internal Finance Officer
- **What is it?** Internal Attha.ai finance operator responsible for payout authorization, commissions, settlements, double-entry accounting, and refunds.
- **Can sign up publicly?** **No** (Admin-provisioned only — blocked with `403` on public registration).
- **Exact manual data to enter:**
  1. **Payments & UPI**
     - Verify vendor **Beneficiaries** (`verified`).
     - Click **Authorize** on a payment order *(succeeds only after **all** required `milestone_approvals` are `approved`, otherwise backend blocks with `409`)*.
  2. **Commissions** → click **＋ Create New** to add commission rules (name, rate in **basis points** where `250` = `2.5%`, flat fee paise, category) and record commission accruals.
  3. **Settlement & Ledger**
     - **Post Journal Entry:** select Debit account(s) and Credit account(s), enter amounts in INR — **`Total Debit` MUST equal `Total Credit`** (append-only, immutable once posted).
     - Record **Settlements** and mark `reconciled` after matching payout records.
  4. **Refunds & Disputes** → review refund requests and update resolution status (`approved` / `rejected`).
- **Cannot do:** Cannot bypass the milestone approval gate, cannot edit or delete already-posted journal entries, cannot verify factories as admin.
- **Atlas collections to check:** `beneficiaries`, `payment_orders`, `commission_rules`, `commission_accruals`, `settlement_records`, `journal_entries`, `refund_requests`.

---

### Role 12: `auditor` — Independent Auditor
- **What is it?** Compliance & financial auditor inspecting immutable logs, balances, contracts, and auctions (**read-only**).
- **Can sign up publicly?** **No** (Admin-provisioned only).
- **What to check / run (no destructive edits):**
  1. **Security & Audit** → inspect audit events, access logs, security alerts, risk assessments, and click **Verify Audit Chain** (`POST /api/v1/security/audit/verify`) to confirm SHA-256 hash integrity.
  2. **Settlement & Ledger** → inspect trial balance, chart of accounts, and immutable journal entries.
  3. **Analytics & KPIs** → review platform-wide metrics and reports.
  4. **Contracts / Reverse Auctions** → audit award justifications and contract histories.
- **Cannot do:** Cannot create, edit, or delete operational records, users, payments, or journals.

---

### Role 13: `security_officer` — Security Officer
- **What is it?** Platform security lead monitoring suspicious activity, managing alerts, performing access reviews, and revoking compromised sessions.
- **Can sign up publicly?** **No** (Admin-provisioned only).
- **Exact manual data to enter:**
  1. **Security & Audit**
     - **Acknowledge** security alerts.
     - Run **Access Review** (counts admins, active sessions, suspended accounts).
     - Create **Risk Assessments** (entity type, entity ID, risk score `0–100`, notes).
     - **Revoke Sessions** for a compromised `user_id` with reason.
     - Run **Verify Audit Chain** to verify tamper-evidence.
  2. **Users & Roles** → read-only user inspection.
- **Cannot do:** Cannot post financial journals, cannot authorize payments, cannot change business contract values.
- **Atlas collections to check:** `security_alerts`, `risk_assessments`, `audit_events`, `sessions`.

---

### Role 14: `administrator` — Platform Administrator
- **What is it?** Full super-operator of Attha.ai. Manages users, verifies manufacturers, maintains master classifications, configures integrations, and oversees operations.
- **Can sign up publicly?** **No** (Admin-provisioned only — must be assigned in DB or by an existing admin).
- **Exact manual data to enter:**
  1. **Users & Roles** → create internal privileged accounts (`finance_officer`, `auditor`, `security_officer`, `administrator`), assign/add secondary roles, create delegations, or suspend accounts.
  2. **Manufacturer Registry** → review submitted vendor profiles and click **Verify** (making them publicly discoverable).
  3. **Classifications** → manage master sectors, industries, processes, materials, products, machinery, skills, and certifications.
  4. **Admin & Integrations** → create/update platform configurations, inspect external integration status, manage pending approvals.
  5. **Full access across all other modules** (support/escalation only — still respects business invariants like balanced journals, approval-to-payment gating, and immutable audit logs).
- **Atlas collections to check:** All collections, especially `users`, `vendors`, `cls_*`, `configurations`, `integrations`, `audit_events`.

---

## 4. Quick Checklist to Verify Any Manual Entry

1. **Refresh inside module:** Click **↻ Refresh** in the card header.
2. **Search bar:** Type the title, company name, or ID (e.g., `AT-REQ-`, `AT-VND-`, `AT-PRJ-`).
3. **Full page reload:** Press **`F5`** — if the record stays visible, it is persisted in MongoDB Atlas.
4. **Details popup:** Click the row to inspect every saved field.
5. **Overview KPIs:** Return to **Overview** — counts and totals update live from MongoDB.
6. **Direct database check:** MongoDB Atlas → **Browse Collections** → database **`attha`** → open the matching collection.
7. **Common error meanings:**
   - **403 / Permission denied:** Your current role isn't allowed to edit that module (check Section 3 above).
   - **409 / Conflict:** A business rule blocked it (e.g., trying to authorize payment before milestone approval, or duplicate email/mobile/ID).
   - **503 / Service unavailable:** An optional external provider (e.g., SMTP email, live UPI gateway, AWS S3/KMS, eSign, Bedrock, Fabric) isn't configured yet.

---

## 5. Exact UI Sidebar Module Names (All 29)

| Phase | Modules |
| --- | --- |
| **Foundation** | `Auth & Sessions` · `Users & Roles` · `Manufacturer Registry` · `Classifications` · `Security & Audit` |
| **Marketplace** | `Requirements` · `AI Matchmaking` · `RFQs & Quotations` |
| **Procurement** | `Reverse Auctions` · `Vendor Evaluations` · `Contracts` · `Purchase Orders` |
| **Execution** | `Projects & Tasks` · `Milestones` · `Milestone Approvals` · `Quality & Inspection` · `Consultants` · `Vault & KMS` |
| **Finance** | `Payments & UPI` · `Commissions` · `Settlement & Ledger` · `Refunds & Disputes` |
| **Enterprise** | `Digital Stamps & eSign` · `Notifications` · `Facilitation Centres` · `Analytics & KPIs` · `Admin & Integrations` · `AI & Bedrock` · `Blockchain (Fabric)` |
