#!/usr/bin/env python3
"""Build a Traditional Chinese (Taiwan) morning briefing MP3, cover image, and Podcast RSS feed."""

import argparse
import asyncio
import datetime
import email.utils
import os
import xml.sax.saxutils as saxutils
from pathlib import Path

import edge_tts
from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont

DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
DEFAULT_RATE = "+8%"

SAMPLE_SCRIPT = """早安！今天是2026年12月30日，星期三，歡迎收聽你的專屬《早安簡報》，用三分鐘快速掌握今天的天氣、科技與台灣生活重點。

先來看天氣。今天開始準備迎接跨年，明天12月31日白天各地雖然會有短暫回暖，但入夜後東北風增強，北部跟東半部水氣會變多，越接近倒數會越濕冷。接著週五元旦還有大陸冷氣團南下，中部以北及東半部天氣明顯轉冷，低溫有機會降到12度左右。如果你明天晚上有出門跨年的計畫，記得一定要帶傘、把保暖外套穿夠。

接著進入今天的AI與科技重點。
第一則，根據中央社與路透社報導，隨著2027年即將到來，全球AI投資焦點正在出現轉變。過去幾年資金大多集中在晶片和資料中心等基礎建設，但現在專家指出，投資人開始把目光轉向非科技產業，特別是能靠導入AI來降低成本、提升效率的餐飲和旅遊等行業，有機會成為下一波贏家。
第二則，回顧2026年的AI產業洗牌，端傳媒今天整理指出，有不少曾經很紅的AI產品沒能撐過今年，包括OpenAI在今年四月關閉了AI短片與社交應用Sora，情感陪伴平台Character.AI也傳出申請破產與資料出售的消息。市場正從單純看題材熱度，轉向檢驗誰真的能賺錢、真正被留下來。
第三則，國發會今天表示，明年經濟成長雖然還是會面臨AI發展帶來的兩大變數，但整體來看，台灣在半導體與關鍵供應鏈的競爭優勢依然穩固。

最後是兩則台灣生活與時事重點。
第一則，後天就是2027年元旦，多項民生新制將正式上路。大家最關心的最低工資首度突破三萬元，月薪調升到30900元，時薪調升到205元。育兒福利也放寬，勞工產假從8週延長到14週，陪產檢及陪產假增加到14天，育嬰留職停薪也改名並放寬到子女滿九歲前。另外，全民普發現金一萬元，目前規劃在1月26日起陸續入帳。
第二則，台北跨年交通提醒。明天12月31日晚間7點起，信義計畫區周邊將分三階段實施交通管制，一直到元旦凌晨3點。台北捷運將連續營運42小時不收班，而且元旦凌晨0點到6點，從南京三民站或台北小巨蛋站持電子票證進站，可以免費搭乘當趟捷運；桃園機場捷運也連續營運41小時。

以上就是今天的《早安簡報》，祝你今天順心、跨年平安保暖，我們下一集見！
"""


def create_cover(path: Path) -> None:
    """Create a 1400x1400 minimalist podcast cover PNG."""
    size = 1400
    img = Image.new("RGB", (size, size), "#0F172A")
    draw = ImageDraw.Draw(img)

    # Warm sunrise gradient bands
    for y in range(size):
        t = y / size
        r = int(15 + t * 23)
        g = int(23 + t * 35)
        b = int(42 + t * 52)
        draw.line([(0, y), (size, y)], fill=(r, g, b))

    # Minimalist glowing sun & sound rings
    cx, cy = size // 2, size // 2 - 40
    for radius, color in [
        (460, "#1E293B"),
        (360, "#334155"),
        (260, "#F59E0B"),
        (190, "#FBBF24"),
    ]:
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=color)

    # Stylized sound bars across the center
    bar_heights = [110, 190, 260, 170, 230, 130]
    bar_w = 28
    gap = 26
    total_w = len(bar_heights) * bar_w + (len(bar_heights) - 1) * gap
    start_x = cx - total_w // 2
    for i, h in enumerate(bar_heights):
        x0 = start_x + i * (bar_w + gap)
        y0 = cy - h // 2
        draw.rounded_rectangle([x0, y0, x0 + bar_w, y0 + h], radius=14, fill="#0F172A")

    # Subtle English label (safe with built-in fonts if CJK font missing)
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


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def build_rss(
    feed_path: Path,
    base_url: str,
    episode_file: str,
    episode_size: int,
    duration_str: str,
    title: str,
    description: str,
    pub_date: datetime.datetime,
) -> None:
    base_url = base_url.rstrip("/")
    mp3_url = f"{base_url}/episodes/{episode_file}"
    cover_url = f"{base_url}/cover.png"
    feed_url = f"{base_url}/feed.xml"
    rfc2822 = email.utils.format_datetime(pub_date)
    esc = saxutils.escape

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
    <lastBuildDate>{esc(rfc2822)}</lastBuildDate>
    <item>
      <title>{esc(title)}</title>
      <description>{esc(description)}</description>
      <pubDate>{esc(rfc2822)}</pubDate>
      <guid isPermaLink="false">{esc(episode_file)}</guid>
      <enclosure url="{esc(mp3_url)}" length="{episode_size}" type="audio/mpeg"/>
      <itunes:duration>{esc(duration_str)}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
    </item>
  </channel>
</rss>
"""
    feed_path.write_text(xml, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="/home/antigravity/morning-briefing")
    parser.add_argument("--base-url", default="https://duohoo.github.io/ai-morning-brief")
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--rate", default=DEFAULT_RATE)
    parser.add_argument("--date", default="2026-12-30")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    episodes_dir = out_dir / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    script_path = out_dir / f"{args.date}.txt"
    if not script_path.exists():
        script_path.write_text(SAMPLE_SCRIPT.strip() + "\n", encoding="utf-8")
    text = script_path.read_text(encoding="utf-8").strip()

    cover_path = out_dir / "cover.png"
    create_cover(cover_path)

    episode_filename = f"{args.date}.mp3"
    mp3_path = episodes_dir / episode_filename
    asyncio.run(synthesize(text, mp3_path, voice=args.voice, rate=args.rate))

    audio = MP3(str(mp3_path))
    duration_sec = audio.info.length
    duration_str = format_duration(duration_sec)
    size_bytes = mp3_path.stat().st_size

    tz_tw = datetime.timezone(datetime.timedelta(hours=8))
    pub_dt = datetime.datetime(2026, 12, 30, 8, 0, 0, tzinfo=tz_tw)

    feed_path = out_dir / "feed.xml"
    build_rss(
        feed_path=feed_path,
        base_url=args.base_url,
        episode_file=episode_filename,
        episode_size=size_bytes,
        duration_str=duration_str,
        title="2026/12/30（三）AI日報｜跨年天氣、元旦新制、AI投資新焦點",
        description="今日重點：跨年夜轉濕冷與元旦冷氣團、AI投資轉向非科技應用、2026 AI產品洗牌、2027元旦新制與台北跨年交通管制。",
        pub_date=pub_dt,
    )

    print(f"MP3: {mp3_path} ({size_bytes} bytes, {duration_str})")
    print(f"Cover: {cover_path}")
    print(f"RSS: {feed_path}")


if __name__ == "__main__":
    main()
