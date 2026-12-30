# API reference

The full interactive schema is at `/docs` while the app runs. Protected routes require `Authorization: Bearer demo-acme` in the default local setup.

| Method and route | Purpose |
|---|---|
| GET /health | App profile, mode and provider readiness; never returns key values |
| POST /api/support | Prepare a bilingual reply (`text`, `language`, `live`) |
| POST /api/shelf | Prepare a product (`notes`, `images`, `demo_color`, `live_vision`) |
| GET /api/proposals | List this customer's saved proposals |
| GET /api/proposals/{id} | Read one authorized proposal |
| POST /api/proposals/{id}/support-review | Edit a support reply and reset approval |
| POST /api/proposals/{id}/review | Confirm product facts and generate bilingual copy |
| POST /api/proposals/{id}/copy | Edit final bilingual product copy and reset approval |
| POST /api/proposals/{id}/approve | Approve the current reviewed proposal |
| POST /api/proposals/{id}/send | Deliver an approved proposal |
| POST /api/proposals/{id}/reconcile | Record a verified remote ID after an uncertain outcome |
| GET, POST /api/runbooks | Read or save customer documents |
| GET, POST /api/status | Read or update customer service status |
| GET /api/records/support | Read saved local tickets |
| GET /api/records/shelf | Read saved local catalogue products |
| GET /api/export/{kind} | Download customer records as JSON |

The standalone SupportFlow profile excludes ShelfSync preparation/review routes. The standalone ShelfSync profile excludes support preparation and knowledge/status management routes. Both reuse the common proposal/delivery engine.

Images are base64 data URIs for PNG, JPEG or WebP, at most six images of 5 MB each and 20 million pixels per image. Local colour analysis does not send images to a provider. Selecting live vision sends the supplied images to the configured LLM API.

## Common errors

- 401: missing or invalid bearer token.
- 404: proposal does not exist for this customer, or route is excluded from the active profile.
- 409: approval, reviewed facts or a valid delivery state is missing.
- 422: invalid input, image or required product information.
- 502: provider/model failure or uncertain remote delivery. Inspect the saved proposal state.
- 503: live delivery selected without required provider configuration. The proposal stays pending.

A delivery timeout is deliberately not retried automatically. An external write may already have happened. Inspect the destination for the proposal's operation marker before reconciling it.
