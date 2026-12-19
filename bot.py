from html.parser import HTMLParser
import html
import json
import os
import re
import unicodedata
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

SOURCE_WORDS = [
    "قناة العربية", "العربية", "Al Arabiya", "Alarabiya",
    "قناة الجزيرة", "الجزيرة", "Al Jazeera", "AJArabic", "AJA",
    "نايا - NAYA", "نايا", "NAYA", "naya_foriraq",
]
SOURCE_WORDS.sort(key=len, reverse=True)
_alt = "|".join(re.escape(w) for w in SOURCE_WORDS)
_SEP = r"[|:\-–—]*"
_AFTER_URGENT = re.compile(rf"^(\s*عاجل\s*{_SEP}\s*)[#@]?(?:{_alt})\s*{_SEP}\s*", re.I)
_START = re.compile(rf"^\s*[#@]?(?:{_alt})\s*{_SEP}\s*", re.I)
_END = re.compile(rf"\s*{_SEP}\s*[#@]?(?:{_alt})\s*$", re.I)
_LINE = re.compile(rf"^\s*[#@]?(?:{_alt})\s*$", re.I | re.M)

_LEADING_URGENT = re.compile(
    r"^(?:\s*[.#＃]?\s*عاجل\s*[.#＃]?(?:\s*[|:\-–—]+|\s+)+)+",
    re.UNICODE,
)


class TelegramPostsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.posts = []
        self._post_num = None
        self._post_depth = 0
        self._in_text = False
        self._text_depth = 0
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "div":
            data_post = attrs_dict.get("data-post", "")
            if data_post and self._post_num is None:
                m = re.search(r"/(\d+)$", data_post)
                if m:
                    self._post_num = m.group(1)
                    self._post_depth = 1
                    return
            elif self._post_num is not None:
                self._post_depth += 1

            classes = attrs_dict.get("class", "")
            if self._post_num is not None and not self._in_text:
                if "tgme_widget_message_text" in classes:
                    self._in_text = True
                    self._text_depth = 1
                    self._buf = []
                    return
            elif self._in_text:
                self._text_depth += 1

        if self._in_text and tag == "br":
            self._buf.append("\n")

    def handle_data(self, data):
        if self._in_text:
            self._buf.append(data)

    def handle_entityref(self, name):
        if self._in_text:
            self._buf.append(f"&{name};")

    def handle_charref(self, name):
        if self._in_text:
            self._buf.append(f"&#{name};")

    def handle_endtag(self, tag):
        if tag == "div":
            if self._in_text:
                self._text_depth -= 1
                if self._text_depth <= 0:
                    raw = html.unescape("".join(self._buf)).strip()
                    if self._post_num and raw:
                        self.posts.append((self._post_num, raw))
                    self._in_text = False
                    self._text_depth = 0
                    self._buf = []

            if self._post_num is not None:
                self._post_depth -= 1
                if self._post_depth <= 0:
                    self._post_num = None
                    self._post_depth = 0


def clean_news_text(text):
    text = re.sub(r"(?:https?://|t\.me/|ara\.tv/|aje\.io/|aja\.me/)\S+", "", text)
    out = []
    for ch in text:
        code = ord(ch)
        if code in (0x200D, 0xFE0E, 0xFE0F, 0x20E3, 0x200E, 0x200F):
            continue
        if unicodedata.category(ch) == "So":
            continue
        if 0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF or 0x1F1E6 <= code <= 0x1F1FF:
            continue
        out.append(ch)
    text = "".join(out)
    text = re.sub(r"[▪▸◾•●◆◇■□]+", " ", text)
    text = re.sub(r"(?<!\S)[#＃]عاجل\b", "", text)
    for _ in range(3):
        text = _AFTER_URGENT.sub(r"\1", text)
        text = _START.sub("", text)
        text = _END.sub("", text)
    text = _LINE.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def format_urgent(text):
    body = _LEADING_URGENT.sub("", text).strip()
    return f"عاجل | {body[:1500]}"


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
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept-Language": "ar,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_html = resp.read().decode("utf-8", errors="replace")

    parser = TelegramPostsParser()
    parser.feed(raw_html)
    deduped = {post_num: raw for post_num, raw in parser.posts}
    items = list(deduped.items())[-15:]
    cleaned = []
    for post_num, raw in items:
        txt = clean_news_text(raw)
        if txt:
            cleaned.append((post_num, txt))
    return cleaned


def send_telegram(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": "true"}
    ).encode("utf-8")
    req = urllib.request.Request(url, data=payload)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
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

    for _, channel in CHANNELS:
        try:
            posts = fetch_posts(channel)
        except Exception as e:
            print(f"[{channel}] fetch error: {e}", flush=True)
            continue

        print(f"[{channel}] fetched={len(posts)}", flush=True)
        if not posts:
            continue

        history = [str(x).split(":", 1)[0] for x in state.get(channel, [])]
        seen = set(history)

        if channel not in state:
            state[channel] = [p for p, _ in posts][-50:]
            changed = True
            print(f"[{channel}] baseline saved", flush=True)
            continue

        for post_num, txt in posts:
            if post_num in seen:
                continue
            msg = format_urgent(txt)
            if send_telegram(msg):
                history.append(post_num)
                seen.add(post_num)
                changed = True
                print(f"[{channel}] sent={post_num}", flush=True)

        state[channel] = history[-50:]

    if changed:
        save_state(state)
        print("[state] saved", flush=True)
    else:
        print("[state] no changes", flush=True)


if __name__ == "__main__":
    main()
