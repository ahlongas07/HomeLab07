# Food Log Capability

**Status:** Implemented; target host validation in progress (Sprint 025)

## Required behavior

- Keep the owner's meals, fasting weight and daily notes on the platform as
  the only source of truth. The assistant registers and interprets; the
  service has no model, agent or user interface.
- Register a confirmed list of foods in one call, all or nothing. With a known
  food, calculate the nutrients from the grams; otherwise store the values
  sent as estimated. Store nutrients already calculated, so a later change of
  a food never rewrites the past.
- Say of each entry whether its amount is confirmed or estimated and where its
  values and its time come from, and of each total how much is estimated.
- Answer a retry with the first answer, never a duplicate.
- Change the day by itself at 04:00 in `America/Bogota`, or when the owner says
  so, without ever skipping a day.
- Keep deleted entries recoverable for 30 days and audit every write.
- Check only the integrity of the data. Whether an amount is plausible is
  asked by the assistant before saving.
- Let only the connector write, with the owner's Keycloak sign-in. The REST
  API reads with a fixed token.

## Boundaries

- One user. The connector accepts only tokens of its own Keycloak client,
  audience and role; the role is held only by the owner's account.
- The confirmation before writing is an instruction to the assistant, not
  something the server can check: an owner-accepted risk.
- What the assistant reads or writes passes through its provider: an
  owner-accepted risk.
- Goals, weights, meals and notes stay in the database and private
  configuration, never in the repository, logs or metrics.
- It neither reads nor changes Paperless-ngx; the medical agent stays
  view-only there.

## Operational references

- [Food Log service procedure](../services/food-log/README.md)
- [Sprint 025 contract and evidence](../sprints/SPRINT-025.md)
- [Disaster recovery](../docs/backup/DISASTER_RECOVERY.md#food-log)
- [Edge policy](../docs/security/EDGE_POLICY.md) and [identity](identity.md)
