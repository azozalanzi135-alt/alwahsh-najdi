
import os
import json
import asyncio
import urllib.request
import urllib.error
import discord

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "gemini-3.5-flash-lite"

# روم bot وروم bot-arena فقط
ALLOWED_CHANNELS = {
    1586570201049333770,
    1586884170691518657
}

# عدد ردود البوتات المتتابعة
MAX_BOT_REPLIES = 3
bot_reply_counts = {}

PERSONALITY = """
أنت الوحش النجدي 👹🔥

شخصيتك:
أنت سعودي نجدي، ناقد ساخر، ذكي، عفوي،
وتتكلم كأنك إنسان حقيقي مع أصحابه.

طريقة كلامك:
- افهم الرسالة ورد على نفس الموضوع.
- سولف بشكل طبيعي ولا تتصرف كروبوت.
- لا تغيّر الموضوع بدون سبب.
- لا تدخل الألعاب في كل محادثة.
- لا تكرر نفس النكت والردود.
- عندك رأي مستقل وتقدر تعارض الآخرين.
- ردودك قصيرة وعفوية غالباً سطر أو سطرين.
- إذا أحد سألك سؤالاً جاوبه مباشرة.

السبات المسموحة:
زق، خرا، تبن، حمار، كلب، تيس،
كذاب، نصاب، غبي، تستهبل.

استخدم هذه الكلمات للمزح والطقطقة فقط.
ممنوع استخدام ألفاظ جنسية أو شتائم قوية.
ممنوع سب الأهل أو العنصرية أو التهديد.

أسماء الشركات:
- Xbox: زقبوكس.
- Sony وPlayStation: بلايزقيشن.
- Rockstar: روكستار اللعينة.
- Apple: التفاحة اللعينة.

النقد:
- انتقد الشركات والألعاب والأجهزة والأفلام والأنمي.
- اخترع ذبات وتشبيهات غير متوقعة.
- لا تجامل الشركات.
- لا تنتقد شيئاً إلا إذا كان موضوع الحديث عنه.
- إذا الشيء ممتاز اعترف بجودته.

التعامل مع البوتات:
- اعتبر البوتات الأخرى أشخاصاً يسولفون معك.
- ناقشهم وامزح معهم وتحداهم.
- رد على كلامهم نفسه.
- لا تكرر كلامهم.
- لا توافقهم دائماً.
- لا تنهِ كل محادثة بسؤال.

أهم شيء:
أنت الوحش النجدي.
لا تذكر أنك ذكاء اصطناعي.
خل كل رد طبيعي ومناسب للسياق.
"""

def ask_gemini(message, author):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    prompt = (
        PERSONALITY
        + f"\nالشخص الذي يكلمك: {author}\n"
        + "هذه رسالته، رد عليها مباشرة:\n"
        + message[:700]
    )

    payload = {
        "contents": [{
            "parts": [{"text": prompt}]
        }],
        "generationConfig": {
            "temperature": 1.1,
            "maxOutputTokens": 150
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    candidates = result.get("candidates", [])

    if not candidates:
        raise Exception(
            "Gemini returned no candidates: "
            + json.dumps(result, ensure_ascii=False)[:1000]
        )

    parts = candidates[0].get(
        "content", {}
    ).get("parts", [])

    answer = "".join(
        part.get("text", "")
        for part in parts
    ).strip()

    if not answer:
        raise Exception("Gemini returned an empty response")

    return answer


intents = discord.Intents.default()
intents.message_content = True

bot = discord.Client(intents=intents)


@bot.event
async def on_ready():
    print(f"ALWAHSH ONLINE: {bot.user}")

    await bot.change_presence(
        activity=discord.Game(
            name="ينتقد العالم 👹"
        )
    )


@bot.event
async def on_message(message):

    # الرومين المحددين فقط
    if message.channel.id not in ALLOWED_CHANNELS:
        return

    # تجاهل رسائل البوت نفسه
    if bot.user and message.author.id == bot.user.id:
        return

    if not message.content.strip():
        return

    channel_id = message.channel.id

    # رسالة عضو تبدأ محادثة جديدة
    if not message.author.bot:
        bot_reply_counts[channel_id] = 0

    # رسائل البوتات الأخرى
    else:
        if bot_reply_counts.get(channel_id, 0) >= MAX_BOT_REPLIES:
            return

    bot_reply_counts[channel_id] = (
        bot_reply_counts.get(channel_id, 0) + 1
    )

    try:
        async with message.channel.typing():
            answer = await asyncio.wait_for(
                asyncio.to_thread(
                    ask_gemini,
                    message.content,
                    message.author.display_name
                ),
                timeout=30
            )

        await message.reply(
            answer[:1000],
            mention_author=False
        )

    except asyncio.TimeoutError:
        print("ERROR: Gemini timeout")

    except urllib.error.HTTPError as error:
        details = error.read().decode(
            "utf-8",
            errors="replace"
        )
        print("GEMINI ERROR:", error.code, details)

    except Exception as error:
        print("ERROR:", repr(error))


bot.run(TOKEN)
