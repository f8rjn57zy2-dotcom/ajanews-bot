import os
import re
import urllib.request
import urllib.parse

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
SOURCE_CHANNEL = "AJArabic"

def fetch_latest_aj_posts():
    url = f"https://t.me/s/{SOURCE_CHANNEL}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    messages = re.findall(
        r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
        html,
        flags=re.S,
    )
    cleaned = []
    for m in messages[-10:]:
        text = re.sub(r"<br\s*/?>", "\n", m)
        text = re.sub(r"<[^>]+>", "", text)
        text = text.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text and len(text) <= 280:
            cleaned.append(text)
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
        return resp.read().decode("utf-8")

def main():
    posts = fetch_latest_aj_posts()
    if not posts:
        return
    latest = posts[-1]
    msg = f"📰 خبر قصير (الجزيرة)\n\n{latest}"
    send_telegram(msg)

if __name__ == "__main__":
    main()
