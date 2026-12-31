"""The wiki pages from `wiki_pages/`, with their edit history.

Every page is a Markdown file. Its name is the address of the page, and `created` is in days before today.
"""
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import asyncpg

from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.players import PAVEL_THORNY_ID
from dev_tools.fixtures.wiki_markdown import Editor, parse, render
from src.models.wiki.content import ContentIn
from src.models.wiki.page import PageIn
from src.repositories.wiki.content import ContentRepository
from src.repositories.wiki.page import PageRepository

FOLDER = Path(__file__).parent / "wiki_pages"

# They have been here for longer than any page
_EDITORS = (1, 3, 4, 5, 6, 7, 8, 9, 10, PAVEL_THORNY_ID)
_NOTES = (
    "Updated Via Wiki Editor", "Updated Via Wiki Editor", "Fixed a typo", "Added more details", "Fixed the coordinates",
    "Rewrote the introduction", "Added links", "",
)


@dataclass(frozen=True)
class Page:
    slug: str
    title: str
    summary: Optional[str]
    category: str
    author: int
    created: int
    body: str
    tags: list[str] = field(default_factory=list)
    versions: int = 1
    views: int = 0
    published: bool = True
    locked: bool = False
    cover: Optional[str] = None
    editor: Editor = "plate"


OTHER_PAGE = Page(
    "the_mill", "The Mill", "It turns, but only on Tuesdays.", "locations", 102, 80,
    "The oldest building in Rivermoor. Nobody knows who built it, and the builder isn't proud of it.", ["mill"],
    versions=2, views=31,
)


def read(path: Path) -> Page:
    _, head, body = path.read_text(encoding="utf-8").split("---\n", 2)
    values = dict(line.split(": ", 1) for line in head.strip().splitlines())
    return Page(
        slug=path.stem, title=values["title"], summary=values.get("summary"), category=values["category"],
        author=int(values["author"]), created=int(values["created"]), body=body,
        tags=[tag.strip() for tag in values.get("tags", "").split(",") if tag.strip()],
        versions=int(values.get("versions", 1)), views=int(values.get("views", 0)),
        published=values.get("published") != "no", locked=values.get("locked") == "yes",
        cover=values.get("cover"), editor="blocknote" if values.get("editor") == "blocknote" else "plate",
    )


async def store(connection: asyncpg.Connection, guild_id: int, page: Page, now: datetime) -> int:
    """Saves a page and its older versions, each a bit shorter than the next. Returns the page's id."""
    rng = random.Random(f"wiki {page.slug}")
    blocks = parse(page.body)
    created = now - timedelta(days=page.created, minutes=rng.randint(0, 600))
    # The first edits come quickly, and the last ones long after
    edits = sorted(created + (now - created) * 0.95 * rng.random() ** 2 for _ in range(page.versions - 1))

    page_id = None
    for version, time in enumerate([created, *edits], start=1):
        editor = page.author if version == 1 or guild_id != GUILD_ID or rng.random() < 0.5 else rng.choice(_EDITORS)
        content = ContentIn(
            edited_by=editor, editor_type=page.editor,
            change_note="Page created" if version == 1 else rng.choice(_NOTES),
            data=render(blocks[:max(1, len(blocks) * version // page.versions)], page.editor),
        )
        if page_id is None:
            stored = await PageRepository.create(guild_id, PageIn(
                author_id=page.author, slug=page.slug, title=page.title, summary=page.summary, category=page.category,
                tags=page.tags, cover_image=page.cover, published=page.published, locked=page.locked, content=content,
            ), connection)
            page_id = stored.page_id
        saved = await ContentRepository.create(page_id, content, version - 1, connection)
        await connection.execute(
            "UPDATE wiki.content SET created_at = $1 WHERE content_id = $2", time, saved.content_id,
        )

    await connection.execute(
        "UPDATE wiki.page SET created_at = $1, updated_at = $2, view_count = $3 WHERE page_id = $4",
        created, edits[-1] if edits else created, page.views, page_id,
    )
    return page_id


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    pages = [read(path) for path in FOLDER.glob("*.md")]
    for page in sorted(pages, key=lambda page: (-page.created, page.slug)):
        await store(connection, GUILD_ID, page, now)
    await store(connection, OTHER_GUILD_ID, OTHER_PAGE, now)
