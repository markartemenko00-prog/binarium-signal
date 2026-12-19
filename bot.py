.macd_signal()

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
        signal = "🟢 ⬆️ ВВЕРХ"
        reason = "EMA, RSI и MACD указывают вверх"
    elif down:
        signal = "🔴 ⬇️ ВНИЗ"
        reason = "EMA, RSI и MACD указывают вниз"
    else:
        signal = "⚪ ПРОПУСК"
        reason = "Нет достаточного подтверждения"

    candle_time = str(candle["datetime"])

    result = (
        "🤖 BINARIUM SIGNAL\n\n"
        "💱 EUR/USD\n"
        f"📊 Сигнал: {signal}\n"
        "⏱ Таймфрейм: 1 минута\n"
        f"📈 RSI: {candle['rsi']:.1f}\n"
        f"📉 EMA 9: {candle['ema9']:.5f}\n"
        f"📉 EMA 21: {candle['ema21']:.5f}\n"
        f"🧠 Причина: {reason}\n"
        f"🕒 Свеча UTC: {candle_time}\n\n"
        "⚠️ Тестовый режим. Результат не гарантирован."
    )

    return result, candle_time


def main():
    state = load_state()

    try:
        process_updates(state)
    except Exception as error:
        print("Ошибка обработки команд:", error)
        save_state(state)

    subscribers = state["subscribers"]

    if not subscribers:
        print("Подписчиков пока нет.")
        return

    try:
        message, candle_time = analyze()
    except Exception as error:
        print("Ошибка анализа:", error)
        message = (
            "⚠️ BINARIUM SIGNAL\n"
            "Не удалось выполнить анализ EUR/USD.\n"
            f"Причина: {str(error)[:250]}"
        )
        candle_time = None

    # Не отправляем один и тот же анализ повторно
    if candle_time and state["last_candle"] == candle_time:
        print("Эта свеча уже отправлялась.")
        return

    failed = []

    for chat_id in subscribers:
        try:
            send_message(chat_id, message)
            print("Отправлено:", chat_id)

        except Exception as error:
            print("Ошибка отправки:", chat_id, error)

            if "bot was blocked" in str(error).lower():
                failed.append(chat_id)

    for chat_id in failed:
        if chat_id in state["subscribers"]:
            state["subscribers"].remove(chat_id)

    if candle_time:
        state["last_candle"] = candle_time

    save_state(state)


if __name__ == "__main__":
    main()
