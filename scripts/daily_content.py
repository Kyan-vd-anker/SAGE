"""Make the day's TikTok content: one 16-second vertical video and one photo post, plus a caption.

    python scripts/daily_content.py            # today's topic
    python scripts/daily_content.py --day 3    # a specific topic number

Output goes to docs/media/daily/<date>/ (video.mp4, photo.png, caption.txt). The topic rotates through TOPICS by date.
Needs Pillow and ffmpeg on PATH. It only makes the files; posting is done by hand."""
import argparse
import datetime
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / 'docs' / 'images'
W, H = 1080, 1920
BG, ACCENT = (14, 15, 18), (246, 196, 83)
FONT_DIR = Path(r'C:\Windows\Fonts') if sys.platform == 'win32' else Path('/usr/share/fonts/truetype/dejavu')
BOLD = FONT_DIR / ('segoeuib.ttf' if sys.platform == 'win32' else 'DejaVuSans-Bold.ttf')
REG = FONT_DIR / ('segoeui.ttf' if sys.platform == 'win32' else 'DejaVuSans.ttf')
TAGS = '#selfhosted #localai #homelab #opensource #ollama'
# (headline, subline, screenshot or None, crop box, caption). Every claim here is something Sage does today.
TOPICS = [
    ('My AI runs my projects while I sleep', 'Fully local. No cloud. No subscription.', 'projects.png', (296, 180, 1010, 600),
     'I built an AI assistant that runs on my own PC and works through my projects by itself.'),
    ('It plans, works and checks its own results', 'Tasks, deadlines and an autopilot queue.', 'planner.png', (296, 195, 1010, 760),
     'It splits a goal into tasks, does them when idle and checks each result.'),
    ('Draws clean circuit schematics', 'Right-angle wires, routed around the parts.', 'schematic.png', (320, 598, 1110, 1210),
     'Describe a circuit, get a schematic with wires that route around the parts.'),
    ('Autonomous mode never asks you anything', 'It writes down its assumptions and keeps going.', 'projects.png', (296, 180, 1010, 600),
     'Autonomous projects never block on you: failed work is redone, assumptions are recorded.'),
    ('Your data never leaves your PC', 'Python, SQLite and a local model. That is all.', None, None,
     'Local-first on purpose: your notes, projects and files stay in one folder on your machine.'),
    ('Meeting minutes from a voice memo', 'Share it from your iPhone. Local transcript, summary, action items.', None, None,
     'Record a meeting on your phone and get minutes with action items, all processed locally.'),
    ('3D models that check themselves', 'The script asserts its own dimensions. Failures go back for repair.', None, None,
     'Sage writes a claykit script, builds it, checks the geometry and fixes what fails.'),
    ('Install in one line', 'curl -fsSL .../SAGE/main/install.sh | bash', None, None,
     'One line on Debian, Kali or Ubuntu, or a double-click installer on Windows.'),
    ('Deadlines you set in Kaneo', 'Sage warns you when a project is at risk.', 'projects.png', (296, 180, 1010, 600),
     'Set rough deadlines on a Kaneo board; Sage moves them if the work does not fit.'),
]


def font(path, size):
    return ImageFont.truetype(str(path), size)


def wrap(draw, text, fnt, width):
    lines, cur = [], ''
    for word in text.split():
        trial = (cur + ' ' + word).strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur]


def card(topic, path):
    headline, sub, shot, crop, _ = topic
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    y = 150 if shot else 520
    for line in wrap(d, headline, font(BOLD, 88), W - 140):
        d.text((70, y), line, font=font(BOLD, 88), fill='white')
        y += 104
    y += 20
    for line in wrap(d, sub, font(REG, 46), W - 140):
        d.text((70, y), line, font=font(REG, 46), fill=ACCENT)
        y += 60
    if shot:
        s = Image.open(IMG / shot).convert('RGB').crop(crop)
        s = s.resize((W - 100, int(s.height * (W - 100) / s.width)), Image.LANCZOS)
        top = max(y + 60, (H - s.height) // 2 + 120)
        d.rounded_rectangle((44, top - 6, W - 44, top + s.height + 6), 18, outline=(70, 72, 80), width=3)
        im.paste(s, (50, top))
    d.text((70, H - 150), 'Sage · local-first · open source', font=font(REG, 42), fill=(150, 152, 160))
    im.save(path)


def end_card(path):
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((70, 700), 'Free and open source', font=font(BOLD, 96), fill='white')
    d.text((70, 830), 'github.com/Kyan-vd-anker/SAGE', font=font(REG, 50), fill=ACCENT)
    d.text((70, H - 150), 'Sage · local-first · open source', font=font(REG, 42), fill=(150, 152, 160))
    im.save(path)


def video(scenes, out, seconds=4):
    args = ['ffmpeg', '-y', '-loglevel', 'error']
    for p in scenes:
        args += ['-loop', '1', '-t', str(seconds + 1), '-i', str(p)]
    fc = ''.join(
        f"[{i}:v]zoompan=z='min(zoom+0.0008,1.08)':d={(seconds + 1) * 30}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30,setsar=1[v{i}];"
        for i in range(len(scenes)))
    chain = '[v0]'
    for i in range(1, len(scenes)):
        fc += f"{chain}[v{i}]xfade=transition=fade:duration=0.5:offset={i * seconds - 0.5}[x{i}];"
        chain = f'[x{i}]'
    args += ['-filter_complex', fc.rstrip(';'), '-map', chain, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30',
             '-t', str(seconds * len(scenes)), str(out)]
    subprocess.run(args, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--day', type=int, help='topic number (default: from today\'s date)')
    day = parser.parse_args().day
    today = datetime.date.today()
    index = (day if day is not None else today.toordinal()) % len(TOPICS)
    topic = TOPICS[index]
    nxt = TOPICS[(index + 1) % len(TOPICS)]
    out = ROOT / 'docs' / 'media' / 'daily' / today.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    a, b, c = out / 'scene_a.png', out / 'scene_b.png', out / 'scene_c.png'
    card(topic, a)
    card(nxt, b)
    end_card(c)
    video([a, b, c], out / 'video.mp4')
    card(topic, out / 'photo.png')
    for scratch in (a, b, c):
        scratch.unlink()
    (out / 'caption.txt').write_text(f'{topic[4]}\nOpen source, link in bio.\n{TAGS}\n', encoding='utf-8')
    print(out)


if __name__ == '__main__':
    main()
