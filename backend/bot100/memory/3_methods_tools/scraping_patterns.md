# Scraping Patterns

Use `scrape` as the canonical URL intake tool. `scrape_policy` and
`scrape_web` are compatibility wrappers.

## Selection

- Policy or government source: `scrape` with `profile=policy`, or
  `scrape_policy` for legacy callers.
- General page: `scrape` with `profile=web`, or `scrape_web`.
- Chinese policy discovery: search first with `Baidu_Search`, then scrape the
  official result URL.

## Evidence

Keep URL, fetch tier, validation decision, and saved artifact path with any
extracted claim. If the page fails validation but an artifact is saved, report it
as unvalidated rather than successful evidence.
