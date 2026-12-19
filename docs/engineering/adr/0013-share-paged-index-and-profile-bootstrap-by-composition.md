# ADR 0013: Share the paged index and profile bootstrap by composition, and leave consumers unchanged

- **Status:** Accepted
- **Date:** 2026-12-19
- **Deciders:** repository owner

## Context

Order-to-cash and the settlement audit service each keep the same append-only paged id index on `BaseTransactionalStore` (verified commits `4ac698329930b0a12929f12789894aad7e2a8603` and `5061e655ad3f932698a3f53f621c26e6c9bf4a2d`; the algorithms match once comments and docstrings are ignored). Three applications share the same explicit-profile-or-environment choice, the `simulated` marker and a lazy managed binding, and differ only in their simulated rules.

## Options considered

A) A new store base class, registry or environment mechanism, and a hard-coded import of managed providers from core. B) Do nothing. C) `PagedIndex` composed over the existing transactional port, and `build_profile_llm` as a function over `bindings_from_profile` with an optional trusted `bind_profile` callback. Application copies stay until a later, separate upgrade.

## Decision

C. No new dependency, no consumer edit, no version bump in this change. `append` keeps the unbounded retry. The profile name is the argument or the existing `provider_profile` key, so core does not read the environment outside the registry.

## Consequences

The next framework release that includes this is a minor version, because the public surface grows. Duplication remains until each consumer adopts it on its own upgrade. A bound retry cap is a separate change. Core still does not import `e2a_managed`.

## Follow-up, not in this release

`append` stays an unbounded compare-and-set loop. A later change may add an optional `max_attempts`, optional backoff, and an explicit result when the attempts are exhausted. The default must remain the current loop so existing callers, stored keys and page documents stay compatible. That change needs concurrency tests and a fault-injection test that the exhausted attempt does not commit a partial page. Consider it when production adoption, demonstrated contention, or a bounded-execution requirement shows up. Do not add it only to match a newer tag.
