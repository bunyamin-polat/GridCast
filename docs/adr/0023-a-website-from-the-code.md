# 23. A website made from the code

Status: accepted, 26 December 2026

**Decision:** the guide, the runbook, these notes and a description of the code are also a website, https://bunyamin-polat.github.io/GridCast/. MkDocs builds it, and GitHub Pages shows it. The pages about the code come from the code itself.

**Why:** a description that somebody writes next to the code gets old. Here it is the same text: the types and the first lines of every class and function. The linter now fails when something public has no description, and the build fails when a link is broken or a page is missing in the menu.

**What stays out:** only the pages we name are part of the website. Private notes in the same folder are never published.

**The tool will need a change soon.** The theme, Material for MkDocs, gets security fixes only until 5 May 2027. Its team now works on a successor, Zensical, which is still a beta version. It reads the same `mkdocs.yml`: on our files it made the same 35 pages, in about a second. So we use the stable tool now and change later with little work.

**Cost:** one more group of packages. They are not in the image that runs the project.
