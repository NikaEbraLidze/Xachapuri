# Rohan · Flitt and Stripe adapters

The starter now contains provider clients that create hosted sandbox checkout sessions from an `AuthorizedOrder`. Flitt uses its hosted GEL checkout endpoint and request signature. Stripe uses a hosted Checkout Session, test-mode key validation, and a stable order-based idempotency key.

The adapters are library code only. No HTTP checkout or webhook route calls them yet. The gatekeeper starter does not issue signed authorizations, so the checkout clients must remain disconnected from public routes until authorization and order persistence are in place.

Next steps are to add verified callback and webhook handling, provider status lookup, persistent order state, confirmed refunds, and integration through an authorization service. Keep provider keys in local environment variables. Use only the documented Flitt sandbox key and Stripe test keys.
