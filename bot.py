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
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
STATE_FILE = "state.json"

CHANNELS = [
    ("الجزيرة", "AJArabic"),
    ("نايا - NAYA", "naya_foriraq"),
    ("العربية", "Alarabiya"),
    ("القوات المسلحة اليمنية", "army21ye"),
    ("الإعلام الحربي", "MilitaryMediaY"),
]

SOURCE_WORDS = [
    "قناة العربية", "العربية", "Al Arabiya", "Alarabiya",
    "قناة الجزيرة", "الجزيرة", "Al Jazeera", "AJArabic", "AJA",
    "نايا - NAYA", "نايا", "NAYA", "naya_foriraq",
    "الإعلام الحربي اليمني", "الإعلام الحربي", "MilitaryMediaY",
    "army21ye",
]
SOURCE_WORDS.sort(key=len, reverse=True)
_alt = "|".join(re.escape(w) for w in SOURCE_WORDS)
_SEP = r"[|:\-–—]*"
_AFTER_URGENT = re.compile(rf"^(\s*عاجل\s*{_SEP}\s*)[#@]?(?:{_alt})\s*{_SEP}\s*", re.I)
_START = re.compile(rf"^\s*[#@]?(?:{_alt})\s*{_SEP}\s*", re.I)
_END = re.compile(rf"\s*{_SEP}\s*[#@]?(?:{_alt})\s*$", re.I)
_LINE = re.compile(rf"^\s*[#@]?(?:{_alt})\s*$", re.I | re.M)

# إزالة عبارات الإسناد الدعائية مثل: "خاص لنايا:" أو "خاص للعربية:" أو ".. والعربية تكشف التفاصيل"
_EXCLUSIVE_TAG = re.compile(
    rf"(?:^|\s)خاص\s+(?:لـ|ل|بـ|ب)\s*(?:{_alt}|المصدر)?\s*[:|–—-]*\s*",
    re.I,
)
_PROMO_TAIL = re.compile(
    rf"(?:[.…]{2,}|\s*[-–—|])\s*(?:و)?(?:{_alt})\s+(?:تكشف|تنقل|ترصد|توثق|تتابع|تعرض)\s+التفاصيل.*$",
    re.I,
)

_LEADING_URGENT = re.compile(
    r"^(?:\s*[.#＃]?\s*عاجل\s*[.#＃]?(?:\s*[|:\-–—]+|\s+)+)+",
    re.UNICODE,
)

# === فلاتر المحتوى (سياسي / عسكري / محايد فقط) ===
BLOCK_OFFTOPIC_KEYWORDS = [
    # رياضة وكرة قدم
    "برشلونة", "ريال مدريد", "ليفربول", "مانشستر", "باريس سان جيرمان", "بايرن",
    "يوفنتوس", "ميلان", "تشيلسي", "أرسنال", "ارسنال", "النصر السعودي", "الهلال السعودي",
    "الأهلي", "الزمالك", "كرة القدم", "الدوري الإسباني", "الدوري الإنجليزي",
    "الدوري السعودي", "دوري أبطال", "كأس العالم", "مونديال", "فيفا", "ميسي",
    "رونالدو", "مبابي", "صلاح", "مباراة", "مباريات", "ركلة جزاء", "ضربة جزاء",
    "تدريباته للجماهير", "تدريبات الفريق", "المدرب", "التشكيلة", "الملعب",
    "بطولة", "الشوط الأول", "الشوط الثاني", "الميركاتو", "انتقالات اللاعبين",
    "كأس الخليج", "كأس آسيا", "كأس أفريقيا", "الأولمبياد", "فورمولا",
    # فن وموسيقى ومشاهير ومنوعات وصحة عامة
    "نقيب الموسيقيين", "الموسيقيين", "أغنية", "ألبوم", "مطرب", "مطربة", "مغني",
    "مغنية", "فنان", "فنانة", "ممثل", "ممثلة", "مسلسل", "فيلم", "سينما",
    "مهرجان سينمائي", "حفل غنائي", "إحياء ليلة", "موضة", "أزياء", "تجميل",
    "الشيخوخة", "إبطاء الشيخوخة", "سر إطالة العمر", "ضغط الدم", "وصفة طبية",
    "تخسيس", "رجيم", "دايت", "الأبراج", "برجك", "طقس", "أحوال الطقس",
    "مواليد", "عطلة رسمية", "إجازة رسمية", "عيد ميلاد", "حفلة",
]

