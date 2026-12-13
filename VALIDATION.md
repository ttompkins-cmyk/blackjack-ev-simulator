# Version 3 validation

December 13, 2026

- Python 3.12.16: **46/46 tests passed**.
- Python 3.14.10: **46/46 tests passed**, using the project's unchanged pinned deployment dependency set.
- The default app launches and completes a 10,000-round simulation including bar/line chart output on both runtimes.
- Tests verify all 26 supplied preset indexes, inclusive nonzero and strict running-count zero boundaries, soft- and pair-action changes, insurance >= threshold, surrender precedence, BJA H17/S17 baseline differences, custom/disabled rules, wager breakpoints and v2-to-v3 settings migration.
- Deterministic engine/preview checks compare effective actions for representative hard, soft, and pair hands across multiple counts, dealer upcards, surrender/doubling rules.
- Streamlit headless tests exercise actual data editor changes, adding a betting breakpoint, threshold edit persistence, restore/enable/disable, insurance and chart controls, default simulations, and aggressive shoe exhaustion. The existing settlement and accounting tests remain.
- The server also launched locally. A manual graphical browser screenshot was not available because this environment's Chromium executable was missing and a replacement browser download failed. The tests verify rendered markup and Streamlit execution, not a manual pixel-by-pixel review. The user's actual GitHub/Streamlit Cloud app has not been deployed by this revision.

The default H17/Hi-Lo indices come from the supplied image. The baseline is drawn from Blackjack Apprenticeship's publicly available 2024 basic strategy charts; the uploaded chart's H17 deviations should be reviewed for other rule sets and counting systems. See README.md for details.
