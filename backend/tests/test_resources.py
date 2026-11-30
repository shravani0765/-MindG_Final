from datetime import date, timedelta

from app.services.catalog import _resources, load_content, load_resources, primary_helpline

MAX_AGE_DAYS = 180


def _all_entries():
    data = _resources()
    for code, country in data["countries"].items():
        for r in country["resources"]:
            yield code, r
    yield "international", data["international"]


def test_india_has_verified_core_numbers():
    code, res = load_resources("IN")
    phones = {r["phone"] for r in res}
    assert code == "IN"
    assert {"112", "14416", "9152987821", "+91 9999 666 555"} <= phones
    assert not any("599-0019" in (r["phone"] or "") for r in res)  # KIRAN merged into Tele-MANAS


def test_resources_are_fresh():  # G2
    today = date.today()
    for code, r in _all_entries():
        verified = date.fromisoformat(r["verified_on"])
        assert today - verified <= timedelta(days=MAX_AGE_DAYS), f"{code}/{r['name']} last verified {verified}: re-verify"
        assert r["source_url"], f"{code}/{r['name']} has no source"


def test_unknown_country_falls_back_to_directory():
    code, res = load_resources("ZZ")
    assert code == "ZZ" and len(res) == 1 and res[0]["kind"] == "directory"


def test_every_country_includes_directory():
    for c in ("IN", "US", "GB"):
        assert load_resources(c)[1][-1]["kind"] == "directory"


def test_primary_helpline():
    assert primary_helpline("IN") == "Tele-MANAS (14416)"
    assert primary_helpline("ZZ") is None


# Content library (AC6 + design §12)
COMEDY_BANNED = ["suicid", "self-harm", "self harm", "therapy", "therapist", "depress", "mental illness", "crazy", "psycho"]


def test_content_minimums():
    items = load_content()
    assert sum(1 for i in items if i["type"] == "quote") >= 30
    assert sum(1 for i in items if "motivation" in i["tags"]) >= 10
    assert sum(1 for i in items if "comedy" in i["tags"]) >= 10


def test_content_licensed_and_attributed():
    for i in load_content():
        assert i["license"], i["id"]
        assert i["attribution"], i["id"]
        assert i["source_url"] or i["license"].startswith("Original"), i["id"]
        if i["url"]:
            assert i["url"].startswith("https://"), i["id"]


def test_comedy_is_clean():
    for i in load_content():
        if "comedy" in i["tags"]:
            text = f"{i['title']} {i['body']}".lower()
            assert not any(b in text for b in COMEDY_BANNED), i["id"]


def test_recommendation_content_ids_exist():
    from app.services.recommend import LIBRARY

    ids = {i["id"] for i in load_content()}
    for rec in LIBRARY.values():
        assert rec.content_id in ids, rec.content_id
