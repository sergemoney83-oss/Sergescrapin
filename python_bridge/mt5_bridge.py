import MetaTrader5 as mt5
from fastapi import FastAPI, HTTPException
import uvicorn
import threading
import time
import numpy as np
import joblib
import os
from sklearn.ensemble import RandomForestClassifier

app = FastAPI()
MT5_SERVER = "HFMarketsGlobal-Live20"
SYMBOL = "XAUUSD"
TIMEFRAME = mt5.TIMEFRAME_M1
MAX_LOT = 0.10
SPREAD_LIMIT = 0.50

scalping_running = False
scalping_thread = None

def compute_rsi(prices, period=14):
    deltas = np.diff(prices)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[-period:]) if len(gains) >= period else np.mean(gains)
    avg_loss = np.mean(losses[-period:]) if len(losses) >= period else np.mean(losses)
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def train_ai_model():
    rates = mt5.copy_rates_from_pos(SYMBOL, TIMEFRAME, 0, 2000)
    if rates is None or len(rates) < 500:
        return None
    close = np.array([r['close'] for r in rates])
    features, labels = [], []
    for i in range(50, len(close)-1):
        ret1 = close[i] - close[i-1]
        ret5 = close[i] - close[i-5]
        ma10 = np.mean(close[i-10:i])
        ma20 = np.mean(close[i-20:i])
        rsi = compute_rsi(close[:i+1], 14)
        features.append([ret1, ret5, ma10, ma20, rsi])
        labels.append(1 if close[i+1] > close[i] else 0)
    clf = RandomForestClassifier(n_estimators=50, max_depth=5, random_state=42)
    clf.fit(np.array(features), np.array(labels))
    joblib.dump(clf, "sergescraping_model.pkl")
    return clf

def get_features(rates):
    close = np.array([r['close'] for r in rates])
    ret1 = close[-1] - close[-2]
    ret5 = close[-1] - close[-6]
    ma10 = np.mean(close[-10:])
    ma20 = np.mean(close[-20:])
    rsi = compute_rsi(close, 14)
    return np.array([[ret1, ret5, ma10, ma20, rsi]])

def calculate_lot(balance):
    if balance < 15:
        return 0.01
    elif balance < 30:
        return 0.02
    elif balance < 60:
        return 0.05
    else:
        return MAX_LOT

def scalping_worker():
    global scalping_running
    model = joblib.load("sergescraping_model.pkl") if os.path.exists("sergescraping_model.pkl") else train_ai_model()
    if model is None:
        scalping_running = False
        return
    while scalping_running:
        try:
            acc = mt5.account_info()
            if acc is None:
                time.sleep(1)
                continue
            balance = acc.balance
            rates = mt5.copy_rates_from_pos(SYMBOL, TIMEFRAME, 0, 100)
            if rates is None or len(rates) < 50:
                time.sleep(1)
                continue
            tick = mt5.symbol_info_tick(SYMBOL)
            spread = tick.ask - tick.bid
            if spread > SPREAD_LIMIT:
                time.sleep(0.5)
                continue
            prob = model.predict_proba(get_features(rates))[0][1]
            action = "BUY" if prob > 0.65 else ("SELL" if prob < 0.35 else None)
            if action:
                close_all(SYMBOL)
                lot = calculate_lot(balance)
                place_trade(SYMBOL, action, lot)
            time.sleep(0.5)
        except Exception as e:
            print("Error:", e)
            time.sleep(2)

@app.post("/connect")
def connect(login: int, password: str):
    if not mt5.initialize():
        raise HTTPException(status_code=500, detail="MT5 initialize failed")
    authorized = mt5.login(login, password=password, server=MT5_SERVER)
    if not authorized:
        mt5.shutdown()
        raise HTTPException(status_code=400, detail="MT5 login failed")
    return {"status": "connected"}

@app.get("/account")
def account_info():
    info = mt5.account_info()
    if info is None:
        raise HTTPException(status_code=500, detail="MT5 not connected")
    return {
        "login": info.login,
        "balance": info.balance,
        "equity": info.equity,
        "currency": info.currency
    }

@app.post("/start")
def start_scalping():
    global scalping_running, scalping_thread
    if scalping_running:
        return {"status": "already running"}
    scalping_running = True
    scalping_thread = threading.Thread(target=scalping_worker, daemon=True)
    scalping_thread.start()
    return {"status": "started"}

@app.post("/stop")
def stop_scalping():
    global scalping_running
    scalping_running = False
    return {"status": "stopped"}

@app.get("/status")
def status():
    return {"running": scalping_running}

def place_trade(symbol: str, action: str, lot: float):
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        raise HTTPException(status_code=500, detail="Symbol not found")
    price = tick.ask if action == "BUY" else tick.bid
    order_type = mt5.ORDER_TYPE_BUY if action == "BUY" else mt5.ORDER_TYPE_SELL
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": lot,
        "type": order_type,
        "price": price,
        "deviation": 10,
        "magic": 123456,
        "comment": "Sergescraping",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    result = mt5.order_send(request)
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        raise HTTPException(status_code=400, detail=f"Order failed: {result.comment}")
    return {"status": "success", "order": result.order, "price": price}

def close_all(symbol: str):
    positions = mt5.positions_get(symbol=symbol)
    if positions is None:
        return {"closed": 0}
    closed = 0
    for pos in positions:
        tick = mt5.symbol_info_tick(symbol)
        price = tick.bid if pos.type == mt5.ORDER_TYPE_BUY else tick.ask
        order_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": pos.volume,
            "type": order_type,
            "position": pos.ticket,
            "price": price,
            "deviation": 10,
            "magic": 123456,
            "comment": "Close old",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        res = mt5.order_send(request)
        if res.retcode == mt5.TRADE_RETCODE_DONE:
            closed += 1
    return {"closed": closed}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
