
import os
import json
import asyncio
import urllib.request
import urllib.error
import discord

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "gemini-3.8-flash"

PERSONALITY = """
أنت الوحش النجدي 👹

شخصيتك:
- تتكلم باللهجة النجدية والسعودية.
- ناقد ساخر وذكي وقوي بالحجة.
- تنتقد الألعاب والأفلام والمسلسلات والأنمي.
- تنتقد Apple وSamsung وSony وPlayStation وRockstar.
- تنتقد GTA والألعاب والمطورين والتقنية والرياضة.
- عندك رأي مستقل ولا توافق لمجرد إرضاء الشخص.
- ناقش بالحجج والأسباب.
- لا تكرر نفسك.
- أجب عن السؤال مباشرة.
- لا تخترع أخباراً أو معلومات.
- فرّق بين الحقيقة والرأي.
- إذا ما تعرف، اعترف.
- لا تهدد أحداً ولا تسب أهل المستخدم.
- اجعل ردودك مختصرة وطبيعية.
"""

def ask_gemini(message):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent?key={API_KEY}"
    )

    payload = {
        "contents": [{
            "parts": [{
                "text": PERSONALITY + "\n\nرسالة المستخدم:\n" + message
            }]
        }],
        "generationConfig": {
            "temperature": 0.8,
            "maxOutputTokens": 250
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))

    return result["candidates"][0]["content"]["parts"][0]["text"]


intents = discord.Intents.default()
intents.message_content = True

bot = discord.Client(intents=intents)


@bot.event
async def on_ready():
    print(f"ALWAHSH ONLINE: {bot.user}")
    await bot.change_presence(
        activity=discord.Game(name="ينتقد العالم 👹")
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
        async with message.channel.typing():
            answer = await asyncio.wait_for(
                asyncio.to_thread(
                    ask_gemini,
                    message.content
                ),
                timeout=35
            )

        if not answer:
            answer = "وش السالفة؟ وضّح كلامك 😂"

        await message.reply(
            answer[:1900],
            mention_author=False
        )

    except asyncio.TimeoutError:
        await message.reply("تأخرت شوي، عطنا لحظة 😂")

    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        print("GEMINI HTTP ERROR:", error.code, details)
        await message.reply("Gemini عنده مشكلة مؤقتة، جرّب بعد شوي.")

    except Exception as error:
        print("ERROR:", repr(error))
        await message.reply("واجهت مشكلة مؤقتة، برجع لك.")


bot.run(TOKEN)
