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
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(f"Ошибка Telegram: {result}")

    return result


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            state = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    state.setdefault("subscribers", [])
    state.setdefault("last_candle", "")
    state.setdefault("last_update_id", 0)

    return state


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


def send_message(chat_id, message):
    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": message
    })


def process_updates(state):
    result = telegram("getUpdates", {
        "offset": state["last_update_id"] + 1,
        "timeout": 0
    })

    for update in result.get("result", []):
        state["last_update_id"] = update["update_id"]

        message = update.get("message", {})
        chat_id = message.get("chat", {}).get("id")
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

            send_message(chat_id, "Рассылка отключена.")

        elif command == "/help":
            send_message(
                chat_id,
                "/start — подписаться\n/stop — отписаться"
            )

    save_state(state)


def analyze():
    response = requests.get(
        "https://api.twelvedata.com/time_series",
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
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close"])
    df = df.sort_values("datetime").reset_index(drop=True)

    if len(df) < 30:
        raise RuntimeError("Недостаточно данных")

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

    ema9 = float(last["ema9"])
    ema21 = float(last["ema21"])
    rsi = float(last["rsi"])
    macd_value = float(last["macd"])
    macd_signal = float(last["macd_signal"])

    # Проверяем наличие объёма в данных Twelve Data.
    volume_status = "НЕДОСТУПЕН"
    volume_text = "Источник не предоставил объём"
    volume_ok = False

    if "volume" in df.columns:
        df["volume"] = pd.to_numeric(
            df["volume"], errors="coerce"
        )

        previous_volumes = df["volume"].iloc[-21:-1].dropna()
        current_volume = df["volume"].iloc[-1]

        if (
            len(previous_volumes) == 20
            and pd.notna(current_volume)
            and previous_volumes.mean() > 0
        ):
            average_volume = float(previous_volumes.mean())
            current_volume = float(current_volume)

            volume_ratio = current_volume / average_volume

            volume_ok = volume_ratio >= 1.2
            volume_status = "ПОВЫШЕН" if volume_ok else "НИЖЕ ПОРОГА"

            volume_text = (
                f"Текущий: {current_volume:.2f}\n"
                f"Средний за 20 свечей: {average_volume:.2f}\n"
                f"Относительный объём: {volume_ratio:.2f}x"
            )

    if ema9 > ema21:
        trend = "ВВЕРХ"
    elif ema9 < ema21:
        trend = "ВНИЗ"
    else:
        trend = "БОКОВОЕ ДВИЖЕНИЕ"

    reasons = []

    if trend == "ВВЕРХ":
        if rsi >= 52 and macd_value > macd_signal:
            if volume_ok:
                signal = "ВВЕРХ"
            elif volume_status == "НЕДОСТУПЕН":
                signal = "ПРОПУСК"
                reasons.append("Нет достоверных данных об объёме")
            else:
                signal = "ПРОПУСК"
                reasons.append("Объём недостаточно высокий")
        else:
            signal = "ПРОПУСК"
            if rsi < 52:
                reasons.append("RSI не подтвердил рост")
            if macd_value <= macd_signal:
                reasons.append("MACD не подтвердил рост")

    elif trend == "ВНИЗ":
        if rsi <= 48 and macd_value < macd_signal:
            if volume_ok:
                signal = "ВНИЗ"
            elif volume_status == "НЕДОСТУПЕН":
                signal = "ПРОПУСК"
                reasons.append("Нет достоверных данных об объёме")
            else:
                signal = "ПРОПУСК"
                reasons.append("Объём недостаточно высокий")
        else:
            signal = "ПРОПУСК"
            if rsi > 48:
                reasons.append("RSI не подтвердил снижение")
            if macd_value >= macd_signal:
                reasons.append("MACD не подтвердил снижение")

    else:
        signal = "ПРОПУСК"
        reasons.append("Нет выраженного направления тренда")

    if signal != "ПРОПУСК" and not reasons:
        reasons.append("Все условия стратегии совпали")

    message = (
        "Binarium Signal\n"
        "EUR/USD | 1 минута\n\n"
        f"РЕЗУЛЬТАТ: {signal}\n"
        f"ТРЕНД: {trend}\n\n"
        f"EMA 9: {ema9:.5f}\n"
        f"EMA 21: {ema21:.5f}\n"
        f"RSI: {rsi:.2f}\n"
        f"MACD: {macd_value:.6f}\n"
        f"MACD Signal: {macd_signal:.6f}\n\n"
        f"ОБЪЁМ: {volume_status}\n"
        f"{volume_text}\n\n"
        f"Причина: {'; '.join(reasons)}\n"
        f"Свеча: {last['datetime']}\n\n"
        "Экспериментальный анализ. Не гарантия результата. "
        "Проверяй на демо-счёте."
    )

    return str(last["datetime"]), message


def main():
    if not TELEGRAM_TOKEN or not TWELVE_DATA_KEY:
        raise RuntimeError("Проверь секреты GitHub")

    state = load_state()
    process_updates(state)

    if not state["subscribers"]:
        print("Пока нет подписчиков.")
        return

    candle_time, message = analyze()

    if candle_time == state["last_candle"]:
        print("Эта свеча уже обработана.")
        return

    print(message)

    for chat_id in list(state["subscribers"]):
        try:
            send_message(chat_id, message)
        except Exception as error:
            print(f"Ошибка отправки {chat_id}: {error}")

    state["last_candle"] = candle_time
    save_state(state)


if __name__ == "__main__":
    main()