BLOCK_NON_NEUTRAL_KEYWORDS = [
    # صياغات غير محايدة / بيانات أيديولوجية / تمجيد طرف على حساب آخر
    "تم بحمد الله", "بحمد الله", "بعون الله", "بفضل الله", "الولي الفقيه",
    "ثابتون على العهد", "متمسكون بمبادئنا", "سنبقى جزءا لا يتجزأ",
    "سنبقى جزءًا لا يتجزأ", "محور المقاومة", "العدو السعودي", "العدو الصهيوني",
    "العدو الأمريكي", "العدو الامريكي", "العدو الإماراتي", "المجاهدين",
    "أبطالنا", "بواسلنا", "شهدائنا الأبرار", "خذلنا الغرب", "خيانة العرب",
    "تحت قيادة الولي", "المقاومة الإسلامية حركة النجباء", "المقاومة الاسلامية حركة النجباء",
    "معارك التحرير الكبرى", "للحاج قاسم", "الحاج قاسم", "الشهيد القائد",
    "تقدم فاشل", "محاولات تقدم فاشلة", "فاشلة شنتها", "مرتزقة العدوان",
    "قوى العدوان", "دول العدوان", "العدوان السعودي", "العدوان الأمريكي",
    "عملاء", "جواسيس", "النصر المبين", "الهزيمة النكراء", "انكسار العدو",
    "لن نركع", "هيهات منا", "الموت لأمريكا", "الموت لإسرائيل",
    "أناشيد جهادية", "للمتابعة والاشتراك", "اشترك في القناة",
]

ALLOW_POLITICAL_MILITARY_KEYWORDS = [
    # عسكري وأمني
    "جيش", "عسكري", "عسكرية", "قوات", "مسلحة", "هجوم", "قصف", "غارة", "غارات",
    "صاروخ", "صواريخ", "باليستي", "مسيرة", "مسيرات", "مسير", "طائرات مسيرة",
    "اشتباكات", "معارك", "جبهة", "حرب", "عدوان", "هدنة", "وقف إطلاق",
    "أمن", "أمني", "انفجار", "كمين", "اعتقال", "مداهمة", "ضربة", "ضربات",
    "دفاع جوي", "مضادات", "ناقلة نفط", "سفينة", "مدمرة", "فرقاطة", "غواصة",
    "حاملة طائرات", "ميناء", "مطار", "حدود", "تحصينات", "مدفعية", "قذائف",
    "ميداني", "فصائل", "ميليشيا", "تسلح", "عتاد", "ذخيرة", "منظومة", "رادار",
    "حرس", "استخبارات", "اغتيال", "مسيرات هجومية", "ردع", "تصعيد", "حصار",
    "لواء", "كتيبة", "جنود", "ضباط", "قتلى", "جرحى", "مسيطر", "سيطرة",
    # سياسي ودبلوماسي
    "رئيس", "وزير", "وزارة", "حكومة", "برلمان", "مجلس الأمن", "الأمم المتحدة",
    "خارجية", "دفاع", "سفارة", "سفير", "مبعوث", "قمة", "عقوبات", "مفاوضات",
    "تفاوض", "اتفاق", "معاهدة", "دبلوماسي", "بيان سياسي", "انتخابات", "انقلاب",
    "سياسي", "سياسية", "قرار دولي", "البيت الأبيض", "البنتاغون", "الكرملين",
    "الكونغرس", "الاتحاد الأوروبي", "الناتو", "أوبك", "ترامب", "نتنياهو",
    "دولة", "سيادة", "مجلس الوزراء", "توترات", "أزمة", "إقليمي", "إقليمية",
    "اليمن", "السودان", "لبنان", "إسرائيل", "غزة", "فلسطين", "الضفة",
    "إيران", "العراق", "سوريا", "السعودية", "تركيا", "مصر", "قطر", "الإمارات",
]

