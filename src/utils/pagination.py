"""
Cursor pagination shared by list endpoints.

Every list endpoint returns a `PaginatedList[T]` envelope (see #108). Pages are
requested with `limit` and an opaque `cursor`, taken from the previous page's
`next_cursor`.

The cursor is base64url JSON holding the last row's sort key values and a
fingerprint of the sort and filters it was made for. Callers must treat it as
opaque, so its contents can change without breaking the API.
"""
import base64
import binascii
import hashlib
import json
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field

from src.errors import BadRequest

T = TypeVar("T")

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


class CursorQuery(BaseModel):
    """Pagination parameters. List query models extend this with their filters and sorting."""
    limit: int = Field(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
        description=f"How many items to return. Default {DEFAULT_LIMIT}, max {MAX_LIMIT}",
        examples=[25],
    )
    cursor: Optional[str] = Field(
        default=None,
        description="The `next_cursor` from the previous page. Leave out for the first page",
        examples=["eyJ2IjpbMjUsMjVdLCJrIjoiM2YxYzBkIn0"],
    )


class PaginatedList(BaseModel, Generic[T]):
    """The envelope every list endpoint returns."""
    total: int = Field(description="How many items match the filters, ignoring pagination", examples=[120])
    item_length: int = Field(description="How many items are in this response", examples=[25])
    next_cursor: Optional[str] = Field(
        description="Pass as `cursor` to get the next page. `null` on the last page",
        examples=["eyJ2IjpbMjUsMjVdLCJrIjoiM2YxYzBkIn0"],
    )
    items: list[T] = Field(description="The items on this page")


def query_fingerprint(query: CursorQuery) -> str:
    """
    A short hash of everything in the query except the page position, so a
    cursor can't be reused with different filters or sorting.
    """
    settings = query.model_dump(mode="json", exclude={"limit", "cursor"})
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    return digest[:12]


def encode_cursor(values: list[Any], fingerprint: str) -> str:
    """Makes a cursor from the last row's sort key values (JSON-serialisable)."""
    payload = json.dumps({"v": values, "k": fingerprint}, separators=(",", ":"), default=str)
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, fingerprint: str) -> list[Any]:
    """
    Reads a cursor back into the sort key values it was made from.
    Raises BadRequest when it is malformed or was made for a different query.
    """
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        values, key = payload["v"], payload["k"]
    except (binascii.Error, ValueError, TypeError, KeyError):
        raise BadRequest("The cursor is not valid. Start again without a cursor.")

    if not isinstance(values, list) or key != fingerprint:
        raise BadRequest("The cursor was made for different filters or sorting. Start again without a cursor.")

    return values


def paginate(rows: list[T], query: CursorQuery, total: int, cursor_values) -> PaginatedList[T]:
    """
    Builds the envelope from up to `limit + 1` rows: the extra row only tells us
    there is a next page. `cursor_values(row)` returns the sort key values of a row.
    """
    page = rows[:query.limit]
    has_more = len(rows) > query.limit
    next_cursor = encode_cursor(cursor_values(page[-1]), query_fingerprint(query)) if has_more and page else None
    return PaginatedList(total=total, item_length=len(page), next_cursor=next_cursor, items=page)
