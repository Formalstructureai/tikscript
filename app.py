import html
import os
import re
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, jsonify, request, send_file

app = Flask(__name__)
HOSTS = ("youtube.com", "youtu.be", "tiktok.com")


def allowed(url):
    p = urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and any(
        host == h or host.endswith("." + h) for h in HOSTS
    )


def clean(captions):
    """Turn VTT or SRT captions into plain text."""
    lines = []
    for block in re.split(r"\n\s*\n", captions.replace("\r", "")):
        rows = block.split("\n")
        start = next((i for i, r in enumerate(rows) if "-->" in r), None)
        if start is None:
            continue
        for row in rows[start + 1:]:
            text = html.unescape(re.sub(r"<[^>]+>", "", row)).strip()
            if text and (not lines or lines[-1] != text):
                lines.append(text)
    return " ".join(lines)


def pick(info):
    """Choose a caption track: uploaded first, English or original first."""
    lang = info.get("language") or "en"
    for group in ("subtitles", "automatic_captions"):
        tracks = info.get(group) or {}
        names = [n for n in tracks if n != "live_chat"]
        if group == "automatic_captions":
            # Skip machine translations where the original is available
            names = [n for n in names if n.endswith("-orig")] or names
        names.sort(key=lambda n: (not n.lower().startswith(("en", "eng")),
                                  not n.startswith(lang)))
        for name in names:
            for ext in ("vtt", "srt"):
                for track in tracks[name]:
                    if track.get("ext") == ext and track.get("url"):
                        return track["url"]
    return None


@app.get("/")
def home():
    return send_file("index.html")


@app.post("/transcript")
def transcript():
    url = str((request.get_json(silent=True) or {}).get("url", "")).strip()
    if not allowed(url):
        return jsonify(error="Paste a YouTube or TikTok video link."), 400
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True,
                               "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
            track = pick(info)
            if not track:
                return jsonify(error="This video has no captions to read."), 404
            text = clean(ydl.urlopen(track).read().decode("utf-8", "replace"))
    except Exception:
        app.logger.exception("Transcript failed")
        return jsonify(error="Could not read that video. It may be private or blocked."), 502
    if not text:
        return jsonify(error="The captions were empty."), 404
    return jsonify(title=info.get("title", "Video"), text=text)


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
