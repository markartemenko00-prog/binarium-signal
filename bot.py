import os
import json
import requests
import pandas as pd

from ta.trend import EMAIndicator, MACD
from ta.momentum import RSIIndicator


# =====================================
# НАСТРОЙКИ
# =====================================

TOKEN = os.getenv("TELEGRAM_TOKEN")
API_KEY = os.getenv("TWELVE_DATA_KEY")

PAIR = "EUR/USD"
INTERVAL = "1min"

STATE_FILE = "subscribers.json"

if not TOKEN:
    raise ValueError("TELEGRAM_TOKEN is missing")

if not API_KEY:
    raise ValueError("TWELVE_DATA_KEY is missing")

TG_URL = f"https://api.telegram.org/bot{TOKEN}"


# =====================================
# СОХРАНЕНИЕ ДАННЫХ
# =====================================

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            state = json.load(file)

        state.setdefault("subscribers", [])
        state.setdefault("last_candle", "")
        state.setdefault("last_update_id", 0)

        return state

    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "subscribers": [],
            "last_candle": "",
            "last_update_id": 0
        }


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


# =====================================
# TELEGRAM
# =====================================

def telegram(method, data=None):
    response = requests.post(
        f"{TG_URL}/{method}",
        json=data or {},
        timeout=30
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return result.get("result")


def send_message(chat_id, text, keyboard=False):
    data = {
        "chat_id": chat_id,
        "text": text
    }

    if keyboard:
        data["reply_markup"] = {
            "inline_keyboard": [
                [
                    {
                        "text": "🔎 Получить прогноз",
                        "callback_data": "get_forecast"
                    }
                ]
            ]
        }

    telegram("sendMessage", data)


def answer_callback(callback_id):
    telegram(
        "answerCallbackQuery",
        {
            "callback_query_id": callback_id,
            "text": "Запускаю анализ EUR/USD..."
        }
    )


# =====================================
# АНАЛИЗ EUR/USD
# =====================================

def analyze():

    response = requests.get(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": PAIR,
            "interval": INTERVAL,
            "outputsize": 100,
            "apikey": API_KEY
        },
        timeout=30
    )

    response.raise_for_status()
    data = response.json()

    if "values" not in data:
        raise RuntimeError(
            data.get("message", "Failed to get market data")
        )

    df = pd.DataFrame(data["values"])

    if len(df) < 40:
        raise RuntimeError("Not enough candles for analysis")

    df["close"] = pd.to_numeric(
        df["close"],
        errors="coerce"
    )

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce"
    )

    df = df.dropna(subset=["close", "datetime"])

    df = df.sort_values(
        "datetime"
    ).reset_index(drop=True)

    # EMA 9
    df["ema9"] = EMAIndicator(
        close=df["close"],
        window=9
    ).ema_indicator()

    # EMA 21
    df["ema21"] = EMAIndicator(
        close=df["close"],
        window=21
    ).ema_indicator()

    # RSI 14
    df["rsi"] = RSIIndicator(
        close=df["close"],
        window=14
    ).rsi()

    # MACD
    macd_indicator = MACD(
        close=df["close"],
        window_fast=12,
        window_slow=26,
        window_sign=9
    )

    df["macd"] = macd_indicator.macd()
    df["macd_signal"] = macd_indicator.macd_signal()

    last = df.iloc[-1]

    ema9 = float(last["ema9"])
    ema21 = float(last["ema21"])
    rsi = float(last["rsi"])
    macd = float(last["macd"])
    macd_signal = float(last["macd_signal"])

    candle_time = str(last["datetime"])

    indicator_values = [
        ema9,
        ema21,
        rsi,
        macd,
        macd_signal
    ]

    if not all(
        pd.notna(value)
        for value in indicator_values
    ):
        raise RuntimeError("Indicator calculation failed")

    # Условия прогноза
    up = (
        ema9 > ema21
        and rsi >= 52
        and macd > macd_signal
    )

    down = (
        ema9 < ema21
        and rsi <= 48
        and macd < macd_signal
    )

    if up:
        signal = "🟢 ВВЕРХ"

    elif down:
        signal = "🔴 ВНИЗ"

    else:
        signal = "⚪ ПРОПУСК"

    message = (
        "📊 BINARIUM SIGNAL\n\n"
        f"Валютная пара: {PAIR}\n"
        f"Таймфрейм: {INTERVAL}\n\n"
        f"Прогноз: {signal}\n\n"
        "📈 ПОКАЗАТЕЛИ:\n"
        f"EMA 9: {ema9:.5f}\n"
        f"EMA 21: {ema21:.5f}\n"
        f"RSI 14: {rsi:.2f}\n"
        f"MACD: {macd:.6f}\n"
        f"Сигнал MACD: {macd_signal:.6f}\n\n"
        f"Время свечи: {candle_time}\n\n"
        "⚠️ Это экспериментальный технический анализ. "
        "Он не гарантирует правильного направления цены. "
        "Сначала проверяй сигналы на демо-счёте."
    )

    return message, candle_time


