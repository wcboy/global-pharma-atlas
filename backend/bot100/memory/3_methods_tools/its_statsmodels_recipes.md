# ITS Statsmodels Recipes

BOT100 runs ITS through `run_its_analysis`. The intervention point must come
from the user or a cited study design, not from the agent guessing.

Minimum report fields:

- input CSV path and date range
- intervention timestamp
- model specification
- coefficient table with p-values and confidence intervals
- figure path with source note

If the series is too short or contains a structural data gap, return a data
quality issue instead of forcing a regression.
