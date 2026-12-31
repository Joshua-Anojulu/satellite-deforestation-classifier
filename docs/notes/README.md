# Working notes

These are my planning and review documents for `risk/` and `forecast/`, the two
companion packages in this repository. They are not documentation of the
deforestation transfer study, which is written up in the top-level `README.md` and
in `paper/`. They sat at the repository root until I moved them here, where they
stay out of the way of anyone who opens the repository to read the study.

Each design went through rounds of adversarial review before it was implemented,
and the logs record what the review found, what I accepted and what I did not. A
few of the plans are marked deadlocked or unapproved, and those say so at the top.
I kept them because the argument is the useful part, and a plan that failed review
is worth more to me than a plan that was never challenged.

| Plan | Review log | What it is about |
|---|---|---|
| [PLAN.md](PLAN.md) | [PLAN-REVIEW-LOG.md](PLAN-REVIEW-LOG.md) | The within-frontier risk study itself: does forest-condition history predict clearing beyond prior clearing? Approved. |
| [REFRAME-PLAN.md](REFRAME-PLAN.md) | none | A candidate replacement for the risk study's radiometric design. Not reviewed. |
| [AMENDMENT-4-PLAN.md](AMENDMENT-4-PLAN.md) | none | Why pseudo-invariant features are infeasible in-frontier, and what that costs. |
| [DOWNLOAD-GUARD-PLAN.md](DOWNLOAD-GUARD-PLAN.md) | [DOWNLOAD-GUARD-REVIEW-LOG.md](DOWNLOAD-GUARD-REVIEW-LOG.md) | Hardening the downloader against silently truncated GeoTIFFs. |
| [FORECAST-PLAN.md](FORECAST-PLAN.md) | [FORECAST-REVIEW-LOG.md](FORECAST-REVIEW-LOG.md) | Specification W: forecasting near-term tree-cover loss from multi-sensor inputs. |
| [FRAME-WIDENING-PLAN.md](FRAME-WIDENING-PLAN.md) | [FRAME-WIDENING-REVIEW-LOG.md](FRAME-WIDENING-REVIEW-LOG.md) | Widening the site frame so the regional gate does not rest on twelve sites. |
| [ANALYSIS-DRIVER-PLAN.md](ANALYSIS-DRIVER-PLAN.md) | [ANALYSIS-DRIVER-REVIEW-LOG.md](ANALYSIS-DRIVER-REVIEW-LOG.md) | The analysis phase: feature table, folds, models, evaluation. |
| [OSM-NORMALISATION-PLAN.md](OSM-NORMALISATION-PLAN.md) | [OSM-NORMALISATION-REVIEW-LOG.md](OSM-NORMALISATION-REVIEW-LOG.md) | Turning 36 dated OpenStreetMap extracts into a provenance-pinned road cache. This is what most of `forecast/` implements. |
| [STATIC-FEATURES-PLAN.md](STATIC-FEATURES-PLAN.md) | [STATIC-FEATURES-REVIEW-LOG.md](STATIC-FEATURES-REVIEW-LOG.md) | Road density, distance to road, elevation and slope on the pinned grid. |
| [FRONTIER-STRATIFICATION-PLAN.md](FRONTIER-STRATIFICATION-PLAN.md) | [FRONTIER-STRATIFICATION-REVIEW-LOG.md](FRONTIER-STRATIFICATION-REVIEW-LOG.md) | Splitting the metrics by distance to prior loss. Deadlocked. |
| [FRONTIER-STRATIFICATION-PROPOSAL.md](FRONTIER-STRATIFICATION-PROPOSAL.md) | none | The shorter proposal the plan above came from. Not adopted. |
| [CLEAROBS-GATE-FIX-PLAN.md](CLEAROBS-GATE-FIX-PLAN.md) | [CLEAROBS-GATE-FIX-REVIEW-LOG.md](CLEAROBS-GATE-FIX-REVIEW-LOG.md) | One bug: the completeness gate expected the wrong band label. |

The logs link to each other and into the source by line number. Those links used
to point at the folder on the Windows machine I wrote them on, which meant none of
them worked for anyone else; they are relative paths now.
