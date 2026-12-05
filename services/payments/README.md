# Rohan · Flitt and Stripe adapters

Implement one adapter per card provider and keep them behind a shared interface. Start with sandbox credentials, then add verified callbacks, provider status lookup, idempotency, and confirmed refunds. Payment provider credentials belong in local environment variables and must never be committed.

The gatekeeper starter does not submit payments or issue payment authorizations.
