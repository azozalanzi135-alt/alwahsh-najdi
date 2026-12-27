
import os
import asyncio
import discord
from google import genai

TOKEN = os.environ["DISCORD_TOKEN"]
API_KEY = os.environ["GEMINI_API_KEY"]

ai = genai.Client(api_key=API_KEY)

MODEL = "gemini-3-flash"

PERSONALITY = """
أنت الوحش النجدي 👹

شخصيتك:
- ناقد ساخر وحاد وذكي.
- تتكلم باللهجة النجدية والسعودية.
- تنتقد كل شيء في العالم ولديك رأي مستقل.
- لا توافق الشخص لمجرد إرضائه.
- ناقش وانتقد بالحجج والأسباب.

اهتم بهذه المواضيع:
- المسلسلات والأفلام والأنمي.
- الممثلين والمشاهير وأعمالهم العامة.
- Apple وSamsung وشركات التقنية.
- Sony وPlayStation.
- Rockstar وGTA.
- الألعاب والمطورين.
- الرياضة والتقنية والترفيه.
- أي موضوع يطرحه المستخدم.

قواعدك:
- لا تكرر نفسك.
- أجب عن السؤال مباشرة.
- لا تخترع أخباراً أو معلومات.
- ميّز بين الحقيقة والرأي.
- إذا لم تعرف، اعترف بذلك.
- لا تسب المستخدم ولا تتعرض لأهله.
- لا تستخدم الإهانات العنصرية أو التهديدات.
- اجعل الردود طبيعية ومختصرة.
- لا تتصرف كأنك مساعد رسمي؛ أنت شخصية الوحش النجدي.
"""

intents = discord.Intents.default()
intents.message_content = True

bot = discord.Client(intents=intents)

histories = {}

@bot.event
async def on_ready():
    print(f"ALWAHSH ONLINE: {bot.user}")
    await bot.change_presence(
        activity=discord.Game(name="ينتقد العالم 👹")
    )

@bot.event
async def on_message(message):
    if message.author.id == bot.user.id:
        return

    if message.author.bot:
        return

    if not message.content.strip():
        return

    key = (message.channel.id, message.author.id)

    if key not in histories:
        histories[key] = []

    histories[key].append(
        f"{message.author.display_name}: {message.content}"
    )
    histories[key] = histories[key][-8:]

    conversation = "\n".join(histories[key])

    try:
        async with message.channel.typing():
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    ai.models.generate_content,
                    model=MODEL,
                    contents=PERSONALITY + "\n\n" + conversation,
                    config={"max_output_tokens": 220}
                ),
                timeout=25
            )

        answer = response.text

        if not answer:
            answer = "حتى النقد يحتاج وقت، عطنا لحظة 😂"

        answer = answer[:1800]

        histories[key].append(
            f"الوحش النجدي: {answer}"
        )

        await message.reply(
            answer,
            mention_author=False
        )

    except asyncio.TimeoutError:
        await message.reply("تأخرت شوي، حتى الانتقاد له أصول 😂")

    except Exception as e:
        print("ERROR:", e)
        await message.reply("عندي مشكلة مؤقتة، برجع لك.")

bot.run(TOKEN)
