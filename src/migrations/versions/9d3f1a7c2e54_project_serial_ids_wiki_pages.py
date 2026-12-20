"""project-serial-ids-wiki-pages

Projects go back to serial integer IDs, and every project is linked to a wiki page
through projects.project.page_id. The old string ID becomes the slug of the project's
wiki page, so existing everthorn.net/wiki/<project_id> links keep working.

A project that already had a wiki page pointing at it (wiki.page.project_id) is linked
to that page. Every other project gets a new page in the "projects" category, with its
description as the first paragraph. wiki.page.project_id is dropped: the link now lives
on the project.

Views that read one of the project_id columns would stop the columns from being dropped,
so they are dealt with first. A materialized view, such as a yearly snapshot, becomes a
plain table holding the rows it has now, so its data stays as it was (an empty table
with its columns, if it was never populated). A plain view is
dropped and created again from its definition once the columns have changed.

Revision ID: 9d3f1a7c2e54
Revises: b5e1c8f37a92
Create Date: 2026-12-19 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision: str = '9d3f1a7c2e54'
down_revision: Union[str, Sequence[str], None] = 'b5e1c8f37a92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The columns this migration drops or retypes, as (table, column)
PROJECT_ID_COLUMNS = (
    ("projects.project", "project_id"),
    ("projects.status", "project_id"),
    ("projects.members", "project_id"),
    ("wiki.page", "project_id"),
)


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quote(schema: str, name: str) -> str:
    return f"{_ident(schema)}.{_ident(name)}"


def _detach_dependent_views() -> list[tuple[str, str]]:
    """
    Finds the views and materialized views that read a project_id column, which Postgres
    would not let the migration drop. Each materialized view becomes a plain table with
    its current rows and indexes. Each plain view is dropped, and returned with its
    definition so it can be created again once the columns have changed.
    """
    bind = op.get_bind()
    columns = ", ".join(f"('{table}'::regclass, '{column}')" for table, column in PROJECT_ID_COLUMNS)

    dependents = bind.execute(text(f"""
        SELECT DISTINCT v.oid, n.nspname AS schema, v.relname AS name, v.relkind::text AS kind,
               v.relispopulated AS populated,
               CASE WHEN v.relkind = 'v' THEN pg_get_viewdef(v.oid) END AS definition
        FROM pg_depend d
        JOIN pg_rewrite r ON r.oid = d.objid
        JOIN pg_class v ON v.oid = r.ev_class
        JOIN pg_namespace n ON n.oid = v.relnamespace
        JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid
        WHERE d.classid = 'pg_rewrite'::regclass
        AND d.refclassid = 'pg_class'::regclass
        AND v.oid <> d.refobjid
        AND (d.refobjid, a.attname) IN ({columns})
        ORDER BY v.oid
    """)).all()

    views: list[tuple[str, str]] = []

    for dependent in dependents:
        name = _quote(dependent.schema, dependent.name)

        if dependent.kind == 'm':
            indexes = bind.execute(text("""
                SELECT indexdef FROM pg_indexes
                WHERE schemaname = :schema AND tablename = :name
            """), {"schema": dependent.schema, "name": dependent.name}).scalars().all()

            snapshot = _quote(dependent.schema, f"{dependent.name}__snapshot")
            if dependent.populated:
                op.execute(f"CREATE TABLE {snapshot} AS SELECT * FROM {name}")
            else:
                # Never refreshed, so it has no rows to keep and cannot be read: keep its columns
                op.execute(f"CREATE TABLE {snapshot} (LIKE {name})")
            op.execute(f"DROP MATERIALIZED VIEW {name}")
            op.execute(f"ALTER TABLE {snapshot} RENAME TO {_ident(dependent.name)}")
            for index in indexes:
                op.execute(index)
            op.execute(f"""
                COMMENT ON TABLE {name} IS
                'Was a materialized view. Kept as a table of its rows by migration 9d3f1a7c2e54, '
                'when project IDs became numbers.'
            """)
        else:
            op.execute(f"DROP VIEW {name}")
            views.append((name, dependent.definition))

    return views


def _restore_views(views: list[tuple[str, str]]) -> None:
    for name, definition in views:
        op.execute(f"CREATE VIEW {name} AS {definition}")


def upgrade() -> None:
    views = _detach_dependent_views()

    # Foreign keys on the string ID come off first
    op.execute("ALTER TABLE projects.status DROP CONSTRAINT status_project_fk")
    op.execute("ALTER TABLE projects.members DROP CONSTRAINT members_project_fk")
    op.execute("ALTER TABLE wiki.page DROP CONSTRAINT wiki_page_project_fk")
    op.execute("DROP INDEX IF EXISTS wiki.idx_wiki_pages_project_id")

    # Number the projects oldest first
    op.execute("""
        ALTER TABLE projects.project
        ADD COLUMN new_id INTEGER,
        ADD COLUMN page_id BIGINT
    """)

    op.execute("""
        UPDATE projects.project p
        SET new_id = n.rn
        FROM (
            SELECT project_id, row_number() OVER (ORDER BY started_on, project_id) AS rn
            FROM projects.project
        ) n
        WHERE n.project_id = p.project_id
    """)

    # Link projects that a wiki page already points at (the oldest page, if several)
    op.execute("""
        UPDATE projects.project p
        SET page_id = w.page_id
        FROM (
            SELECT DISTINCT ON (project_id) project_id, page_id
            FROM wiki.page
            WHERE project_id IS NOT NULL
            ORDER BY project_id, created_at, page_id
        ) w
        WHERE w.project_id = p.project_id
    """)

    # Create a page for every other project. The slug is the old project ID,
    # unless the guild already has a page with that slug.
    op.execute("""
        CREATE TEMPORARY TABLE project_page ON COMMIT DROP AS
        SELECT p.project_id,
               p.guild_id,
               CASE
                   WHEN EXISTS (
                       SELECT 1 FROM wiki.page w
                       WHERE w.guild_id = p.guild_id AND w.slug = p.project_id
                   ) THEN p.project_id || '_project_' || p.new_id
                   ELSE p.project_id
               END AS slug
        FROM projects.project p
        WHERE p.page_id IS NULL
    """)

    op.execute("""
        INSERT INTO wiki.page(author_id, guild_id, slug, title, summary, category, published, created_at, updated_at)
        SELECT p.owner_id,
               p.guild_id,
               pp.slug,
               p.name,
               p.description,
               'projects',
               COALESCE((
                   SELECT s.status <> 'pending' FROM projects.status s
                   WHERE s.project_id = p.project_id
                   ORDER BY s.since DESC LIMIT 1
               ), FALSE),
               p.started_on,
               p.started_on
        FROM projects.project p
        JOIN project_page pp ON pp.project_id = p.project_id
    """)

    op.execute("""
        UPDATE projects.project p
        SET page_id = w.page_id
        FROM project_page pp
        JOIN wiki.page w ON w.guild_id = pp.guild_id AND w.slug = pp.slug
        WHERE pp.project_id = p.project_id
    """)

    # The first version of each new page is the project's description
    op.execute("""
        INSERT INTO wiki.content(page_id, version, edited_by, editor_type, change_note, content, created_at)
        SELECT p.page_id,
               1,
               p.owner_id,
               'blocknote',
               'Created from project',
               jsonb_build_array(jsonb_build_object(
                   'type', 'paragraph',
                   'content', jsonb_build_array(jsonb_build_object(
                       'type', 'text', 'text', p.description, 'styles', '{}'::jsonb
                   ))
               )),
               p.started_on
        FROM projects.project p
        JOIN project_page pp ON pp.project_id = p.project_id
    """)

    # Move status and members over to the new ID
    for table in ("status", "members"):
        op.execute(f"ALTER TABLE projects.{table} ADD COLUMN new_id INTEGER")
        op.execute(f"""
            UPDATE projects.{table} t
            SET new_id = p.new_id
            FROM projects.project p
            WHERE p.project_id = t.project_id
        """)
        op.execute(f"ALTER TABLE projects.{table} DROP COLUMN project_id")
        op.execute(f"ALTER TABLE projects.{table} RENAME COLUMN new_id TO project_id")

    # Swap the primary key over
    op.execute("ALTER TABLE projects.project DROP CONSTRAINT project_pk")
    op.execute("ALTER TABLE projects.project DROP COLUMN project_id")
    op.execute("ALTER TABLE projects.project RENAME COLUMN new_id TO project_id")
    op.execute("CREATE SEQUENCE projects.project_project_id_seq OWNED BY projects.project.project_id")
    op.execute("""
        SELECT setval('projects.project_project_id_seq', COALESCE(MAX(project_id), 0) + 1, FALSE)
        FROM projects.project
    """)
    op.execute("""
        ALTER TABLE projects.project
        ALTER COLUMN project_id SET DEFAULT nextval('projects.project_project_id_seq'),
        ALTER COLUMN project_id SET NOT NULL,
        ALTER COLUMN page_id SET NOT NULL,
        ADD CONSTRAINT project_pk PRIMARY KEY (project_id),
        ADD CONSTRAINT project_page_uq UNIQUE (page_id),
        ADD CONSTRAINT project_page_fk FOREIGN KEY (page_id) REFERENCES wiki.page(page_id)
    """)

    op.execute("""
        ALTER TABLE projects.status
        ADD CONSTRAINT status_project_fk FOREIGN KEY (project_id) REFERENCES projects.project(project_id)
    """)
    op.execute("""
        ALTER TABLE projects.members
        ADD CONSTRAINT members_project_fk FOREIGN KEY (project_id) REFERENCES projects.project(project_id)
    """)
    op.execute("CREATE INDEX idx_project_status_project_id ON projects.status (project_id)")
    op.execute("CREATE INDEX idx_project_members_project_id ON projects.members (project_id)")

    # The link lives on the project now
    op.execute("ALTER TABLE wiki.page DROP COLUMN project_id")

    _restore_views(views)


def downgrade() -> None:
    # String IDs come back from the slug of each project's wiki page. Pages created by
    # the upgrade are kept, and wiki.page.project_id points back at their project.
    views = _detach_dependent_views()

    op.execute("ALTER TABLE projects.status DROP CONSTRAINT status_project_fk")
    op.execute("ALTER TABLE projects.members DROP CONSTRAINT members_project_fk")
    op.execute("DROP INDEX IF EXISTS projects.idx_project_status_project_id")
    op.execute("DROP INDEX IF EXISTS projects.idx_project_members_project_id")

    op.execute("ALTER TABLE projects.project ADD COLUMN old_id VARCHAR")
    op.execute("""
        UPDATE projects.project p
        SET old_id = w.slug
        FROM wiki.page w
        WHERE w.page_id = p.page_id
    """)

    for table in ("status", "members"):
        op.execute(f"ALTER TABLE projects.{table} ADD COLUMN old_id VARCHAR")
        op.execute(f"""
            UPDATE projects.{table} t
            SET old_id = p.old_id
            FROM projects.project p
            WHERE p.project_id = t.project_id
        """)
        op.execute(f"ALTER TABLE projects.{table} DROP COLUMN project_id")
        op.execute(f"ALTER TABLE projects.{table} RENAME COLUMN old_id TO project_id")

    op.execute("ALTER TABLE wiki.page ADD COLUMN project_id VARCHAR")
    op.execute("""
        UPDATE wiki.page w
        SET project_id = p.old_id
        FROM projects.project p
        WHERE p.page_id = w.page_id
    """)

    op.execute("""
        ALTER TABLE projects.project
        DROP CONSTRAINT project_page_fk,
        DROP CONSTRAINT project_page_uq,
        DROP CONSTRAINT project_pk
    """)
    op.execute("ALTER TABLE projects.project DROP COLUMN project_id")
    op.execute("ALTER TABLE projects.project DROP COLUMN page_id")
    op.execute("ALTER TABLE projects.project RENAME COLUMN old_id TO project_id")
    op.execute("""
        ALTER TABLE projects.project
        ALTER COLUMN project_id SET NOT NULL,
        ADD CONSTRAINT project_pk PRIMARY KEY (project_id)
    """)

    op.execute("""
        ALTER TABLE projects.status
        ADD CONSTRAINT status_project_fk FOREIGN KEY (project_id) REFERENCES projects.project(project_id)
    """)
    op.execute("""
        ALTER TABLE projects.members
        ADD CONSTRAINT members_project_fk FOREIGN KEY (project_id) REFERENCES projects.project(project_id)
    """)
    op.execute("""
        ALTER TABLE wiki.page
        ADD CONSTRAINT wiki_page_project_fk FOREIGN KEY (project_id) REFERENCES projects.project(project_id)
    """)
    op.execute("CREATE INDEX idx_wiki_pages_project_id ON wiki.page (project_id)")

    _restore_views(views)
