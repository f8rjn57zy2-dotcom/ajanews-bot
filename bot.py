import hashlib
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHAT_ID = os.environ["CHAT_ID"].strip()
STATE_FILE = "state.json"

CHANNELS = [

    ("الجزيرة", "AJArabic"),
    ("نايا - NAYA", "naya_foriraq"),
    ("العربية", "Alarabiya"),
]


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception as e:
            print(f"[state] load error: {e}", flush=True)
    return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fetch_posts(channel):
    url = f"https://t.me/s/{channel}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ar,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_html = resp.read().decode("utf-8", errors="replace")

    blocks = re.findall(
        r'data-post="[^"]+/(\d+)"[\s\S]*?'
        r'class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>',
        raw_html,
    )

    cleaned = []
    for post_num, m in blocks[-15:]:
        text = re.sub(r"<br\s*/?>", "\n", m)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if text:
            msg_id = f"{post_num}:{hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]}"
            cleaned.append((msg_id, text))
    return cleaned


def send_telegram(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": CHAT_ID,
            "text": text,
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")
    req = urllib.request.Request(url, data=payload)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            print(f"[tg] ok status={resp.status}", flush=True)
            return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"[tg] http_error={e.code} body={err_body[:240]}", flush=True)
        return False
    except Exception as e:
        print(f"[tg] error={e}", flush=True)
        return False


def main():
    state = load_state()
    changed = False
    print(f"[start] channels={len(CHANNELS)} state_keys={list(state.keys())}", flush=True)

    for label, channel in CHANNELS:
        try:
            posts = fetch_posts(channel)
        except Exception as e:
            print(f"[{channel}] fetch error: {e}", flush=True)
            continue

        print(f"[{channel}] fetched={len(posts)}", flush=True)
        if not posts:
            continue

        history = list(state.get(channel, []))
        seen = set(history)

        if channel not in state:
            state[channel] = [msg_id for msg_id, _ in posts][-50:]
            changed = True
            print(f"[{channel}] baseline saved", flush=True)
            continue

                    for msg_id, latest in posts:
                if msg_id in seen:
                    continue
                clean_text = re.sub(
                    r"(?:https?://|t\.me/|ara\.tv/|aje\.io/|aja\.me/)\S+",
                    "",
                    latest,
                ).strip()
                clean_text = re.sub(r"[ \t]{2,}", " ", clean_text)
                clean_text = re.sub(r"\n{3,}", "\n\n", clean_text)
                msg = f"عاجل | {clean_text[:1500]}"
                if send_telegram(msg):
                    history.append(msg_id)
                    seen.add(msg_id)
                    changed = True
                    print(f"[{channel}] sent={msg_id}", flush=True)

            state[channel] = history[-50:]

    if changed:
        save_state(state)
        print("[state] saved", flush=True)
    else:
        print("[state] no changes", flush=True)


if __name__ == "__main__":
    main()
