# 10U 战神 · ETH 期权守护（10u-warrior-skill）

> 给「10U 战神」小资金实盘用的 ETH 期权守护技能。**默认只读（dry run），不会下单。**
> 免费、MIT、无依赖（Python 3.8+ 标准库），不需要注册任何第三方服务。

这是从实盘里长出来的一个 Agent Skill：我在 Gate 上用 9.28 USDT 买了 20 张
`ETH_USDT-20270108-1600-C`，用下面这套规则自动管它。

## 规则（config.json）

| 规则 | 默认 | 说明 |
|---|---|---|
| `stop_eth` | 1515 | ETH 跌破 → 全平（TP1 之前） |
| `tp1_eth` | 1600 | ETH 到 → 卖 `tp1_fraction`（默认一半） |
| `trail_pct` | 0.03 | TP1 之后，记最高 ETH，回撤 3% → 清剩余 |
| `mark_tp` | 95 | 权利金 ≥ 95 → 再卖剩余的一半 |
| `last_exit_utc` | 2027-01-06 08:00 | 到期前 48h 强制清仓 |

所有平仓都是 `reduce_only: true`，**不可能开出新仓**。

## 用法

```bash
git clone <this repo> 10u-warrior-skill
cd 10u-warrior-skill
cp templates/config.example.json config.json     # 改合约、阈值
set GATE_API_KEY=...        # Windows: setx / PowerShell: $env:GATE_API_KEY=...
set GATE_API_SECRET=...
python scripts/guard.py --config config.json    # 默认 dry_run=true
```

先看它打印 `[DRY RUN] would sell ...`，确认规则没错，再把 `config.json` 里 `dry_run` 改 false。

单次检查：`python scripts/guard.py --once`（只跑一次就退出，方便 cron/task）

## 目录

```
SKILL.md                      # Agent Skill 清单（给 AI 读的说明书）
scripts/guard.py              # 守护循环（标准库）
templates/config.example.json # 阈值模板
templates/ledger.example.json # 10U 实盘公开账本模板
templates/tradelog.example.csv# 交易日志（每笔一行）
LICENSE                       # MIT
```

## 风险声明

- 期权是高风险品种，**买方可能亏光全部权利金**。这不是投资建议，也不承诺收益。
- 本脚本只按你写的规则发 reduce-only 限价单；成交价、滑点、断网、交易所 API 变更都可能影响结果，请自己测试并承担风险。
- 只用你亏得起的钱。

## 实测背景（2026-12-30）
- 本金 9.28 U：20 张 ETH 1/8-1600C，开仓 46.4（ETH 1557）。
- 12-30 00:53：ETH 1543.5，mark 35.07，浮动 -2.27 U（未到任何触发线）。
- 完整记录：https://www.stonevast.com/10u.html
