import hashlib
import html
import json
import os
import re
import urllib.parse
import urllib.request

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
STATE_FILE = "state.json"

CHANNELS = [
    ("الجزيرة", "AJArabic"),
    ("نايا - NAYA", "naya_foriraq"),
    ("العربية", "Alarabiya"),
]


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fetch_posts(channel):
    url = f"https://t.me/s/{channel}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_html = resp.read().decode("utf-8", errors="replace")

    messages = re.findall(
        r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
        raw_html,
        flags=re.S,
    )
    cleaned = []
    for m in messages[-10:]:
        text = re.sub(r"<br\s*/?>", "\n", m)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        text = text.replace("&quot;", '"').replace("&amp;", "&").strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if text and len(text) <= 280:
            msg_id = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
            cleaned.append((msg_id, text))
    return cleaned


def send_telegram(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main():
    state = load_state()
    changed = False

    for label, channel in CHANNELS:
        try:
            posts = fetch_posts(channel)
        except Exception as e:
            print(f"[{channel}] fetch error: {e}")
            continue

        if not posts:
            continue

        # في أول تشغيل لقناة جديدة نسجّل الموجود كمرجع بدون إغراق القناة
        if channel not in state:
            state[channel] = [msg_id for msg_id, _ in posts]
            changed = True
            continue

        seen = set(state.get(channel, []))
        new_ids = list(seen)

        for msg_id, latest in posts:
            if msg_id in seen:
                continue
            msg = f"📰 خبر قصير ({label})\n\n{latest}"
            send_telegram(msg)
            new_ids.append(msg_id)
            changed = True

        state[channel] = new_ids[-50:]

    if changed:
        save_state(state)


if __name__ == "__main__":
    main()
