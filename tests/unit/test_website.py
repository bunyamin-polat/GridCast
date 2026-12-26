"""Zensical does not compare the menu of the website with the pages that exist."""

from collections.abc import Iterator
from pathlib import Path

import yaml

DOCS = Path("docs")


class Loader(yaml.SafeLoader):
    """The settings also name Python functions. Their names are enough here."""


Loader.add_multi_constructor("tag:yaml.org,2002:python/name:", lambda _, name, __: name)
SETTINGS = yaml.load(Path("mkdocs.yml").read_text(encoding="utf-8"), Loader)  # noqa: S506


def pages(menu: list | dict | str) -> Iterator[str]:
    if isinstance(menu, str):
        yield menu
    else:
        for part in menu.values() if isinstance(menu, dict) else menu:
            yield from pages(part)


def test_the_menu_has_exactly_the_pages_that_are_published() -> None:
    # First every page is left out, and then some are allowed again, such as "!/adr/*.md". So other
    # notes in the same folder never become public.
    first, *allowed = SETTINGS["exclude_docs"].split()
    assert first == "*.md"
    assert all(line.startswith("!/") for line in allowed)
    published = {
        page.relative_to(DOCS).as_posix() for line in allowed for page in DOCS.glob(line[2:])
    }
    menu = list(pages(SETTINGS["nav"]))

    assert len(menu) == len(set(menu))
    assert set(menu) == published
