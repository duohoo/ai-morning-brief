#!/usr/bin/env python3
"""Build a Traditional Chinese (Taiwan) morning briefing MP3, cover image, RSS feed, and index.html."""

import argparse
import asyncio
import datetime
import email.utils
import json
import os
import re
import time
import xml.etree.ElementTree as ET
import xml.sax.saxutils as saxutils
from pathlib import Path

import edge_tts
from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont

DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
DEFAULT_RATE = "+8%"
BASE_URL = "https://duohoo.github.io/ai-morning-brief"
MAX_EPISODES = 30
WEEKDAY_ZH = ["一", "二", "三", "四", "五", "六", "日"]


def create_cover(path: Path) -> None:
    """Create a 1400x1400 minimalist podcast cover PNG."""
    size = 1400
    img = Image.new("RGB", (size, size), "#0F172A")
    draw = ImageDraw.Draw(img)

    for y in range(size):
        t = y / size
        r = int(15 + t * 23)
        g = int(23 + t * 35)
        b = int(42 + t * 52)
        draw.line([(0, y), (size, y)], fill=(r, g, b))

    cx, cy = size // 2, size // 2 - 40
    for radius, color in [
        (460, "#1E293B"),
        (360, "#334155"),
        (260, "#F59E0B"),
        (190, "#FBBF24"),
    ]:
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=color)

    bar_heights = [110, 190, 260, 170, 230, 130]
    bar_w = 28
    gap = 26
    total_w = len(bar_heights) * bar_w + (len(bar_heights) - 1) * gap
    start_x = cx - total_w // 2
    for i, h in enumerate(bar_heights):
        x0 = start_x + i * (bar_w + gap)
        y0 = cy - h // 2
        draw.rounded_rectangle([x0, y0, x0 + bar_w, y0 + h], radius=14, fill="#0F172A")

    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    font_large = font_small = ImageFont.load_default()
    for fp in font_paths:
        if os.path.exists(fp):
            font_large = ImageFont.truetype(fp, 78)
            font_small = ImageFont.truetype(fp, 40)
            break

    title = "MORNING BRIEFING"
    subtitle = "DAILY AI & TAIWAN NEWS"
    tb = draw.textbbox((0, 0), title, font=font_large)
    sb = draw.textbbox((0, 0), subtitle, font=font_small)
    draw.text(((size - (tb[2] - tb[0])) // 2, 1080), title, font=font_large, fill="#F8FAFC")
    draw.text(((size - (sb[2] - sb[0])) // 2, 1185), subtitle, font=font_small, fill="#94A3B8")

    img.save(path, "PNG")


async def synthesize(text: str, output_mp3: Path, voice: str, rate: str) -> None:
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
    await communicate.save(str(output_mp3))


def synthesize_with_retry(text: str, output_mp3: Path, voice: str, rate: str, attempts: int = 3) -> None:
    last_err = None
    for attempt in range(1, attempts + 1):
        try:
            asyncio.run(synthesize(text, output_mp3, voice=voice, rate=rate))
            return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < attempts:
                time.sleep(3 * attempt)
    raise RuntimeError(f"edge-tts failed after {attempts} attempts: {last_err}")


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def resolve_latest_date(out_dir: Path) -> str:
    candidates = sorted(
        p.stem for p in out_dir.glob("20[0-9][0-9]-[0-9][0-9]-[0-9][0-9].txt")
    )
    if not candidates:
        raise FileNotFoundError("No YYYY-MM-DD.txt script files found.")
    return candidates[-1]


def load_metadata(out_dir: Path, date_str: str, script_text: str) -> tuple[str, str, str]:
    meta_path = out_dir / "meta" / f"{date_str}.json"
    dt = datetime.date.fromisoformat(date_str)
    wd = WEEKDAY_ZH[dt.weekday()]
    default_title = f"{dt.year}/{dt.month:02d}/{dt.day:02d}（{wd}）AI日報"
    first_line = next((line.strip() for line in script_text.splitlines() if line.strip()), "")
    default_desc = first_line[:140] + ("…" if len(first_line) > 140 else "")
    tz_tw = datetime.timezone(datetime.timedelta(hours=8))
    default_pub = email.utils.format_datetime(
        datetime.datetime(dt.year, dt.month, dt.day, 5, 30, 0, tzinfo=tz_tw)
    )

    if meta_path.exists():
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        title = data.get("title") or default_title
        description = data.get("description") or default_desc
        pub_date = data.get("pub_date") or default_pub
        return title, description, pub_date

    return default_title, default_desc, default_pub


def parse_existing_items(feed_path: Path) -> list[dict]:
    if not feed_path.exists():
        return []
    tree = ET.parse(feed_path)
    root = tree.getroot()
    channel = root.find("channel")
    if channel is None:
        return []

    itunes_ns = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
    items = []
    for elem in channel.findall("item"):
        enclosure = elem.find("enclosure")
        guid_el = elem.find("guid")
        items.append(
            {
                "title": (elem.findtext("title") or "").strip(),
                "description": (elem.findtext("description") or "").strip(),
                "pubDate": (elem.findtext("pubDate") or "").strip(),
                "guid": (guid_el.text or "").strip() if guid_el is not None else "",
                "url": enclosure.attrib.get("url", "") if enclosure is not None else "",
                "length": enclosure.attrib.get("length", "0") if enclosure is not None else "0",
                "duration": (elem.findtext(f"{itunes_ns}duration") or "00:00").strip(),
                "explicit": (elem.findtext(f"{itunes_ns}explicit") or "false").strip(),
            }
        )
    return items


def write_rss(
    feed_path: Path,
    base_url: str,
    new_item: dict,
    max_episodes: int = MAX_EPISODES,
) -> None:
    base_url = base_url.rstrip("/")
    cover_url = f"{base_url}/cover.png"
    feed_url = f"{base_url}/feed.xml"
    esc = saxutils.escape

    existing = [it for it in parse_existing_items(feed_path) if it["guid"] != new_item["guid"]]
    items = [new_item] + existing[: max_episodes - 1]
    last_build = new_item["pubDate"]

    item_blocks = []
    for it in items:
        item_blocks.append(
            f"""    <item>
      <title>{esc(it['title'])}</title>
      <description>{esc(it['description'])}</description>
      <pubDate>{esc(it['pubDate'])}</pubDate>
      <guid isPermaLink="false">{esc(it['guid'])}</guid>
      <enclosure url="{esc(it['url'])}" length="{esc(str(it['length']))}" type="audio/mpeg"/>
      <itunes:duration>{esc(it['duration'])}</itunes:duration>
      <itunes:explicit>{esc(it['explicit'])}</itunes:explicit>
    </item>"""
        )

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>AI日報</title>
    <link>{esc(base_url)}/</link>
    <atom:link href="{esc(feed_url)}" rel="self" type="application/rss+xml"/>
    <language>zh-tw</language>
    <description>AI日報：每日 3 分鐘快速掌握 AI 科技新聞、台灣生活時事與天氣。</description>
    <itunes:author>AI日報</itunes:author>
    <itunes:explicit>false</itunes:explicit>
    <itunes:image href="{esc(cover_url)}"/>
    <image>
      <url>{esc(cover_url)}</url>
      <title>AI日報</title>
      <link>{esc(base_url)}/</link>
    </image>
    <itunes:category text="News">
      <itunes:category text="Daily News"/>
    </itunes:category>
    <lastBuildDate>{esc(last_build)}</lastBuildDate>
{chr(10).join(item_blocks)}
  </channel>
</rss>
"""
    feed_path.write_text(xml, encoding="utf-8")
    ET.parse(feed_path)


def update_index_html(index_path: Path, title: str, description: str, episode_file: str) -> None:
    if not index_path.exists():
        return
    html_text = index_path.read_text(encoding="utf-8")
    esc = saxutils.escape
    new_block = (
        '<div class="ep">\n'
        f"      <h2>{esc(title)}</h2>\n"
        f"      <p>{esc(description)}</p>\n"
        f'      <audio controls src="episodes/{esc(episode_file)}"></audio>\n'
        "    </div>"
    )
    updated, count = re.subn(
        r'<div class="ep">.*?</div>',
        new_block,
        html_text,
        count=1,
        flags=re.DOTALL,
    )
    if count == 0:
        raise RuntimeError("Could not find <div class=\"ep\"> block in index.html")
    index_path.write_text(updated, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=".")
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--rate", default=DEFAULT_RATE)
    parser.add_argument("--date", default="")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    date_str = args.date.strip() or resolve_latest_date(out_dir)

    episodes_dir = out_dir / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    script_path = out_dir / f"{date_str}.txt"
    if not script_path.exists():
        raise FileNotFoundError(f"Script file not found: {script_path}")
    text = script_path.read_text(encoding="utf-8").strip()

    cover_path = out_dir / "cover.png"
    if not cover_path.exists():
        create_cover(cover_path)

    episode_filename = f"{date_str}.mp3"
    mp3_path = episodes_dir / episode_filename
    synthesize_with_retry(text, mp3_path, voice=args.voice, rate=args.rate)

    audio = MP3(str(mp3_path))
    duration_str = format_duration(audio.info.length)
    size_bytes = mp3_path.stat().st_size

    title, description, pub_date = load_metadata(out_dir, date_str, text)
    base_url = args.base_url.rstrip("/")

    new_item = {
        "title": title,
        "description": description,
        "pubDate": pub_date,
        "guid": episode_filename,
        "url": f"{base_url}/episodes/{episode_filename}",
        "length": str(size_bytes),
        "duration": duration_str,
        "explicit": "false",
    }

    feed_path = out_dir / "feed.xml"
    write_rss(feed_path, base_url=base_url, new_item=new_item)

    index_path = out_dir / "index.html"
    update_index_html(index_path, title=title, description=description, episode_file=episode_filename)

    print(f"DATE={date_str}")
    print(f"MP3={mp3_path}")
    print(f"SIZE={size_bytes}")
    print(f"DURATION={duration_str}")
    print(f"TITLE={title}")


if __name__ == "__main__":
    main()
