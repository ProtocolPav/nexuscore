from src.services.project import free_slug, project_content, slugify


def test_slugify_matches_legacy_project_ids():
    assert slugify("Spawn Village") == "spawn_village"
    assert slugify("Yutakana Province") == "yutakana_province"


def test_slugify_strips_accents_and_symbols():
    assert slugify("Café Délice!") == "cafe_delice"


def test_slugify_never_empty():
    assert slugify("!!!") == "project"


def test_free_slug_keeps_base_when_free():
    assert free_slug("padova", {"padova_town"}) == "padova"


def test_free_slug_picks_first_free_suffix():
    assert free_slug("padova", {"padova", "padova_2"}) == "padova_3"


def test_project_content_is_one_paragraph():
    content = project_content("An Italian town")
    assert content == [{
        "type": "paragraph",
        "content": [{"type": "text", "text": "An Italian town", "styles": {}}]
    }]
