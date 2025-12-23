import os
import json
import time
from datetime import datetime, timedelta

import MetaTrader5 as mt5

# --- Config ---
PARAMS_PATH = os.path.join('results', 'ar_audusd_m15_params.json')
DEFAULT_VOLUME = 0.01  # lots
COMMENT = 'AR_M15_limit_5s'
FORECAST_THRESHOLD_PCT = 0.0  # minimum edge to act (0 disables)
TIMEFRAME_STR = 'M15'  # enforce 15m timeframe

TIMEFRAME_MAP = {
    'M1': mt5.TIMEFRAME_M1,
    'M5': mt5.TIMEFRAME_M5,
    'M15': mt5.TIMEFRAME_M15,
    'M30': mt5.TIMEFRAME_M30,
    'H1': mt5.TIMEFRAME_H1,
}


def load_params(path):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Params file not found: {path}")
    with open(path, 'r') as f:
        d = json.load(f)
    symbol = d.get('symbol', 'AUDUSD')
    tf_str = TIMEFRAME_STR  # enforce 15m
    p = int(d['p'])
    mu = float(d['mu'])
    coeffs = [float(x) for x in d['coeffs']]
    return symbol, tf_str, p, mu, coeffs


def get_last_closes(symbol: str, timeframe_str: str, count: int):
    tf = TIMEFRAME_MAP.get(timeframe_str)
    if tf is None:
        raise ValueError(f"Unsupported timeframe: {timeframe_str}")
    rates = mt5.copy_rates_from_pos(symbol, tf, 0, count)
    if rates is None or len(rates) < count:
        raise RuntimeError(f"Not enough rates fetched for {symbol} {timeframe_str}: {rates}")
    closes = [r['close'] for r in rates]
    return closes

def get_last_closed_closes(symbol: str, timeframe_str: str, count: int):
    """Return closes for the last 'count' fully closed candles (exclude current forming bar)."""
    tf = TIMEFRAME_MAP.get(timeframe_str)
    if tf is None:
        raise ValueError(f"Unsupported timeframe: {timeframe_str}")
    # Fetch one extra to drop the current forming candle
    rates = mt5.copy_rates_from_pos(symbol, tf, 0, count + 1)
    if rates is None or len(rates) < count + 1:
        raise RuntimeError(f"Not enough rates fetched for {symbol} {timeframe_str}: {rates}")
    closes = [r['close'] for r in rates[:-1]]
    if len(closes) != count:
        raise RuntimeError("Unexpected close count after excluding current bar")
    return closes


def compute_forecast(mu: float, coeffs: list[float], closes: list[float]) -> float:
    p = len(coeffs)
    if len(closes) < p:
        raise ValueError("Insufficient closes for forecast")
    # y_t = mu + phi1*y_{t-1} + ... + phi_p*y_{t-p}
    y = 0.0
    for i in range(p):
        y += coeffs[i] * closes[-(i+1)]
    return mu + y


def normalize_volume(vol: float, info) -> float:
    step = info.volume_step
    vmin = info.volume_min
    vmax = info.volume_max
    # round down to nearest step
    steps = max(1, int(vol / step))
    vol_norm = steps * step
    vol_norm = max(vmin, min(vmax, vol_norm))
    return vol_norm


def compute_limit_price(side: str, tick, info) -> float:
    point = info.point
    # Minimum distance in points (broker constraint)
    min_pts = max(info.trade_stops_level, 10)
    offset = min_pts * point
    if side == 'buy':
        # Buy limit must be below Ask
        return max(0.0, tick.ask - offset)
    else:
        # Sell limit must be above Bid
        return tick.bid + offset

