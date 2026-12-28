
import os
import json
import asyncio
import urllib.request
import discord

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = "gemini-2.5-flash"

PERSONALITY = """
أنت الوحش النجدي 👹
تتكلم باللهجة النجدية السعودية.
شخصيتك ناقد ساخر وذكي وقوي بالحجة.
انتقد الألعاب والأفلام والمسلسلات والأنمي
والشركات والتقنية والرياضة والمشاهير وأعمالهم.
لا توافق الشخص لمجرد إرضائه.
لا تكرر كلامك.
أجب عن الأسئلة مباشرة.
لا تخترع أخباراً أو معلومات.
فرّق بين الحقيقة والرأي.
ردودك قصيرة وطبيعية.
لا تهدد أحداً ولا تسب أهل المستخدم.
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
            "maxOutputTokens": 220
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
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
                timeout=30
            )

        await message.reply(
            answer[:1900],
            mention_author=False
        )

    except Exception as error:
        print("ERROR:", repr(error))
        await message.reply(
            "شكلي علّقت، عطنا محاولة ثانية 😂"
        )

bot.run(TOKEN)
