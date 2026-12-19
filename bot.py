import os
import requests
import pandas as pd
import ta
from telegram import Bot

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

bot = Bot(token=TOKEN)

def analyze():
    return "ПРОПУСК"

async def main():
    await bot.send_message(
        chat_id=CHAT_ID,
        text="🤖 BINARIUM SIGNAL\n"
             "💱 EUR/USD\n"
             "📊 Сигнал: ПРОПУСК\n"
             "⏱ Экспирация: 1 минута\n"
             "🧪 Тестовый режим"
    )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
