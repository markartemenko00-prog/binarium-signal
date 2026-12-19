import os
import json
import requests
import pandas as pd

from datetime import datetime, timezone, timedelta
from ta.trend import EMAIndicator, MACD, ADXIndicator
from ta.momentum import RSIIndicator
from ta.volatility import AverageTrueRange


# =====================================
# НАСТРОЙКИ
# =====================================

TOKEN = os.getenv("TELEGRAM_TOKEN")
API_KEY = os.getenv("TWELVE_DATA_KEY")

PAIR = "EUR/USD"
INTERVAL = "1min"
CONFIRM_INTERVAL = "5min"

STATE_FILE = "subscribers.json"

TG_URL = f"https://api.telegram.org/bot{TOKEN}"

if not TOKEN:
    raise ValueError("TELEGRAM_TOKEN is missing")

if not API_KEY:
    raise ValueError("TWELVE_DATA_KEY is missing")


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

    return result.get("result", [])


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
            "text": "Анализирую EUR/USD..."
        }
    )


# =====================================
# ПОЛУЧЕНИЕ СВЕЧЕЙ
# =====================================

def get_candles(interval):

    response = requests.get(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": PAIR,
            "interval": interval,
            "outputsize": 200,
            "timezone": "UTC",
            "apikey": API_KEY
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

    for column in ["open", "high", "low", "close"]:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        utc=True,
        errors="coerce"
    )

    df = df.dropna(
        subset=["open", "high", "low", "close", "datetime"]
    )

    df = df.sort_values("datetime").reset_index(drop=True)

    minutes = 1 if interval == "1min" else 5

    # Исключаем свечи, которые ещё могут формироваться.
    cutoff = datetime.now(timezone.utc) - timedelta(
        minutes=minutes,
        seconds=5
    )

    df = df[df["datetime"] <= cutoff].reset_index(drop=True)

    if len(df) < 60:
        raise RuntimeError(
            f"Недостаточно закрытых свечей для {interval}"
        )

    return df


# =====================================
# ИНДИКАТОРЫ
# =====================================

def calculate_indicators(df):

    df = df.copy()

    df["ema9"] = EMAIndicator(
        close=df["close"],
        window=9
    ).ema_indicator()

    df["ema21"] = EMAIndicator(
        close=df["close"],
        window=21
    ).ema_indicator()

    df["rsi"] = RSIIndicator(
        close=df["close"],
        window=14
    ).rsi()

    macd_indicator = MACD(
        close=df["close"],
        window_fast=12,
        window_slow=26,
        window_sign=9
    )

    df["macd"] = macd_indicator.macd()
    df["macd_signal"] = macd_indicator.macd_signal()

    adx_indicator = ADXIndicator(
        high=df["high"],
        low=df["low"],
        close=df["close"],
        window=14
    )

    df["adx"] = adx_indicator.adx()

    atr_indicator = AverageTrueRange(
        high=df["high"],
        low=df["low"],
        close=df["close"],
        window=14
    )

    df["atr"] = atr_indicator.average_true_range()

    return df


# =====================================
# АНАЛИЗ РЫНКА
# =====================================

def analyze():

    # Минутный график
    df = get_candles(INTERVAL)
    df = calculate_indicators(df)

    # Пятиминутный график
    df5 = get_candles(CONFIRM_INTERVAL)
    df5 = calculate_indicators(df5)

    last = df.iloc[-1]
    last5 = df5.iloc[-1]

    ema9 = float(last["ema9"])
    ema21 = float(last["ema21"])
    rsi = float(last["rsi"])
    macd = float(last["macd"])
    macd_signal = float(last["macd_signal"])
    adx = float(last["adx"])
    atr = float(last["atr"])
    close = float(last["close"])

    ema9_5 = float(last5["ema9"])
    ema21_5 = float(last5["ema21"])

    values = [
        ema9, ema21, rsi, macd,
        macd_signal, adx, atr,
        ema9_5, ema21_5, close
    ]

    if not all(pd.notna(value) for value in values):
        raise RuntimeError("Ошибка расчёта индикаторов")

    # Проверка направления
    up_checks = [
        ema9 > ema21,
        ema9_5 > ema21_5,
        rsi >= 52,
        macd > macd_signal,
        adx >= 18,
        close > ema21
    ]

    down_checks = [
        ema9 < ema21,
        ema9_5 < ema21_5,
        rsi <= 48,
        macd < macd_signal,
        adx >= 18,
        close < ema21
    ]

    up_score = sum(up_checks)
    down_score = sum(down_checks)

    # Поддержка и сопротивление
    previous = df.iloc[-31:-1]

    support = float(previous["low"].min())
    resistance = float(previous["high"].max())

    # Не входим слишком близко к уровням
    room_up = (resistance - close) > atr * 0.5
    room_down = (close - support) > atr * 0.5

    if up_score >= 5 and room_up:
        signal = "🟢 ВВЕРХ"
        score = up_score

    elif down_score >= 5 and room_down:
        signal = "🔴 ВНИЗ"
        score = down_score

    else:
        signal = "⚪ ПРОПУСК"
        score = max(up_score, down_score)

    if signal == "⚪ ПРОПУСК":
        strength = "Недостаточно подтверждений"

    elif score == 6:
        strength = "Сильный по набору условий"

    else:
        strength = "Средний по набору условий"

    candle_time = str(last["datetime"])

    message = (
        "📊 BINARIUM SIGNAL\n\n"
        f"Валютная пара: {PAIR}\n"
        "Таймфрейм: 1 минута\n"
        "Подтверждение: 5 минут\n\n"
        f"Прогноз: {signal}\n"
        f"Сила сигнала: {strength}\n"
        f"Совпадений: {score}/6\n\n"
        "📈 ПОКАЗАТЕЛИ:\n"
        f"EMA 9: {ema9:.5f}\n"
        f"EMA 21: {ema21:.5f}\n"
        f"RSI 14: {rsi:.2f}\n"
        f"MACD: {macd:.6f}\n"
        f"Сигнал MACD: {macd_signal:.6f}\n"
        f"ADX: {adx:.2f}\n\n"
        "📍 УРОВНИ:\n"
        f"Поддержка: {support:.5f}\n"
        f"Сопротивление: {resistance:.5f}\n\n"
        f"Цена закрытия: {close:.5f}\n"
        f"Время свечи: {candle_time}\n\n"
        "⚠️ Это экспериментальный технический анализ. "
        "Сила сигнала не является вероятностью успеха. "
        "Прогноз не гарантирует правильного направления цены. "
        "Проверяй результаты на демо-счёте."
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
            "allowed_updates": ["message", "callback_query"]
        }
    )

    for update in updates:

        update_id = update["update_id"]

        try:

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
                        "анализ EUR/USD.\n\n"
                        "Для отключения рассылки напиши /stop.",
                        keyboard=True
                    )

                elif command == "/stop":

                    if chat_id in state["subscribers"]:
                        state["subscribers"].remove(chat_id)

                    save_state(state)

                    send_message(
                        chat_id,
                        "Автоматическая рассылка отключена.\n"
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

            elif "callback_query" in update:

                callback = update["callback_query"]
                callback_id = callback["id"]

                if not callback.get("message"):
                    continue

                chat_id = callback["message"]["chat"]["id"]
                action = callback.get("data")

                answer_callback(callback_id)

                if action == "get_forecast":

                    try:
                        forecast, candle_time = analyze()

                        send_message(
                            chat_id,
                            forecast,
                            keyboard=True
                        )

                    except Exception as error:

                        print(f"Forecast error: {error}")

                        send_message(
                            chat_id,
                            "Не удалось получить анализ.\n\n"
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