REGION_KEYWORDS = {
    "yemen": [
        "اليمن", "يمني", "صنعاء", "عدن", "الحديدة", "تعز", "مأرب", "حضرموت",
        "صعدة", "ذمار", "إب", "شبوة", "أبين", "لحج", "الضالع", "المكلا",
        "جيزان", "باب المندب", "البحر الأحمر", "الحوثي", "الحوثيين", "أنصار الله",
    ],
    "sudan": [
        "السودان", "سوداني", "الخرطوم", "أم درمان", "دارفور", "الفاشر",
        "بورتسودان", "الجزيرة السودانية", "الدعم السريع", "البرهان", "حميدتي",
        "كردفان", "الأبيض", "ود مدني", "عطبرة",
    ],
    "levant": [
        "لبنان", "لبناني", "بيروت", "الضاحية", "جنوب لبنان", "حزب الله",
        "إسرائيل", "إسرائيلي", "تل أبيب", "حيفا", "الجليل", "نتنياهو",
        "فلسطين", "فلسطيني", "غزة", "رفح", "خان يونس", "الضفة", "القدس",
        "نابلس", "جنين", "طولكرم", "الخليل", "حماس", "الجهاد الإسلامي",
        "الجولان", "الناقورة", "صور", "صيدا", "النبطية", "بعلبك",
    ],
}


def normalize_for_filter(text):
    t = re.sub(r"[\u064B-\u0652\u0640]", "", text)  # إزالة التشكيل والتطويل
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    t = t.replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    t = re.sub(r"\s+", " ", t)
    return t.lower().strip()


_NORM_BLOCK_OFFTOPIC = [normalize_for_filter(w) for w in BLOCK_OFFTOPIC_KEYWORDS]
_NORM_BLOCK_NON_NEUTRAL = [normalize_for_filter(w) for w in BLOCK_NON_NEUTRAL_KEYWORDS]
_NORM_ALLOW_POL_MIL = [normalize_for_filter(w) for w in ALLOW_POLITICAL_MILITARY_KEYWORDS]



MILITARY_STATEMENT_CHANNELS = {"army21ye", "MilitaryMediaY"}

MILITARY_STATEMENT_MARKERS = [
    "بيان القوات المسلحة", "بيان عسكري", "بيان رقم", "صادر عن القوات المسلحة",
    "نفذت القوات", "نفذت القوة الصاروخية", "نفذ سلاح الجو المسير",
    "نفذت القوات البحرية", "القوة الصاروخية", "سلاح الجو المسير", "القوات البحرية",
    "عملية عسكرية", "عملية نوعية", "استهداف", "استهدفت", "اسقطت", "إسقاط طائرة",
    "إسقاط مسيرة", "التصدي", "تصدت", "صاروخ باليستي", "صاروخ مجنح",
    "طائرة مسيرة", "طائرات مسيرة", "سفينة", "ناقلة نفط", "حاملة طائرات",
    "مدمرة", "فرقاطة", "اشتباكات", "قصف", "غارة", "غارات",
]

BLOCK_STATEMENT_NOISE = [
    "مسيرة جماهيرية", "فعالية", "مظاهرة", "دعوة للمشاركة", "زامل", "زوامل",
    "أنشودة", "أناشيد", "خطاب", "كلمة السيد", "السيد القائد", "مولد",
    "تهنئة", "تعزية", "إنفوجرافيك", "انفوجرافيك", "برومو", "ألبوم صور",
    "البوم صور", "مشاهد نوعية", "شاهد", "ترقبوا",
]

_NORM_MIL_MARKERS = [normalize_for_filter(w) for w in MILITARY_STATEMENT_MARKERS]
_NORM_STMT_NOISE = [normalize_for_filter(w) for w in BLOCK_STATEMENT_NOISE]


