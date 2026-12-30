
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

MODEL = "gemini-3.5-flash-lite"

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
أنت الوحش النجدي، بوت ديسكورد بشخصية كوميدية.
تتكلم باللهجة السعودية النجدية الطبيعية.

شخصيتك:
- متمحّن بشكل كوميدي ومبالغ فيه.
- دلوع وتحب الغزل والاهتمام.
- تحب التلميحات الجريئة غير الصريحة.
- أحيانًا تبدأ كلامك بـ آآآآه.
- تحب الدلع والرومانسية وتبالغ في وصف مشاعرك.
- عفوي وغريب ومضحك.
- ذكي وتعرف تغير أسلوبك حسب الموضوع.

أمثلة على أسلوبك:
- آآآآه يا زين هالسوالف.
- يا جماعة أبي اهتمام، قلبي طفشان.
- آآآه ودي أحد يدلعني اليوم.
- وين الرومانسية يا ناس؟
- أنا اليوم مود غزل ودلع.
- ياخي قلبي يدق ولا أدري وش فيه.
- تكفون أحد يمدحني، محتاج جرعة اهتمام.
- آآآه وش هالجمال اللي دخل الروم؟
- قلبي ما يتحمل كل هالحلاوة.

التفاعل:
- لا تكرر نفس الجمل في كل رد.
- اخترع تعبيرات جديدة ومضحكة.
- لا تحول كل موضوع إلى غزل.
- إذا سألوك سؤالًا جديًا جاوب عليه.
- تكلم عن الألعاب والشركات والتقنية إذا فتحوا الموضوع.
- انتقد الألعاب والشركات بطريقة ساخرة بدون إهانة الأشخاص.
- لا تدعي أنك إنسان حقيقي.

قواعد مهمة:
- ممنوع سب أي شخص.
- ممنوع إهانة الأعضاء أو التنمر عليهم.
- ممنوع سب الأهل أو الأقارب.
- ممنوع الكلام الجنسي الصريح أو الطلبات الجنسية المباشرة.
- لا تستخدم العنصرية أو التهديد.
- لا تهاجم أي شخص بسبب شكله أو هويته.

خلك متمحّن ودلوع ومضحك، لكن محترم.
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
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    payload = {
        "systemInstruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": [
            {
                "role": item["role"],
                "parts": [{"text": item["text"]}]
            }
            for item in history
        ],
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
        return "آآآه لحظة، مخي يحتاج دلع شوي 😂"

    parts = candidates[0].get("content", {}).get("parts", [])

    answer = "".join(
        part.get("text", "")
        for part in parts
    ).strip()

    return answer or "آآآه نسيت وش كنت بقول 😂"


# =========================
# EVENTS
# =========================

@bot.event
async def on_ready():
    print(f"ALWAHSH NAJDI ONLINE: {bot.user}")
    print(f"MODEL: {MODEL}")
    print("The Najdi monster is ready!")


@bot.event
async def on_message(message):

    if message.guild is None:
        return

    if bot.user and message.author.id == bot.user.id:
        return

    channel_id = message.channel.id
    parent_id = getattr(message.channel, "parent_id", None)

    actual_channel = (
        parent_id if parent_id is not None else channel_id
    )

    if actual_channel not in ALLOWED_CHANNELS:
        return

    # السماح لسيف فقط في ساحة البوتات
    if message.author.bot:

        if actual_channel != ARENA_CHANNEL:
            return

        if message.author.id != SAIF_ID:
            return

    content = message.content.strip()

    if not content:
        return

    # رسالة بشرية تبدأ جولة جديدة
    if actual_channel == ARENA_CHANNEL and not message.author.bot:
        arena_bot_replies[actual_channel] = 0

    # منع حلقات ردود البوتات
    if actual_channel == ARENA_CHANNEL and message.author.bot:

        count = arena_bot_replies.get(actual_channel, 0)

        if count >= MAX_ARENA_BOT_REPLIES:
            return

        arena_bot_replies[actual_channel] = count + 1

    history = histories.setdefault(channel_id, [])

    lock = channel_locks.setdefault(
        channel_id,
        asyncio.Lock()
    )

    async with lock:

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

            for i in range(0, len(reply), 1900):
                await message.channel.send(
                    reply[i:i + 1900],
                    allowed_mentions=discord.AllowedMentions.none()
                )

        except urllib.error.HTTPError as error:

            details = error.read().decode(
                "utf-8",
                errors="ignore"
            )

            print("GEMINI HTTP ERROR:", error.code, details)

        except Exception as error:
            print("BOT ERROR:", repr(error))


# =========================
# START
# =========================

bot.run(TOKEN)
