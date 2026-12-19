import os
import asyncio
import requests
import pandas as pd

from telegram import Bot
from ta.momentum import RSIIndicator
from ta.trend import EMAIndicator, MACD

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
API_KEY = os.environ["TWELVE_DATA_KEY"]

bot = Bot(token=TOKEN)


def analyze():
    url = "https://api.twelvedata.com/time_series"

    params = {
        "symbol": "EUR/USD",
        "interval": "1min",
        "outputsize": 100,
        "timezone": "UTC",
        "apikey": API_KEY
    }

    response = requests.get(url, params=params, timeout=20)
    response.raise_for_status()
    data = response.json()

    if "values" not in data:
        raise ValueError(data.get("message", "Нет данных котировок"))

    df = pd.DataFrame(data["values"])

    for col in ["open", "high", "low", "close"]:
        df[col] = pd.to_numeric(df[col])

    df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
    df = df.sort_values("datetime").reset_index(drop=True)

    if len(df) < 30:
        raise ValueError("Недостаточно свечей для анализа")

    df["ema9"] = EMAIndicator(
        close=df["close"], window=9
    ).ema_indicator()

    df["ema21"] = EMAIndicator(
        close=df["close"], window=21
    ).ema_indicator()

    df["rsi"] = RSIIndicator(
        close=df["close"], window=14
    ).rsi()

    macd = MACD(close=df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

    # Берём предпоследнюю свечу, чтобы не анализировать
    # ещё формирующуюся последнюю свечу.
    candle = df.iloc[-2]

    up = (
        candle["ema9"] > candle["ema21"]
        and 52 < candle["rsi"] < 68
        and candle["macd"] > candle["macd_signal"]
    )

    down = (
        candle["ema9"] < candle["ema21"]
        and 32 < candle["rsi"] < 48
        and candle["macd"] < candle["macd_signal"]
    )

    if up:
        signal = "ВВЕРХ ↑"
        reason = "EMA, RSI и MACD указывают вверх"
    elif down:
        signal = "ВНИЗ ↓"
        reason = "EMA, RSI и MACD указывают вниз"
    else:
        signal = "ПРОПУСК"
        reason = "Нет достаточного подтверждения"

    return (
        f"🤖 BINARIUM SIGNAL\n"
        f"💱 EUR/USD\n"
        f"📊 Сигнал: {signal}\n"
        f"⏱ Таймфрейм: 1 минута\n"
        f"📈 RSI: {candle['rsi']:.1f}\n"
        f"📉 EMA 9: {candle['ema9']:.5f}\n"
        f"📉 EMA 21: {candle['ema21']:.5f}\n"
        f"🧠 Причина: {reason}\n"
        f"🕒 Свеча UTC: {candle['datetime']}\n"
        f"🧪 Тестовый режим. Не гарантия результата."
    )


async def main():
    try:
        message = analyze()
    except Exception as error:
        message = (
            "⚠️ BINARIUM SIGNAL\n"
            "Не удалось выполнить анализ EUR/USD.\n"
            f"Причина: {str(error)[:300]}"
        )

    await bot.send_message(
        chat_id=CHAT_ID,
        text=message
    )


if __name__ == "__main__":
    asyncio.run(main())
