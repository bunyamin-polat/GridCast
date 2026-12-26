# 26. Zensical builds the website

Status: accepted, 26 December 2026

**Decision:** Zensical builds the website instead of MkDocs with the theme Material. This is the change that [decision 23](0023-a-website-from-the-code.md) planned for later.

**Why now:** the team behind Material for MkDocs goes on with Zensical, and the old theme gets security fixes only until 5 May 2027. The change was small, so there is no reason to wait.

**What we compared,** with the same files:

| | MkDocs | Zensical 0.1.8 |
|---|---|---|
| Pages | 39 | 39, with the same addresses |
| Private notes in `docs/` | Stay out | Stay out |
| Time to build | 3 seconds | 1 to 2 seconds |
| A broken link, a wrong anchor, a missing image or module | Stops the build | Stops the build |
| A link to a private note | Not noticed | Stops the build |
| A page that is missing in the menu, or the other way round | Stops the build | **Not noticed** |

For the last line we have a test of our own: `tests/unit/test_website.py`.

**What stays the same:** the look, the pages and the settings in `mkdocs.yml`. Zensical reads this file, so the way back is short if we need it.

**Good to know:** Zensical is still a beta version, so an update can bring surprises. It only makes the website. The forecasts do not need it.
