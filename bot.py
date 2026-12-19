cator()

    df["ema21"] = EMAIndicator(
        close=df["close"], window=21
    ).ema_indicator()

    df["rsi"] = RSIIndicator(
        close=df["close"], window=14
    ).rsi()

    macd = MACD(close=df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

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

    return (
        "🤖 BINARIUM SIGNAL\n\n"
        "💱 EUR/USD\n"
        f"📊 Сигнал: {signal}\n"
        "⏱ Таймфрейм: 1 минута\n"
        f"📈 RSI: {candle['rsi']:.1f}\n"
        f"📉 EMA 9: {candle['ema9']:.5f}\n"
        f"📉 EMA 21: {candle['ema21']:.5f}\n"
        f"🧠 Причина: {reason}\n"
        f"🕒 Свеча UTC: {candle['datetime']}\n\n"
        "⚠️ Тестовый режим. Результат не гарантирован."
    )


def main():
    state = load_state()

    try:
        process_updates(state)
    except Exception as error:
        print("Ошибка обработки подписчиков:", error)

    subscribers = state.get("subscribers", [])

    if not subscribers:
        print("Пока нет подписчиков.")
        save_state(state)
        return

    try:
        message = analyze()
    except Exception as error:
        message = (
            "⚠️ BINARIUM SIGNAL\n"
            "Не удалось выполнить анализ EUR/USD.\n"
            f"Причина: {str(error)[:300]}"
        )

    for chat_id in subscribers:
        try:
            telegram_request(
                "sendMessage",
                {"chat_id": chat_id, "text": message}
            )
            print("Сообщение отправлено:", chat_id)

        except Exception as error:
            print("Ошибка отправки:", chat_id, error)

            # Удаляем пользователя, если он заблокировал бота
            if "bot was blocked" in str(error).lower():
                state["subscribers"].remove(chat_id)

    save_state(state)


if __name__ == "__main__":
    main()