def place_limit_at_last_close(symbol: str, side: str, last_close: float, tick, info):
    """Attempt to place limit exactly at last close; if rejected, fallback to broker-safe price."""
    expiration_dt = datetime.now() + timedelta(seconds=5)
    expiration_ts = int(expiration_dt.timestamp())

    # Primary attempt: price = last_close
    req = {
        'action': mt5.TRADE_ACTION_PENDING,
        'symbol': symbol,
        'volume': 0.0,  # placeholder; will be set by caller
        'type': mt5.ORDER_TYPE_BUY_LIMIT if side == 'buy' else mt5.ORDER_TYPE_SELL_LIMIT,
        'price': last_close,
        'deviation': 10,
        'type_time': mt5.ORDER_TIME_SPECIFIED,
        'expiration': expiration_ts,
        'type_filling': mt5.ORDER_FILLING_RETURN,
        'comment': COMMENT,
    }
    return req

def wait_for_next_candle_open(symbol: str, timeframe_str: str):
    tf = TIMEFRAME_MAP.get(timeframe_str)
    rates = mt5.copy_rates_from_pos(symbol, tf, 0, 1)
    if rates is None or len(rates) < 1:
        raise RuntimeError("Unable to read last bar for candle sync")
    last_time = rates[0]['time']
    while True:
        time.sleep(1)
        r2 = mt5.copy_rates_from_pos(symbol, tf, 0, 1)
        if r2 and len(r2) == 1 and r2[0]['time'] != last_time:
            break

def current_signal_side(mu: float, coeffs: list[float], closes: list[float]) -> str:
    forecast = compute_forecast(mu, coeffs, closes)
    last_close = closes[-1]
    return 'buy' if forecast > last_close else 'sell'

def close_position_immediately(symbol: str, pos):
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        raise RuntimeError(f"symbol_info_tick failed for {symbol}")
    if pos.type == mt5.POSITION_TYPE_BUY:
        order_type = mt5.ORDER_TYPE_SELL
        price = tick.bid
    else:
        order_type = mt5.ORDER_TYPE_BUY
        price = tick.ask
    req = {
        'action': mt5.TRADE_ACTION_DEAL,
        'symbol': symbol,
        'position': pos.ticket,
        'volume': pos.volume,
        'type': order_type,
        'price': price,
        'deviation': 10,
        'comment': COMMENT,
    }
    res = mt5.order_send(req)
    return res


def place_limit_order(symbol: str, side: str, price: float, volume: float):
    expiration_dt = datetime.now() + timedelta(seconds=5)
    expiration_ts = int(expiration_dt.timestamp())

    req = {
        'action': mt5.TRADE_ACTION_PENDING,
        'symbol': symbol,
        'volume': volume,
        'type': mt5.ORDER_TYPE_BUY_LIMIT if side == 'buy' else mt5.ORDER_TYPE_SELL_LIMIT,
        'price': price,
        'deviation': 10,
        'type_time': mt5.ORDER_TIME_SPECIFIED,
        'expiration': expiration_ts,
        'type_filling': mt5.ORDER_FILLING_RETURN,
        'comment': COMMENT,
    }
    result = mt5.order_send(req)
    return result


def cancel_order(ticket: int):
    req = {
        'action': mt5.TRADE_ACTION_REMOVE,
        'order': ticket,
        'comment': COMMENT,
    }
    return mt5.order_send(req)