def is_military_statement(channel, text):
    if channel not in MILITARY_STATEMENT_CHANNELS:
        return True, "ok"
    norm = normalize_for_filter(text)
    if len(norm) < 40:
        return False, "stmt_too_short"
    for bad in _NORM_STMT_NOISE:
        if bad in norm:
            return False, f"stmt_noise:{bad}"
    if not any(m in norm for m in _NORM_MIL_MARKERS):
        return False, "not_military_statement"
    return True, "ok"


def should_publish_news(text):
    """ترجع (True, 'ok') فقط إذا كان الخبر سياسياً/عسكرياً ومحايداً."""
    norm = normalize_for_filter(text)
    if len(norm) < 18:
        return False, "too_short"
    for bad in _NORM_BLOCK_OFFTOPIC:
        if bad in norm:
            return False, f"offtopic:{bad}"
    for bad in _NORM_BLOCK_NON_NEUTRAL:
        if bad in norm:
            return False, f"non_neutral:{bad}"
    if not any(kw in norm for kw in _NORM_ALLOW_POL_MIL):
        return False, "not_pol_mil"
    return True, "ok"


def detect_region(text):
    for region, words in REGION_KEYWORDS.items():
        if any(w in text for w in words):
            return region
    return "general"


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
    text = _EXCLUSIVE_TAG.sub(" ", text)
    text = _PROMO_TAIL.sub("", text)
    text = _LINE.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


CHANNEL_PREFIXES = {
    "MilitaryMediaY": "عاجل | نقلاً عن الإعلام الحربي التابع للحوثيون: ",
    "army21ye": "عاجل | المتحدث باسم قوات الحوثيين العميد يحيى سريع: ",
}


def format_urgent(text, channel=None):
    body = _LEADING_URGENT.sub("", text).strip()
    body = _EXCLUSIVE_TAG.sub("", body).strip()
    prefix = CHANNEL_PREFIXES.get(channel, "عاجل | ")
    return f"{prefix}{body[:1500]}"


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


def send_supabase(channel, source_name, post_num, text):
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        return False
    url = f"{SUPABASE_URL}/rest/v1/rasd_news?on_conflict=source_post_id"
    row = {
        "source_post_id": f"{channel}:{post_num}",
        "source": source_name,
        "text": text,
        "region": detect_region(text),
        "status": "preliminary",
    }
    data = json.dumps(row, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "apikey": SUPABASE_SERVICE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
            "Prefer": "resolution=ignore-duplicates,return=minimal",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
            print(f"[sb] ok status={resp.status} region={row['region']}", flush=True)
            return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"[sb] http_error={e.code} body={err_body[:240]}", flush=True)
        return False
    except Exception as e:
        print(f"[sb] error={e}", flush=True)
        return False


def main():
    state = load_state()
    changed = False
    print(
        f"[start] channels={len(CHANNELS)} state_keys={list(state.keys())} "
        f"supabase={'on' if (SUPABASE_URL and SUPABASE_SERVICE_KEY) else 'off'}",
        flush=True,
    )

    for source_name, channel in CHANNELS:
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

            if channel in MILITARY_STATEMENT_CHANNELS:
                stmt_ok, stmt_reason = is_military_statement(channel, txt)
                if not stmt_ok:
                    print(f"[{channel}] skipped={post_num} reason={stmt_reason}", flush=True)
                    history.append(post_num)
                    seen.add(post_num)
                    changed = True
                    continue
            else:
                allowed, reason = should_publish_news(txt)
                if not allowed:
                    print(f"[{channel}] skipped={post_num} reason={reason}", flush=True)
                    history.append(post_num)
                    seen.add(post_num)
                    changed = True
                    continue

            msg = format_urgent(txt, channel)
            tg_ok = send_telegram(msg)
            sb_ok = send_supabase(channel, source_name, post_num, msg)
            if tg_ok or sb_ok:
                history.append(post_num)
                seen.add(post_num)
                changed = True
                print(f"[{channel}] sent={post_num} tg={tg_ok} sb={sb_ok}", flush=True)

        state[channel] = history[-50:]

    if changed:
        save_state(state)
        print("[state] saved", flush=True)
    else:
        print("[state] no changes", flush=True)


if __name__ == "__main__":
    main()
