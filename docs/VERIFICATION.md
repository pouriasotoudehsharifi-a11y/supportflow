# Verification record

Verified on 30 December 2026 (America/Toronto).

| Check | Result |
|---|---|
| Python regression suite | 54 tests passed |
| Browser end-to-end workflow | Passed in Chromium headless shell |
| Desktop and mobile viewport widths | No horizontal overflow at 1365 px and 390 px |
| Browser JavaScript errors | None during the tested workflows |
| MCP transport and tools | Initialization, tool discovery and customer-scoped tool call passed |
| Local ticket creation | Actual persistent ticket created and exported |
| Local catalogue creation/update | Actual product stored, repeated operation deduplicated, new same-SKU operation increases revision |
| Image analysis | Actual uploaded PNG analysed locally, conflict detected, reviewer correction applied |
| Customer isolation | Proposal, documents, audit, ticket and product boundaries covered |
| Jira/Shopify/LLM adapters | Mocked HTTP contracts passed, including image staging, native French translation and single-variant SKU assignment |
| Fresh environment installation | requirements.txt installed successfully in a new Python 3.12 environment; all 54 tests passed there |
| Docker build | Not executed; Docker daemon unavailable in the creation environment |

## External-service boundary

No user's live LLM, Jira or Shopify credentials were available. Paid model calls and authenticated vendor-account writes were not executed. Configure your own test-account credentials to use those adapters. A mocked contract test is not a live-account test.

The code is an application for local portfolio use, not a claim of production operations or measured business impact. Local language generation is a template, local colour analysis is a heuristic, and seeded customer data is synthetic. The supplied sample PNG is a synthetic test image.

## Scope

SupportFlow provides customer-specific knowledge/status management, bilingual reply preparation, editing, approvals, a local service desk, optional Jira delivery, exports and three read-only MCP tools.

ShelfSync provides photo input, local or live observation, supplier-fact review, bilingual copy generation/editing, approvals, a local catalogue, optional Shopify draft synchronization, exports, and optional native French localization and single-variant SKU assignment. It does not run a public storefront or manage pricing and stock.

## Extracted package checks

SupportFlow: extracted archive launches with its own default profile, serves all assets, completes review/approval/delivery and persists the record. No companion folder or API credentials required.
ShelfSync: extracted archive launches with its own default profile, serves all assets, completes review/approval/delivery and persists the record. No companion folder or API credentials required.

