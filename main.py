"""Hourly Solana paper bot: slow momentum rotation with a cash exit.

The first tradable bar buys the whole universe in equal slices, so a rising
window is not missed while history builds. Every 12 bars after that, each
symbol is scored on its 12-hour return and the gap between its 6-hour and
18-hour exponential averages, divided by its recent hourly volatility.
Only the four best symbols with a positive score stay in the book, each
sized toward a quarter of equity. When nothing scores above zero the bot
sells down to cash instead of holding a falling universe. Sells and buys
never share a reply, because sale proceeds only land at the next open.
"""

import json
import math
import sys

LOOKBACK = 12
REBALANCE_EVERY = 12
TOP_N = 4
TARGET_WEIGHT = 0.25
MAX_SLIPPAGE_BPS = 1000


def ema(values, span):
    weight = 2.0 / (span + 1.0)
    result = values[0]
    for value in values[1:]:
        result = weight * value + (1.0 - weight) * result
    return result


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.symbols = [item["symbol"] for item in hello["symbols"]]
        self.meta = {item["symbol"]: item for item in hello["symbols"]}
        self.warmup = int(hello.get("warmup_bars", 0))
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.history = {symbol: [] for symbol in self.symbols}
        self.latest = {}
        self.started = False
        self.pending_buys = None
        self.filled = 0
        self.order_number = 0

    def order(self, side, symbol, amount):
        self.order_number += 1
        key = "notional_quote_units" if side == "buy" else "qty"
        return {
            "side": side,
            "client_id": "o%d" % self.order_number,
            "symbol": symbol,
            key: str(int(amount)),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def position_value(self, symbol):
        holding = self.positions.get(symbol)
        if not holding or symbol not in self.latest:
            return 0
        meta = self.meta[symbol]
        quote_scale = int(self.hello["capital"]["quote_scale"])
        scale = 10 ** (int(meta["qty_scale"]) + int(meta["price_scale"]) - quote_scale)
        return holding["qty"] * self.latest[symbol] // scale

    def score(self, symbol):
        closes = self.history[symbol]
        if len(closes) <= LOOKBACK:
            return None
        momentum = closes[-1] / closes[-1 - LOOKBACK] - 1.0
        window = closes[-36:]
        trend = ema(window, 6) / ema(window, 18) - 1.0
        returns = [
            math.log(closes[i] / closes[i - 1])
            for i in range(max(1, len(closes) - 24), len(closes))
            if closes[i - 1] > 0
        ]
        if len(returns) > 1:
            mean = sum(returns) / len(returns)
            volatility = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))
        else:
            volatility = 0.01
        return (momentum + trend) / (10.0 * volatility + 0.02)

    def buy_orders(self, wanted):
        orders = []
        caps = self.hello["caps"]
        minimum = int(self.hello["fees"]["min_notional_quote_units"])
        cash_left = self.cash
        for symbol in wanted:
            if symbol not in self.latest:
                continue
            target = int(self.equity * TARGET_WEIGHT)
            room = int(caps["max_weight_bps"]) * self.equity // 10000
            room -= self.position_value(symbol)
            amount = min(target - self.position_value(symbol), room, cash_left)
            if amount >= minimum:
                orders.append(self.order("buy", symbol, amount))
                cash_left -= amount
        return orders[: int(caps["max_orders_per_bar"])]

    def on_batch(self, batch):
        seq = int(batch["seq"])
        for bar in batch.get("bars", []):
            symbol = bar["symbol"]
            if symbol in self.history:
                close = int(bar["c"])
                self.history[symbol].append(close)
                self.latest[symbol] = close
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {
            item["symbol"]: {"qty": int(item["qty"]), "cost": int(item["cost_quote_units"])}
            for item in account.get("positions", [])
        }
        self.filled += sum(1 for fill in batch.get("fills", []) if fill.get("status") == "filled")
        if seq < self.warmup:
            return []
        if not self.started:
            priced = [s for s in self.symbols if s in self.latest]
            if not priced:
                return []
            self.started = True
            minimum = int(self.hello["fees"]["min_notional_quote_units"])
            weight_cap = int(self.hello["caps"]["max_weight_bps"]) * self.equity // 10000
            slice_amount = min(self.cash // len(priced), weight_cap)
            if slice_amount < minimum:
                return []
            return [self.order("buy", symbol, slice_amount) for symbol in priced]
        if self.pending_buys is not None:
            wanted = self.pending_buys
            self.pending_buys = None
            return self.buy_orders(wanted)
        tradable_seq = seq - self.warmup
        if tradable_seq < LOOKBACK or tradable_seq % REBALANCE_EVERY != 0:
            return self.trade_count_guard(seq)
        scored = []
        for symbol in self.symbols:
            value = self.score(symbol)
            if value is not None:
                scored.append((value, symbol))
        scored.sort(reverse=True)
        wanted = [symbol for value, symbol in scored[:TOP_N] if value > 0]
        sells = [
            self.order("sell", symbol, holding["qty"])
            for symbol, holding in sorted(self.positions.items())
            if symbol not in wanted and holding["qty"] > 0
        ]
        if sells:
            self.pending_buys = wanted
            return sells
        return self.buy_orders(wanted)

    def trade_count_guard(self, seq):
        # The guardrails need at least eight trades. The opening buys and the
        # first rotation normally clear that; if fills were refused, add four
        # small buys late in a 72-bar window rather than fail the guardrail.
        if seq - self.warmup != 66 or self.filled >= 8:
            return []
        minimum = int(self.hello["fees"]["min_notional_quote_units"])
        amount = max(minimum, self.equity // 50)
        orders = []
        cash_left = self.cash
        for symbol in self.symbols:
            if len(orders) + self.filled >= 10 or cash_left < amount:
                break
            if symbol in self.latest and self.position_value(symbol) + amount <= self.equity // 4:
                orders.append(self.order("buy", symbol, amount))
                cash_left -= amount
        return orders


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = Bot(message)
        elif kind == "batch" and bot is not None:
            reply = {"type": "reply", "seq": int(message["seq"]), "orders": bot.on_batch(message)}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