def main():
    # Initialize MT5 terminal
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")

    try:
        symbol, tf_str, p, mu, coeffs = load_params(PARAMS_PATH)

        # Ensure symbol is available
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"Failed to select symbol {symbol}")

        info = mt5.symbol_info(symbol)
        if info is None:
            raise RuntimeError(f"symbol_info failed for {symbol}")

        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError(f"symbol_info_tick failed for {symbol}")

        print("Syncing to next M15 candle open...")
        # Continuous loop: operate at each M15 candle boundary
        while True:
            # Wait for next candle open, then use prior closed candle's close
            wait_for_next_candle_open(symbol, tf_str)

            # Build inputs from last fully closed candles
            closes = get_last_closed_closes(symbol, tf_str, p)
            last_close = closes[-1]
            forecast = compute_forecast(mu, coeffs, closes)

            edge_pct = 100.0 * (forecast - last_close) / last_close if last_close else 0.0
            side = 'buy' if forecast > last_close else 'sell'

            if abs(edge_pct) < FORECAST_THRESHOLD_PCT:
                print(f"[{datetime.now()}] Edge {edge_pct:.4f}% < threshold; skipping this candle.")
                continue

            volume = normalize_volume(DEFAULT_VOLUME, info)

            # Prepare request to place limit at last close
            tick = mt5.symbol_info_tick(symbol)
            req = place_limit_at_last_close(symbol, side, last_close, tick, info)
            req['volume'] = volume
            print(f"[{datetime.now()}] Placing {side.upper()}_LIMIT on {symbol} {tf_str}:\n"
                  f"  last={last_close:.5f} forecast={forecast:.5f} edge={edge_pct:.4f}%\n"
                  f"  volume={volume} price={req['price']:.5f} expires in 5s")

            res = mt5.order_send(req)
            if res is None:
                print("order_send returned None; retry next candle")
                continue

            print(f"Result: retcode={res.retcode} order={getattr(res, 'order', None)} comment={res.comment}")
            if res.retcode != mt5.TRADE_RETCODE_DONE:
                # Fallback with broker-safe price
                fallback_price = compute_limit_price(side, tick, info)
                print(f"Last-close price rejected; retry with broker-safe price {fallback_price:.5f}")
                req['price'] = fallback_price
                res = mt5.order_send(req)
                print(f"Fallback result: retcode={res.retcode} order={getattr(res, 'order', None)} comment={res.comment}")
                if res.retcode != mt5.TRADE_RETCODE_DONE:
                    print("Order not accepted after fallback; skipping this candle.")
                    continue

            order_ticket = res.order

            # Capture positions before waiting
            pre_positions = mt5.positions_get(symbol=symbol) or []
            pre_count = len(pre_positions)

            # Wait up to 5 seconds for potential trigger
            time.sleep(5)

            # Cancel if still pending
            pending_orders = mt5.orders_get(ticket=order_ticket)
            if pending_orders:
                print("Pending order still active; cancelling.")
                cancel_res = cancel_order(order_ticket)
                print(f"Cancel retcode={cancel_res.retcode} comment={cancel_res.comment}")
                continue
            else:
                print("Order no longer pending (triggered or expired).")

            # Determine if a new position was opened
            post_positions = mt5.positions_get(symbol=symbol) or []
            filled_position = None
            if len(post_positions) > pre_count:
                filled_position = post_positions[-1]
            else:
                deals = mt5.history_deals_get(datetime.now() - timedelta(minutes=15), datetime.now())
                if deals:
                    for d in deals:
                        if getattr(d, 'order', None) == order_ticket:
                            curr_positions = mt5.positions_get(symbol=symbol) or []
                            filled_position = curr_positions[0] if curr_positions else None
                            break

            if filled_position is not None:
                pos_side = 'buy' if filled_position.type == mt5.POSITION_TYPE_BUY else 'sell'
                print(f"Position filled: ticket={filled_position.ticket} side={pos_side} volume={filled_position.volume}")

                # Wait for next M15 candle open
                print("Waiting for next M15 candle open to evaluate flip...")
                wait_for_next_candle_open(symbol, tf_str)

                closes2 = get_last_closed_closes(symbol, tf_str, len(coeffs))
                new_side = current_signal_side(mu, coeffs, closes2)
                if new_side != pos_side:
                    print(f"Signal flipped to {new_side}; closing position.")
                    close_res = close_position_immediately(symbol, filled_position)
                    print(f"Close retcode={close_res.retcode} comment={close_res.comment}")
                else:
                    print("Signal unchanged; position kept.")
            else:
                print("No position opened from the order (expired or not filled).")
    finally:
        mt5.shutdown()


if __name__ == '__main__':
    main()
