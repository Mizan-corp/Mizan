# Engineering references

The external sources behind how this repository is organized and run. Each entry says what
we take from it. Internal rules live in the standards documents (see [INDEX.md](INDEX.md));
this file records where those rules come from, so future changes can argue with the source
instead of with memory.

## Continuous integration and testing

- **Martin Fowler, Continuous Integration** — https://martinfowler.com/articles/continuousIntegration.html
  "Everyone pushes to the mainline every day" and "keep the build fast." Our CI is tiered:
  a fast lane on every pull request, the full lane on master, tags, weekly (Monday
  03:17 UTC) and demand. Weekly, not nightly, since 2026-12-01: the repo went private
  and the full lane costs ~28 Actions minutes per run against the free 2,000/month
  (measured 2026-12-01: unit 10, E2E 10, browser 4, frontend 2, backend 1, manage 1).
  Weekly full runs cost ~120 min/month; PR fast lanes ~14 min each.
- **Martin Fowler, The Practical Test Pyramid** — https://martinfowler.com/bliki/TestPyramid.html
  Many small unit tests, fewer service-level tests, very few browser tests; high-level tests
  are the second line of defense. Our suites are marked and selectable as unit / api / browser.
- **GitHub Docs, Dependency caching** — https://docs.github.com/en/actions/concepts/workflows-and-actions/dependency-caching
  The actions/cache pattern our workflows use: key on the lockfiles, fall back to the previous
  cache, install only the delta.

## Repository shape

- **Rachel Potvin and Josh Levenberg, Why Google Stores Billions of Lines of Code in a Single
  Repository (CACM 2016)** — https://cacm.acm.org/research/why-google-stores-billions-of-lines-of-code-in-a-single-repository/
  Trunk-based development at scale: one source of truth, atomic changes, no version skew
  between components. We keep the monorepo.
- **monorepo.tools** — https://monorepo.tools/
  The working definition of monorepo features (dependency graphs, affected-only checks,
  consistent tooling) we borrow for CI lane design.
- **Kamil Grzybek, Modular Monolith primer** — https://kamilgrzybek.com/blog/posts/modular-monolith-primer
  and **Simon Brown, Modular monoliths** — https://simonbrown.je/modular-monolith/
  Modularity is a property of boundaries, not of deployment units. Our module standard
  enforces boundaries inside one deployable core.
- **Martin Fowler, Monolith First** — https://martinfowler.com/bliki/MonolithFirst.html
  Build the monolith first; split services only from a system whose boundaries are proven.
  Why we deliberately do not split repositories or services now.

## Documentation

- **Diátaxis** — https://diataxis.fr/
  Documentation serves four purposes — tutorials, how-to guides, reference, explanation —
  and reads better when each document knows which one it is. The docs index groups our
  documents by the area they serve; new documents should say which mode they are.

## Measurement

- **Accelerate (Forsgren, Humble, Kim): the four key metrics** —
  https://itrevolution.com/articles/measure-software-delivery-performance-four-key-metrics/
  Deployment frequency, lead time for changes, change failure rate, time to restore.
  The CI lanes exist to shorten lead time without raising the change failure rate.
