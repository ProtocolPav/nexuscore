"""Links to upload images."""
from collections.abc import Iterator

import pytest

from src.dependencies.r2_client import get_r2_client
from tests.helpers.api import Guild, ok, refused, running_api

pytestmark = pytest.mark.usefixtures("test_database")


class FakeR2Client:
    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int) -> str:
        return f"https://upload.test/{Params['Key']}?type={Params['ContentType']}&seconds={ExpiresIn}"


@pytest.fixture(scope="module")
def uploads(test_database: None) -> Iterator[Guild]:
    with running_api(lambda app: app.dependency_overrides.update({get_r2_client: FakeR2Client})) as api:
        yield api.new_guild()


def test_a_link_to_upload_an_image(uploads: Guild):
    links = [ok(uploads.post("/images/presign", {"filename": "my photo.PNG", "content_type": "image/png"}))
             for _ in range(2)]
    first, second = links
    assert first["key"].startswith("wiki/") and first["key"].endswith(".PNG")
    assert first["upload_url"] == f"https://upload.test/{first['key']}?type=image/png&seconds=300"
    assert first["public_url"].endswith(first["key"])
    # Two files with the same name don't overwrite each other
    assert first["key"] != second["key"]


@pytest.mark.parametrize("fields", [
    {"content_type": "text/html"}, {"content_type": "image/svg+xml"}, {"filename": ""}, {"filename": "photo"},
    {"filename": "../secrets.png"}, {"filename": "a" * 252 + ".png"},
], ids=["web page", "svg", "no name", "no extension", "another folder", "too long"])
def test_other_files_are_refused(uploads: Guild, fields: dict):
    refused(uploads.post("/images/presign", {"filename": "a.png", "content_type": "image/png", **fields}), 422)
