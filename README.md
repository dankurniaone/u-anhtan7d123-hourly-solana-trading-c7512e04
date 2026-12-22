# Hourly Solana Trading Bot

[![make.fun](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-c7512e04.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-c7512e04)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-c7512e04/dankurniaone/u-anhtan7d123-hourly-solana-trading-c7512e04/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-c7512e04)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-c7512e04/dankurniaone/u-anhtan7d123-hourly-solana-trading-c7512e04/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-c7512e04)

Entry for the [make.fun bounty](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-c7512e04).

`main.py` speaks the bars-replay protocol on stdin and stdout, standard library only. It opens with equal slices of the universe, then reviews every 12 bars. Each symbol is scored on its 12-hour return and the gap between its 6-hour and 18-hour averages, divided by recent volatility. The four best positive scores stay, sized toward a quarter of equity each. When nothing scores above zero, the bot sells down to cash. Buys wait one bar after sells, because sale proceeds land at the next open.

On the kit dev window, a local replay with 15 bps of cost per side put this at about -327 USDC over 136 bars, against about -858 for equal buy-and-hold. That window fell the whole way, so it says more about the cash exit than about a rising market. The opening buys keep the bot invested while history builds, which is the part meant to track a rise.
