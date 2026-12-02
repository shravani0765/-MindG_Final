"""Add an iPhone-friendly fallback to each library video (app/data/videos.json), then rebuild content.

The library's videos are Wikimedia Commons WebM (VP9) transcodes, which older iPhones and iPads can't
play. Commons also publishes a QuickTime/MPEG-4 derivative (".360p.mpeg4.mov") for the same file;
this script looks it up through the Commons API and stores it as "url_mov", which VideoPlayer offers
as a second <source>.

    .venv/bin/python scripts/add_video_fallbacks.py && .venv/bin/python scripts/build_content.py
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "app" / "data" / "videos.json"
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "MindGuard-content-builder/1.0 (offline catalogue build)"}


def commons_file(url: str) -> str | None:
    m = re.search(r"/transcoded/[0-9a-f]/[0-9a-f]{2}/([^/]+)/", url) or re.search(r"/commons/[0-9a-f]/[0-9a-f]{2}/([^/?#]+)$", url)
    return urllib.parse.unquote(m.group(1)) if m else None


def derivatives(titles: list[str]) -> dict[str, list[dict]]:
    """One batched API call for all files (Commons rate-limits per-file requests), with a polite retry."""
    q = urllib.parse.urlencode({"action": "query", "titles": "|".join(f"File:{t}" for t in titles), "prop": "videoinfo",
                                "viprop": "derivatives", "format": "json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{API}?{q}", headers=UA), timeout=60) as r:
                data = json.load(r)["query"]
            break
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 4:
                raise
            time.sleep(10 * (attempt + 1))
    norm = {n["to"]: n["from"] for n in data.get("normalized", [])}
    out = {}
    for page in data["pages"].values():
        title = norm.get(page["title"], page["title"]).removeprefix("File:")
        out[title.replace("_", " ")] = (page.get("videoinfo") or [{}])[0].get("derivatives", [])
    return out


def main() -> None:
    videos = json.loads(DATA.read_text(encoding="utf-8"))
    titles = {v["id"]: commons_file(v.get("url") or "") for v in videos}
    wanted = [t for t in titles.values() if t]
    found: dict[str, list] = {}
    for i in range(0, len(wanted), 50):  # the Commons API takes at most 50 titles per request
        found.update(derivatives(wanted[i : i + 50]))
    for v in videos:
        t = titles[v["id"]]
        derivs = found.get((t or "").replace("_", " "), [])
        mov = next((d["src"] for d in derivs if d.get("type", "").startswith(("video/quicktime", "video/mp4"))), None)
        if mov:
            v["url_mov"] = mov
        # A file the API didn't answer for this time keeps the fallback it already had.
        v.setdefault("url_mov", None)
        print(f"{v['id']}: {'fallback found' if mov else 'kept' if v['url_mov'] else 'no MPEG-4 derivative'}")
    DATA.write_text(json.dumps(videos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
