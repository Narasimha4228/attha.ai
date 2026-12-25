# Attha.ai API Specification — Implementation Analysis

## Executive summary

The supplied document describes a broad manufacturing-outsourcing platform, not an implementation-ready contract. It proposes 25 domain areas and later refers to 27 modules, 313 paths, and 359 operations, but explicitly qualifies its OpenAPI draft as structural: request schemas are generic placeholders and provider-specific behavior, permissions, state transitions, and validation remain undefined. The source attachment contains no actual OpenAPI YAML/JSON, Mongoose schema files, API source, or frontend source to integrate.

The workspace was empty at analysis time. Therefore implementation must start as a new application and establish a coherent vertical slice plus extensible module boundaries; importing or claiming conformance to the absent 359-operation contract would be misleading.

## Proposed application shape

- **Frontend:** React + TypeScript web application, with typed API client and role-aware UI. React Native is a separate client and should follow after the web API contract stabilizes.
- **Backend:** Node.js + TypeScript + Express REST API under `/api/v1`; Zod validation; Mongoose persistence.
- **Initial deployment shape:** modular monolith with domain routers/services and clear boundaries. Split into independently deployable services only when operational needs justify it. The document's AWS microservices diagram is a target architecture, not a reason to create 25 unimplemented services on day one.
- **Persistence:** MongoDB models behind repositories/services; no frontend database access. Store money as integer paise and dates as UTC ISO-8601.
- **API contract:** publish OpenAPI from the implemented routes; do not claim the absent 313-path draft is implemented.
- **Security:** authentication/RBAC, project-level authorization, validation, standard error envelope, request IDs, audit events, and private-file access are foundational. Secrets, MFA, KMS, WAF, and production JWT/session management require configured providers and deployment secrets.

## Domain map and dependency order

| Stage | Domains | Depends on |
| --- | --- | --- |
| Foundation | Identity, users/roles, audit, classifications | Configuration, persistence, security policy |
| Marketplace | Manufacturer registry, buyer requirements, matchmaking, RFQ | Verified identities, capability taxonomy |
| Procurement | Auction, evaluation/selection, contract/order | RFQ invitations and bids |
| Execution | Projects, milestones, approvals, inspection, consultants, documents | Awarded order and role/project access |
| Finance | Payment intent, beneficiary, commission, ledger, settlement, refund/dispute | Approved milestone and provider/bank adapters |
| Enterprise | Signatures/stamping, notifications, analytics, external integrations, Bedrock, Fabric, administration | Stable event and audit contracts |

## Required workflow invariants

1. A facilitation-centre user may assist with data entry but cannot impersonate or sign for a buyer/supplier.
2. Supplier selection and contract/order creation must be auditable and tied to the originating requirement/RFQ.
3. Milestone completion evidence and each required approval are separate records; payment authorization is not implied by a milestone status change.
4. Payment execution, commission accounting, settlement, and ledger entries are separate concerns. Use idempotency keys and immutable/append-only financial events.
5. Files should be private and accessed through short-lived authorized URLs; sensitive drawings should not be placed in a general-purpose public bucket.
6. AI matching may recommend/rank but must not silently award a supplier or authorize money movement.
7. Blockchain evidence is an optional adapter for selected hashes/events, not the system of record.

## Decisions needed before production integrations

- Exact role/permission matrix and tenant/project isolation rules.
- State machines and cancellation/edit rules for requirements, RFQs, bids, awards, contracts, milestones, inspections, and disputes.
- Whether auctions are sealed/open, tie handling, deadline/time-zone rules, and bid revision visibility.
- Payment aggregator/acquiring-bank, UPI verification/webhook contract, refund/settlement rules, and regulatory review.
- Identity/MFA/e-sign providers, document classification/retention, and data residency requirements.
- AWS account/environment, S3/KMS/Secrets Manager configuration, observability, and deployment targets.
- Bedrock model/prompts/data handling and Hyperledger Fabric network/consortium details.

## Implementation recommendation

Build in vertical slices: (1) app shell and identity/roles, (2) vendor registry and requirement creation, (3) matching/RFQ, (4) bids/evaluation/award, (5) projects/milestones/approvals, and only then (6) payment-provider and settlement adapters. Each implemented route should have explicit input/output schemas, permission checks, audit behavior, and OpenAPI documentation. Add mock/sandbox adapters for external providers; never label them as live payment, e-sign, Bedrock, or Fabric integrations.

## Current status

- Specification reviewed; no source implementation or machine-readable OpenAPI document was present in the workspace or supplied attachment.
- This report is an analysis and architecture plan, not a claim that the catalogue has been implemented or certified.
- The first implementation should be a runnable TypeScript web/API foundation with a small, end-to-end marketplace slice. Expanding all modules is a multi-stage project and needs the decisions above before production integrations.
