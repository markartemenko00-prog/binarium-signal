import os
import json
import requests
import pandas as pd
from ta.trend import EMAIndicator, MACD
from ta.momentum import RSIIndicator

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TWELVE_DATA_KEY = os.getenv("TWELVE_DATA_KEY")

STATE_FILE = "subscribers.json"


def telegram(method, data=None):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}"
    response = requests.post(url, json=data or {}, timeout=30)
    response.raise_for_status()
    return response.json()


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"subscribers": [], "last_candle": ""}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


def send_message(chat_id, message):
    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": message
    })


def process_updates(state):
    result = telegram("getUpdates", {"offset": -1, "timeout": 0})

    for update in result.get("result", []):
        message = update.get("message", {})
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        command = message.get("text", "").strip().lower()

        if not chat_id:
            continue

        if command == "/start":
            if chat_id not in state["subscribers"]:
                state["subscribers"].append(chat_id)

            send_message(
                chat_id,
                "Привет! Ты подписался на Binarium Signal.\n"
                "Сигналы EUR/USD будут приходить сюда.\n"
                "Для отключения напиши /stop."
            )

        elif command == "/stop":
            if chat_id in state["subscribers"]:
                state["subscribers"].remove(chat_id)

            send_message(
                chat_id,
                "Рассылка отключена. Чтобы подписаться снова, напиши /start."
            )

        elif command == "/help":
            send_message(
                chat_id,
                "Команды:\n/start — подписаться\n/stop — отписаться"
            )


def analyze():
    url = "https://api.twelvedata.com/time_series"

    response = requests.get(
        url,
        params={
            "symbol": "EUR/USD",
            "interval": "1min",
            "outputsize": 100,
            "apikey": TWELVE_DATA_KEY
        },
        timeout=30
    )

    response.raise_for_status()
    data = response.json()

    if "values" not in data:
        raise RuntimeError(
            data.get("message", "Не удалось получить котировки")
        )

    df = pd.DataFrame(data["values"])
    df["close"] = pd.to_numeric(df["close"])
    df = df.sort_values("datetime").reset_index(drop=True)

    if len(df) < 30:
        raise RuntimeError("Недостаточно данных для анализа")

    df["ema9"] = EMAIndicator(
        df["close"], window=9
    ).ema_indicator()

    df["ema21"] = EMAIndicator(
        df["close"], window=21
    ).ema_indicator()

    df["rsi"] = RSIIndicator(
        df["close"], window=14
    ).rsi()

    macd = MACD(df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

    last = df.iloc[-1]
    previous = df.iloc[-2]

    signal = "ПРОПУСК"

    if (
        last["ema9"] > last["ema21"]
        and last["rsi"] > 50
        and last["macd"] > last["macd_signal"]
        and previous["ema9"] <= previous["ema21"]
    ):
        signal = "ВВЕРХ"

    elif (
        last["ema9"] < last["ema21"]
        and last["rsi"] < 50
        and last["macd"] < last["macd_signal"]
        and previous["ema9"] >= previous["ema21"]
    ):
        signal = "ВНИЗ"

    return signal, str(last["datetime"])


def main():
    if not TELEGRAM_TOKEN or not TWELVE_DATA_KEY:
        raise RuntimeError(
            "Не найдены TELEGRAM_TOKEN или TWELVE_DATA_KEY в секретах GitHub"
        )

    state = load_state()
    process_updates(state)
    sa
    ve_state(state)

    if not state["subscribers"]:
        print("Пока нет подписчиков.")
        return

    try:
        signal, candle_time = analyze()

        if candle_time == state.get("last_candle"):
            print("Эта свеча уже обработана.")
            return

        message = (
            "Binarium Signal\n"
            "EUR/USD | 1 минута\n\n"
            f"Сигнал: {signal}\n"
            f"Свеча: {candle_time}\n\n"
            "Это экспериментальный технический сигнал, "
            "не гарантия результата. Проверяй на демо-счёте."
        )

        for chat_id in list(state["subscribers"]):
            try:
                send_message(chat_id, message)
            except Exception as error:
                print(
                    f"Не удалось отправить сообщение {chat_id}: {error}"
                )

        state["last_candle"] = candle_time
        save_state(state)

    except Exception as error:
        print(f"Ошибка анализа: {error}")


if __name__ == "__main__":
    main()
