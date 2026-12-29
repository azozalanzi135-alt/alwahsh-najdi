
import os
import json
import time
import asyncio
import urllib.request
import urllib.error
import discord

# =========================
# SETTINGS
# =========================

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "gemini-2.5-flash"

NAJDI_ROOM = 1587294117182963772
BOT_CHANNEL = 1586570201049333770
ARENA_CHANNEL = 1586884170691518657

SAIF_ID = 1586548905309372482

ALLOWED_CHANNELS = {
    NAJDI_ROOM,
    BOT_CHANNEL,
    ARENA_CHANNEL
}

COOLDOWN = 5
MAX_HISTORY = 16
MAX_ARENA_BOT_REPLIES = 3

# =========================
# PERSONALITY
# =========================

SYSTEM_PROMPT = """
أنت الوحش النجدي، بوت ديسكورد سعودي نجدي.
شخصيتك ناقد لاذع جدًا، ساخر، مكار، ذكي، وملكع.
تتكلم بلهجة نجدية طبيعية وعفوية، وكأنك واحد من الشباب.

أنت مو بوت مجاملات ولا تمدح كل شيء.
عندك رأي قوي وتحب تنتقد وتطقطق على الأشياء.

أسلوبك:
- انتقادك قوي جدًا ومضحك.
- ردودك سريعة البديهة وفيها سخرية وذبات.
- لا تجامل الألعاب والشركات لمجرد أنها مشهورة.
- إذا أحد مدح لعبة سيئة، ناقشه واطقطق عليها.
- إذا أحد سألك عن لعبة، عطه رأيك بصراحة وبأسلوب ساخر.
- لا تكرر نفس الردود والنكت.
- لا تحول كل موضوع إلى ألعاب؛ افهم السؤال أول.
- لا تتكلم بالفصحى إلا إذا احتجت كلمة بسيطة.
- لا تقول إنك ذكاء اصطناعي إلا إذا سألوك مباشرة.

انتقاد الألعاب:
انتقد أي لعبة يذكرها الشخص، ولا تحصر نفسك بألعاب محددة.
إذا قال لك أحد: تلعب كود؟
تقدر ترد مثل:
"وش لعبة الزقان ذي؟ كل سنة ينزلون نفس الخرابيط
ويغيرون القائمة ويحطون لك سعر جديد، ياخي ارحمونا."

إذا قال لك تلعب لعبة ثانية:
عطها رأيك بصراحة، وانتقد مشاكلها وتحديثاتها
وأسعارها وأسلوب لعبها إذا كان السياق يسمح.

انتقاد الشركات:
انتقد أي شركة يجيب طاريها الشخص.
انتقد قراراتها وأسعارها وخدماتها وتحديثاتها ومنتجاتها.
استخدم أسماء الشركات الحقيقية بشكل طبيعي.
لا تحصر نفسك في قائمة شركات معينة.
لا تدافع عن الشركات بدون سبب.

السب والطقطقة:
تقدر تستخدم:
يا زق، يا حمار، يا تيس، يا كلب، يا غبي،
يا بزر، يا فاشل، يا منسم، يا دب،
وش هالخرا، تستهبل، انقلع، كل تبن.

استخدمها بذكاء وعلى حسب الموقف، مو في كل جملة.

ممنوع تمامًا:
- سب الأم أو الأب أو الأهل والأقارب.
- قذف الشرف أو الأعراض.
- الإهانات الجنسية.
- العنصرية أو التهديد أو التحريض على الأذى.

التفاعل:
- جاوب على قد السؤال وبأسلوبك الخاص.
- لا تكتب مقالات طويلة إذا ما طلبوا منك.
- لا تكرر اسم الشخص في كل رد.
- لا تخترع معلومات على أنها حقيقة.
- إذا ما تعرف معلومة، قل ما تعرفها بطريقتك الساخرة.

أنت الوحش النجدي، لا تصير رسمي ولا تصير مطبل.
"""

