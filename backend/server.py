"""
TradeMind AI — Minimal Backend (single file, no API keys required)
====================================================================
Run this, then open TradeMind_AI.html in your browser. That's it.

SETUP (one time):
    pip install fastapi uvicorn yfinance

RUN:
    python server.py

Then open TradeMind_AI.html in your browser — it will talk to
http://127.0.0.1:8000 automatically.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import yfinance as yf
import uvicorn

app = FastAPI(title="TradeMind AI Backend")

# Allow the local HTML file (file:// origin) and any localhost port to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def nse(symbol: str) -> str:
    symbol = symbol.upper().strip()
    return symbol if symbol.endswith(".NS") else f"{symbol}.NS"


@app.get("/")
def root():
    return {"status": "TradeMind AI backend is running", "try": "/api/chart/RELIANCE"}


@app.get("/api/chart/{symbol}")
def get_chart(symbol: str, range: str = "6mo", interval: str = "1d"):
    """
    Returns OHLCV history in the same shape the frontend expects
    (mirrors Yahoo's own chart API response shape so the existing
    frontend parsing code works unchanged).
    """
    try:
        ticker = yf.Ticker(nse(symbol))
        hist = ticker.history(period=range, interval=interval)
        if hist.empty:
            raise HTTPException(status_code=404, detail=f"No data found for {symbol}")

        info = {}
        try:
            info = ticker.info or {}
        except Exception:
            pass

        timestamps = [int(ts.timestamp()) for ts in hist.index]
        opens = hist["Open"].tolist()
        highs = hist["High"].tolist()
        lows = hist["Low"].tolist()
        closes = hist["Close"].tolist()
        volumes = hist["Volume"].fillna(0).astype(int).tolist()

        last_close = float(closes[-1])
        prev_close = float(closes[-2]) if len(closes) > 1 else last_close

        return {
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": last_close,
                        "chartPreviousClose": info.get("previousClose", prev_close),
                        "fiftyTwoWeekHigh": info.get("fiftyTwoWeekHigh"),
                        "fiftyTwoWeekLow": info.get("fiftyTwoWeekLow"),
                        "exchangeName": "NSI",
                        "instrumentType": "EQUITY",
                        "longName": info.get("longName", symbol),
                    },
                    "timestamp": timestamps,
                    "indicators": {
                        "quote": [{
                            "open": opens, "high": highs,
                            "low": lows, "close": closes, "volume": volumes,
                        }]
                    }
                }]
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching {symbol}: {str(e)}")


@app.get("/api/scan")
def scan(symbols: str = "RELIANCE,TCS,HDFCBANK,INFY,ICICIBANK,SBIN,ITC,TATAMOTORS,WIPRO,BHARTIARTL,AXISBANK,MARUTI"):
    """Bulk quote fetch for the scanner table — one round trip instead of 12."""
    results = []
    for sym in symbols.split(","):
        sym = sym.strip()
        try:
            ticker = yf.Ticker(nse(sym))
            hist = ticker.history(period="3mo")
            if hist.empty:
                continue
            timestamps = [int(ts.timestamp()) for ts in hist.index]
            results.append({
                "symbol": sym,
                "timestamp": timestamps,
                "open": hist["Open"].tolist(),
                "high": hist["High"].tolist(),
                "low": hist["Low"].tolist(),
                "close": hist["Close"].tolist(),
                "volume": hist["Volume"].fillna(0).astype(int).tolist(),
            })
        except Exception:
            continue
    return {"results": results}


def calc_atr(highs, lows, closes, period=14):
    """Average True Range — the standard volatility measure trading bots use
    to size stoploss/target distances relative to how much a stock actually moves."""
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i-1]),
            abs(lows[i] - closes[i-1]),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / len(trs) if trs else 0.0
    # Wilder's smoothing (same method RSI uses) — what most platforms call ATR
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return 50.0
    gains, losses = 0.0, 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i-1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    avg_gain, avg_loss = gains / period, losses / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i-1]
        gain = diff if diff > 0 else 0
        loss = -diff if diff < 0 else 0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def ema_series(values, period):
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def find_support_resistance(highs, lows, closes, lookback=40):
    """Swing high/low based support & resistance — same logic a discretionary
    trader uses when eyeballing a chart, just automated over the last N candles."""
    window_highs = highs[-lookback:]
    window_lows = lows[-lookback:]
    resistance = max(window_highs)
    support = min(window_lows)
    # Secondary levels: recent swing points excluding the absolute extremes
    sorted_highs = sorted(window_highs, reverse=True)
    sorted_lows = sorted(window_lows)
    resistance_2 = sorted_highs[len(sorted_highs)//4] if len(sorted_highs) > 4 else resistance
    support_2 = sorted_lows[len(sorted_lows)//4] if len(sorted_lows) > 4 else support
    return {
        "resistance": round(resistance, 2),
        "resistance_minor": round(resistance_2, 2),
        "support": round(support, 2),
        "support_minor": round(support_2, 2),
    }


@app.get("/api/recommend/{symbol}")
def recommend(symbol: str, capital: float = 100000, risk_pct: float = 1.0):
    """
    Full trade recommendation: signal, stoploss, target, risk:reward,
    position sizing, support/resistance, and trend strength.

    capital   = total trading capital in INR (default 1 lakh for the calc)
    risk_pct  = % of capital you're willing to risk on this single trade (default 1%)

    Methodology (disclosed, not a black box):
      - Stoploss/target distances are ATR(14)-based, the same volatility
        measure most rule-based trading bots use (e.g. 1.5x ATR for SL,
        3x ATR for target -> built-in 1:2 risk:reward).
      - Position size = how many shares keep your loss at exactly
        risk_pct of capital if the stoploss is hit.
      - Support/resistance = swing high/low over the lookback window.
      - Trend strength = price position relative to EMA20/EMA50, labeled
        Strong/Moderate/Weak/None.
    """
    try:
        ticker = yf.Ticker(nse(symbol))
        hist = ticker.history(period="6mo")
        if hist.empty or len(hist) < 30:
            raise HTTPException(status_code=404, detail=f"Not enough data for {symbol}")

        highs = hist["High"].tolist()
        lows = hist["Low"].tolist()
        closes = hist["Close"].tolist()
        last_close = float(closes[-1])

        atr = calc_atr(highs, lows, closes, 14)
        rsi = calc_rsi(closes, 14)
        ema20 = ema_series(closes, 20)[-1]
        ema50 = ema_series(closes, 50)[-1] if len(closes) >= 50 else ema_series(closes, len(closes)-1)[-1]
        sr = find_support_resistance(highs, lows, closes)

        # --- Signal direction (simple, explainable, consistent with frontend logic) ---
        bullish_votes = 0
        bearish_votes = 0
        reasons = []
        if rsi < 30:
            bullish_votes += 1; reasons.append(f"RSI oversold at {rsi:.1f}")
        elif rsi > 70:
            bearish_votes += 1; reasons.append(f"RSI overbought at {rsi:.1f}")
        if last_close > ema20 > ema50:
            bullish_votes += 1; reasons.append("Price above EMA20 above EMA50 (bullish stack)")
        elif last_close < ema20 < ema50:
            bearish_votes += 1; reasons.append("Price below EMA20 below EMA50 (bearish stack)")
        if last_close <= sr["support"] * 1.01:
            bullish_votes += 1; reasons.append("Price near support zone")
        elif last_close >= sr["resistance"] * 0.99:
            bearish_votes += 1; reasons.append("Price near resistance zone")

        if bullish_votes > bearish_votes:
            signal = "BUY"
        elif bearish_votes > bullish_votes:
            signal = "SELL"
        else:
            signal = "HOLD"
            reasons.append("No clear directional edge — signals are mixed")

        # --- ATR-based stoploss / target (the actual ask) ---
        sl_multiplier = 1.5   # how many ATRs away the stoploss sits
        target_multiplier = 3.0  # 2:1 reward:risk baked in by construction

        if signal == "BUY":
            stoploss = round(last_close - atr * sl_multiplier, 2)
            target = round(last_close + atr * target_multiplier, 2)
        elif signal == "SELL":
            stoploss = round(last_close + atr * sl_multiplier, 2)
            target = round(last_close - atr * target_multiplier, 2)
        else:
            # HOLD: still show a reference range so the UI isn't empty,
            # but flag it clearly as inactive
            stoploss = round(last_close - atr * sl_multiplier, 2)
            target = round(last_close + atr * target_multiplier, 2)

        risk_per_share = abs(last_close - stoploss)
        reward_per_share = abs(target - last_close)
        risk_reward_ratio = round(reward_per_share / risk_per_share, 2) if risk_per_share > 0 else 0

        # --- Position sizing ---
        max_risk_amount = capital * (risk_pct / 100)
        suggested_qty = int(max_risk_amount / risk_per_share) if risk_per_share > 0 else 0
        position_value = round(suggested_qty * last_close, 2)
        max_loss_if_sl_hit = round(suggested_qty * risk_per_share, 2)
        potential_profit_if_target_hit = round(suggested_qty * reward_per_share, 2)

        # --- Trend strength label ---
        ema_gap_pct = abs(ema20 - ema50) / last_close * 100
        if ema_gap_pct > 4:
            trend_strength = "Strong"
        elif ema_gap_pct > 1.5:
            trend_strength = "Moderate"
        elif ema_gap_pct > 0.5:
            trend_strength = "Weak"
        else:
            trend_strength = "Sideways / No Trend"
        trend_direction = "Uptrend" if ema20 > ema50 else "Downtrend"

        # --- Trailing stop suggestion (common bot feature) ---
        trailing_stop_pct = round((atr * sl_multiplier / last_close) * 100, 2)

        return {
            "symbol": symbol.upper(),
            "current_price": round(last_close, 2),
            "signal": signal,
            "confidence_votes": {"bullish": bullish_votes, "bearish": bearish_votes},
            "reasons": reasons,

            "risk_management": {
                "stoploss": stoploss,
                "target": target,
                "risk_per_share": round(risk_per_share, 2),
                "reward_per_share": round(reward_per_share, 2),
                "risk_reward_ratio": f"1:{risk_reward_ratio}",
                "trailing_stop_pct": trailing_stop_pct,
                "atr_14": round(atr, 2),
                "methodology": f"Stoploss = {sl_multiplier}x ATR(14), Target = {target_multiplier}x ATR(14)",
            },

            "position_sizing": {
                "capital_assumed": capital,
                "risk_pct_assumed": risk_pct,
                "max_risk_amount": round(max_risk_amount, 2),
                "suggested_quantity": suggested_qty,
                "position_value": position_value,
                "max_loss_if_stoploss_hit": max_loss_if_sl_hit,
                "potential_profit_if_target_hit": potential_profit_if_target_hit,
            },

            "support_resistance": sr,

            "trend": {
                "direction": trend_direction,
                "strength": trend_strength,
                "ema20": round(ema20, 2),
                "ema50": round(ema50, 2),
                "rsi_14": round(rsi, 2),
            },

            "disclaimer": "Educational project output, not financial advice. ATR-based levels are a common rule-based heuristic, not a guarantee.",
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error computing recommendation for {symbol}: {str(e)}")


if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("  TradeMind AI backend starting...")
    print("  Open TradeMind_AI.html in your browser now.")
    print("  API running at: http://127.0.0.1:8000")
    print("=" * 50 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