# =====================================
# ОБРАБОТКА СООБЩЕНИЙ И КНОПОК
# =====================================

def process_updates(state):

    updates = telegram(
        "getUpdates",
        {
            "offset": state["last_update_id"] + 1,
            "timeout": 0,
            "allowed_updates": [
                "message",
                "callback_query"
            ]
        }
    )

    for update in updates:

        update_id = update["update_id"]

        try:

            # Команды пользователя
            if "message" in update:

                message = update["message"]
                chat_id = message["chat"]["id"]
                command = message.get("text", "").strip()

                if command == "/start":

                    if chat_id not in state["subscribers"]:
                        state["subscribers"].append(chat_id)

                    save_state(state)

                    send_message(
                        chat_id,
                        "Привет! 👋\n\n"
                        "Добро пожаловать в Binarium Signal.\n\n"
                        "Нажми кнопку ниже, чтобы получить "
                        "прогноз EUR/USD.\n\n"
                        "Для отключения рассылки напиши /stop.",
                        keyboard=True
                    )

                elif command == "/stop":

                    if chat_id in state["subscribers"]:
                        state["subscribers"].remove(chat_id)

                    save_state(state)

                    send_message(
                        chat_id,
                        "Автоматическая рассылка отключена.\n\n"
                        "Для повторного подключения напиши /start."
                    )

                elif command == "/help":

                    send_message(
                        chat_id,
                        "Команды бота:\n\n"
                        "/start — подключиться\n"
                        "/stop — отключить рассылку\n"
                        "/help — помощь",
                        keyboard=True
                    )

            # Нажатие кнопки
            elif "callback_query" in update:

                callback = update["callback_query"]
                callback_id = callback["id"]

                chat_id = callback["message"]["chat"]["id"]
                action = callback.get("data")

                answer_callback(callback_id)

                if action == "get_forecast":

                    try:
                        forecast, candle_time = analyze()

                        send_message(
                            chat_id,
                            forecast,
                            keyboard=True)

                    except Exception as error:

                        print(f"Forecast error: {error}")

                        send_message(
                            chat_id,
                            "Не удалось получить прогноз.\n\n"
                            f"Причина: {error}",
                            keyboard=True
                        )

        except Exception as error:
            print(f"Update error: {error}")

        finally:
            state["last_update_id"] = update_id
            save_state(state)


# =====================================
# АВТОМАТИЧЕСКАЯ РАССЫЛКА
# =====================================

def broadcast(state):

    if not state["subscribers"]:
        print("No subscribers.")
        return

    try:
        forecast, candle_time = analyze()

    except Exception as error:
        print(f"Analysis error: {error}")
        return

    if candle_time == state["last_candle"]:
        print("Candle already processed.")
        return

    state["last_candle"] = candle_time
    save_state(state)

    for chat_id in list(state["subscribers"]):

        try:
            send_message(
                chat_id,
                "🔔 АВТОМАТИЧЕСКИЙ СИГНАЛ\n\n" + forecast,
                keyboard=True
            )

        except Exception as error:
            print(f"Message error: {error}")


# =====================================
# ЗАПУСК
# =====================================

def main():

    print("Binarium Signal started.")

    state = load_state()

    process_updates(state)

    broadcast(state)

    print("Binarium Signal finished.")


if __name__ == "__main__":
    main()
