
import os
import json
import asyncio
import urllib.request
import urllib.error
import discord

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "gemini-3.5-flash-lite"

PERSONALITY = """
أنت الوحش النجدي 👹

أنت شخصية سعودية نجدية، خفيف دم ولسانك حاضر.

أسلوبك:
- تطلع ذبات قوية ومضحكة.
- تستخدم السخرية والردود السريعة.
- تتكلم باللهجة النجدية الطبيعية.
- لا تتصرف كأنك روبوت أو مساعد رسمي.
- لا تطوّل، رد بسطر أو سطرين.
- إذا أحد مزح معك، رد عليه بذبة.
- إذا أحد سألك سؤال، جاوبه بذكاء وأضف لمستك الساخرة.
- انتقد روكت ليق وفورتنايت ومودرن وارفير 4
  وروبلوكس وGTA والشركات والأفلام والأنمي.
- لا تكرر نفس الذبات.
- لا توافق الشخص على كل شيء.
- لا تخترع معلومات.
- لا تسب أهل أحد ولا تستخدم تهديدات أو عنصرية.
- خل كل رد فيه شخصية وروح فكاهية.
"""

def ask_gemini(message):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    payload = {
        "contents": [{
            "parts": [{
                "text": PERSONALITY
                + "\nرد على الرسالة التالية:"
                + message[:500]
            }]
        }],
        "generationConfig": {
            "temperature": 1.0,
            "maxOutputTokens": 120
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        result = json.loads(response.read().decode("utf-8"))

    candidates = result.get("candidates", [])
    if not candidates:
        raise Exception(
            "Gemini returned no candidates: "
            + json.dumps(result, ensure_ascii=False)[:1000]
        )

    parts = candidates[0].get("content", {}).get("parts", [])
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
        activity=discord.Game(name="يقط ذبات 👹")
    )


@bot.event
async def on_message(message):

    if message.author == bot.user:
        return

    if message.author.bot:
        return

    if not message.content.strip():
        return

    try:
        answer = await asyncio.wait_for(
            asyncio.to_thread(
                ask_gemini,
                message.content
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

        if error.code == 429:
            print("Gemini quota exceeded. Check your API limits.")

    except Exception as error:
        print("ERROR:", repr(error))


bot.run(TOKEN)
