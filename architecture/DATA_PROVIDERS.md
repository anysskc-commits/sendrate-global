# Data providers
| Source | Used for | Limits |
|---|---|---|
| Frankfurter v2 | Reference rates, history, currency list | Daily reference data, not transfer quotes |
| Wise Comparison API | Provider quotes | Not assumed guaranteed; coverage varies by route; permission for this use still to be confirmed |
| Taptap Send | Directory listing only | No live rates or fees; no authorised feed |

Provider abstraction is incomplete: pages call these services directly. Next step is one server-side adapter per source returning
`{source, type, from, to, rate, fee, received, retrievedAt, effectiveAt}`.
