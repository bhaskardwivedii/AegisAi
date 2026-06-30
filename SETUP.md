# TradeMind AI — Local Setup (no API keys, no CORS proxies)

This version runs a tiny Python server on your own machine that fetches
real NSE stock data directly (using the free `yfinance` library — no
signup, no API key). Your browser only talks to `localhost`, so the
CORS-proxy reliability problems are gone entirely.

## One-time setup

Open Command Prompt (search "cmd" in Windows Start menu) and run:

```
pip install fastapi uvicorn yfinance
```

If `pip` isn't recognized, you don't have Python installed — download it
from python.org (check "Add Python to PATH" during install), then retry.

## Every time you want to run the demo

1. Open Command Prompt in the folder containing `server.py`
2. Run:
   ```
   python server.py
   ```
3. Leave that window open — it's your backend, it needs to keep running
4. Double-click `TradeMind_AI.html` to open it in your browser
5. It should show "Live · NSE · Backend connected" at the top

## If something goes wrong

- **"pip not recognized"** → Python isn't installed or not on PATH
- **Page says "Backend not running"** → you closed the Command Prompt window, or forgot to run `python server.py`
- **A specific stock shows "No data found"** → try the exact NSE ticker symbol (e.g. `RELIANCE` not `Reliance Industries`)
- **Port 8000 already in use** → close other programs using that port, or edit the last line of `server.py` to use `port=8001` instead (and update `BACKEND_URL` at the top of the JS in the HTML file to match)

## Why this is more reliable than before

The previous version depended on free public CORS-proxy websites
(allorigins.win, corsproxy.io, etc.) to get around browser security
restrictions. These are run by volunteers, have no uptime guarantees,
and some block traffic from certain countries/networks. This version
removes that dependency completely — your own Python server fetches
the data, so there's no third party in the path at all.
