import MetaTrader5 as mt5
import numpy as np
import time
import requests
import os
import joblib
from sklearn.ensemble import RandomForestClassifier

SYMBOL = "XAUUSD"
TIMEFRAME = mt5.TIMEFRAME_M1
MAX_LOT = 0.10
SPREAD_LIMIT = 0.50
BRIDGE_URL = "http://127.0.0.1:8000"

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
    # Compounding logic
    if balance < 15:
        return 0.01
    elif balance < 30:
        return 0.02
    elif balance < 60:
        return 0.05
    else:
        return MAX_LOT

def scalping_loop():
    model = joblib.load("sergescraping_model.pkl") if os.path.exists("sergescraping_model.pkl") else train_ai_model()
    if model is None:
        return
    while True:
        try:
            acc = requests.get(f"{BRIDGE_URL}/account").json()
            balance = acc['balance']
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
                requests.post(f"{BRIDGE_URL}/close_all/{SYMBOL}")
                lot = calculate_lot(balance)
                requests.post(f"{BRIDGE_URL}/trade/{SYMBOL}/{action}/{lot}")
            time.sleep(0.5)
        except Exception as e:
            print("Error:", e)
            time.sleep(2)

if __name__ == "__main__":
    # Init MT5 with user credentials
    login = int(input("HFM MT5 Login: "))
    password = input("HFM MT5 Password: ")
    server = "HFMarketsGlobal-Live20"
    if mt5.initialize() and mt5.login(login, password=password, server=server):
        scalping_loop()
    else:
        print("MT5 login failed:", mt5.last_error())