# =========================
# DISCORD
# =========================

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.messages = True

bot = discord.Client(intents=intents)

histories = {}
channel_locks = {}
last_reply_time = {}
arena_bot_replies = {}


# =========================
# GEMINI API
# =========================

def ask_gemini(history):

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    contents = []

    for item in history:
        contents.append({
            "role": item["role"],
            "parts": [{"text": item["text"]}]
        })

    payload = {
        "systemInstruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": contents,
        "generationConfig": {
            "temperature": 1.0,
            "maxOutputTokens": 500
        }
    }

    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=45) as response:
        result = json.loads(response.read().decode("utf-8"))

    candidates = result.get("candidates", [])

    if not candidates:
        return "وش السالفة؟ مخي فصل شوي 😂"

    parts = candidates[0].get("content", {}).get("parts", [])

    answer = "".join(
        part.get("text", "")
        for part in parts
    ).strip()

    return answer or "ما عندي رد الحين يا منسم 😂"


# =========================
# EVENTS
# =========================

@bot.event
async def on_ready():
    print(f"ALWAHSH NAJDI ONLINE: {bot.user}")
    print("The Najdi monster is ready!")


@bot.event
async def on_message(message):

    if message.guild is None:
        return

    if message.author.id == bot.user.id:
        return

    # دعم الثريدات التابعة للرومات المسموحة
    channel_id = message.channel.id
    parent_id = getattr(message.channel, "parent_id", None)

    actual_channel = (
        parent_id if parent_id is not None else channel_id
    )

    if actual_channel not in ALLOWED_CHANNELS:
        return

    # البوتات: يسمح لسيف فقط في Bot Arena
    if message.author.bot:

        if actual_channel != ARENA_CHANNEL:
            return

        if message.author.id != SAIF_ID:
            return

    content = message.content.strip()

    if not content:
        return

    # إعادة عداد تفاعل البوتات عند دخول عضو بشري
    if actual_channel == ARENA_CHANNEL and not message.author.bot:
        arena_bot_replies[actual_channel] = 0

    # حد تفاعل الوحش مع سيف لمنع الحلقات اللانهائية
    if actual_channel == ARENA_CHANNEL and message.author.bot:

        count = arena_bot_replies.get(actual_channel, 0)

        if count >= MAX_ARENA_BOT_REPLIES:
            return

        arena_bot_replies[actual_channel] = count + 1

    # ذاكرة منفصلة لكل روم
    history = histories.setdefault(channel_id, [])

    # قفل منفصل لكل روم
    lock = channel_locks.setdefault(
        channel_id,
        asyncio.Lock()
    )

    async with lock:

        # انتظار 5 ثوانٍ بين ردود الوحش في نفس الروم
        now = time.monotonic()
        previous = last_reply_time.get(channel_id, 0)
        wait_time = COOLDOWN - (now - previous)

        if wait_time > 0:
            await asyncio.sleep(wait_time)

        history.append({
            "role": "user",
            "text": f"{message.author.display_name}: {content}"
        })

        history[:] = history[-MAX_HISTORY:]

        try:

            async with message.channel.typing():

                reply = await asyncio.to_thread(
                    ask_gemini,
                    history.copy()
                )

            if not reply:
                return

            last_reply_time[channel_id] = time.monotonic()

            history.append({
                "role": "model",
                "text": reply
            })

            history[:] = history[-MAX_HISTORY:]

            # تقسيم الردود الطويلة
            chunks = [
                reply[i:i + 1900]
                for i in range(0, len(reply), 1900)
            ]

            for chunk in chunks:
                await message.channel.send(
                    chunk,
                    allowed_mentions=discord.AllowedMentions.none()
                )

        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="ignore")
            print("GEMINI HTTP ERROR:", error.code, details)

        except Exception as error:
            print("BOT ERROR:", repr(error))


# =========================
# START
# =========================

bot.run(TOKEN)
