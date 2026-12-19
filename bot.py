import os
import json
import requests
import pandas as pd

from ta.trend import EMAIndicator, MACD
from ta.momentum import RSIIndicator


# =========================
# НАСТРОЙКИ
# =========================

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TWELVE_DATA_KEY = os.getenv("TWELVE_DATA_KEY")

PAIR = "EUR/USD"
INTERVAL = "1min"

STATE_FILE = "subscribers.json"

if not TELEGRAM_TOKEN:
    raise ValueError("Не найден TELEGRAM_TOKEN")

if not TWELVE_DATA_KEY:
    raise ValueError("Не найден TWELVE_DATA_KEY")


# =========================
# СОСТОЯНИЕ БОТА
# =========================

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as file:
                state = json.load(file)

                state.setdefault("subscribers", [])
                state.setdefault("last_candle", "")
                state.setdefault("last_update_id", 0)

                return state
        except Exception:
            pass

    return {
        "subscribers": [],
        "last_candle": "",
        "last_update_id": 0
    }


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


# =========================
# TELEGRAM
# =========================

TELEGRAM_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"


def telegram(method, data=None):
    response = requests.post(
        f"{TELEGRAM_URL}/{method}",
        json=data or {},
        timeout=20
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result)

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


def answer_callback(callback_id, text="Анализирую EUR/USD..."):
    telegram("answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": text
    })


# =========================
# АНАЛИЗ EUR/USD
# =========================

def analyze():

    url = "https://api.twelvedata.com/time_series"

    params = {
        "symbol": PAIR,
        "interval": INTERVAL,
        "outputsize": 100,
        "apikey": TWELVE_DATA_KEY
    }

    response = requests.get(
        url,
        params=params,
        timeout=20
    )

    response.raise_for_status()
    result = response.json()

    if "values" not in result:
        raise RuntimeError(
            result.get("message", "Не удалось получить котировки")
        )

    df = pd.DataFrame(result["values"])

    if len(df) < 30:
        raise RuntimeError("Недостаточно данных для анализа")

    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close"])

    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").reset_index(drop=True)

    # EMA 9 и EMA 21
    df["ema9"] = EMAIndicator(
        close=df["close"],
        window=9
    ).ema_indicator()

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

    # Проверяем, что индикаторы рассчитались
    values = [ema9, ema21, rsi, macd, macd_signal]

    if not all(pd.notna(value) for value in values):
        raise RuntimeError("Не удалось рассчитать индикаторы")

    # Условия прогноза
    reasons = []

    up_conditions = (
        ema9 > ema21
        and rsi >= 52
        and macd > macd_signal
    )

    down_conditions = (
        ema9 < ema21
        and rsi <= 48
        and macd < macd_signal
    )

    if up_conditions:
        signal = "🟢 ВВЕРХ"

    elif down_conditions:
        signal = "🔴 ВНИЗ"

    else:
        signal = "⚪ ПРОПУСК"

        if ema9 > ema21:
            reasons.append("EMA показывает рост")
        elif ema9 < ema21:
            reasons.append("EMA показывает снижение")
        else:
            reasons.append("Нет выраженного направления EMA")

        if 48 < rsi < 52:
            reasons.append("RSI находится в нейтральной зоне")
        elif rsi >= 52:
            reasons.append("RSI подтверждает рост")
        else:
            reasons.append("RSI подтверждает снижение")

        if macd > macd_signal:
            reasons.append("MACD показывает рост")
        else:
            reasons.append("MACD показывает снижение")

    reason_text = ""

    if reasons:
        reason_text = "\n\nПричина: " + "; ".join(reasons)

    message = (
        "📊 BINARIUM SIGNAL\n\n"
        f"Пара: {PAIR}\n"
        f"Таймфрейм: {INTERVAL}\n\n"
        f"Прогноз: {signal}\n\n"
        "📈 ПОКАЗАТЕЛИ:\n"
        f"EMA 9: {ema9:.5f}\n"
        f"EMA 21: {ema21:.5f}\n"
        f"RSI 14: {rsi:.2f}\n"
        f"MACD: {macd:.6f}\n"
        f"Сигнал MACD: {macd_signal:.6f}\n"
        f"{reason_text}\n\n"
        f"🕒 Свеча: {candle_time}\n\n"
        "⚠️ Это экспериментальный технический анализ, "
        "а не гарантия движения цены. Проверяй сигналы "
        "на демо-счёте. Возможны убытки."
    )

    return message, candle_time


# =========================
# ОБРАБОТКА СООБЩЕНИЙ
# =========================

def process_updates(state):

    offset = state["last_update_id"] + 1

    updates = telegram("getUpdates", {
        "offset": offset,
        "timeout": 0,
        "allowed_updates": ["message", "callback_query"]
    })

    for update in updates:

        update_id = update["update_id"]

        try:

            # Обычные сообщения
            if "message" in update:

                message = update["message"]
                chat_id = message["chat"]["id"]
                text = message.get("text", "").strip()

                if text == "/start":

                    if chat_id not in state["subscribers"]:
                        state["subscribers"].append(chat_id)

                    save_state(state)

                    send_message(
                        chat_id,
                        "Привет! 👋\n\n"
                        "Ты подключился к Binarium Signal.\n\n"
                        "Нажми кнопку ниже, чтобы получить "
                        "индивидуальный прогноз EUR/USD.\n\n"
                        "Автоматические сигналы также будут "
                        "приходить сюда.\n\n"
                        "Для отключения напиши /stop.",
                        keyboard=True
                    )

                elif text == "/stop":

                    if chat_id in state["subscribers"]:
                        state["subscribers"].remove(chat_id)

                    save_state(state)

                    send_message(
                        chat_id,
                        "Автоматические сигналы отключены.\n"
                        "Чтобы снова подключиться, напиши /start."
                    )

                elif text == "/help":

                    send_message(
                        chat_id,
                        "Команды бота:\n\n"
                        "/start — подключиться\n"
                        "/stop — отключить рассылку\n"
                        "/help — помощь\n\n"
