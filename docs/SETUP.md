# Setup

## 1. Prerequisites

- Windows 10/11 (the `MetaTrader5` Python package is Windows-only).
- A running **MetaTrader 5** terminal, logged into a **demo** account, "Algo Trading" enabled.
- Python 3.10+ (3.12 tested). `uv` is optional but faster.
- DeepSeek Harness (optional, for the skill + timer loop).

## 2. Install

```powershell
git clone https://github.com/ArcadiaUZ/xau-trader-agent.git
cd xau-trader-agent
.\scripts\install.ps1 -DemoLogin <your-demo-login>
```

The script creates `.venv`, installs the package, writes `.env` (copy of `.env.example`) and runs
`tests/loop_test.py` (dry-run only).

`XAU_TRADER_LOGINS` is the **whitelist**: an empty value means no order can ever be sent. Fill it
with your demo login(s) only. `XAU_TRADER_BLOCKED` must contain every prop/real login you own.

## 3. Verify

```powershell
.\venv\Scripts\python.exe tests\loop_test.py        # decision matrix, dry-run
.\venv\Scripts\python.exe tests\dry_run_test.py      # idea + order request, dry-run
.\venv\Scripts\python.exe tests\mcp_client_test.py   # MCP stdio handshake
.\venv\Scripts\python.exe -m trader.loop --no-render  # one full tick
```

`shots/loop-last.json` holds the tick result, `trader/JOURNAL.md` the log.

## 4. Add the skill to DeepSeek Harness

```powershell
.\scripts\install-skill.ps1
```

This copies `skills/xau-trader` to `%USERPROFILE%\.dsh\skills\xau-trader`. The filesystem skill
provider watches that root, so the catalog refreshes without a restart. Single-project install:
copy the folder to `<project>\.dsh\skills\xau-trader`.

## 5. Register the MCP server

```powershell
.\scripts\register-mcp.ps1 -DemoLogin <your-demo-login>
```

Then **restart DeepSeek Harness**. The tools appear under the `xau-trader` server name
(`xau_status`, `xau_analyze`, `xau_tick`, ...).

Manual alternative - append to `~/.dsh/profiles/desktop/cordis.patch.yml`:

```yaml
- insert:
    - id: mcp-xau-trader
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: xau-trader
        transport: stdio
        command: cmd.exe
        args:
          - '/d'
          - '/c'
          - cd /d C:\path\to\xau-trader-agent && .venv\Scripts\python.exe -m trader.mcp_server
        env:
          PYTHONIOENCODING: utf-8
          XAU_TRADER_LOGINS: '12345678'
```

Any MCP client works the same way (Claude Desktop, Cursor, ...): command
`C:\path\to\xau-trader-agent\.venv\Scripts\python.exe`, args `["-m", "trader.mcp_server"]`,
cwd = repo, env `PYTHONIOENCODING=utf-8` and `XAU_TRADER_LOGINS=<demo login>`.

## 6. Timers (DeepSeek Harness)

Create them in the session that should run the loop (`schedule_create`, target `this_session`):

| time (UTC+5) | rrule body | purpose |
|---|---|---|
| 11:05 Mon-Fri | `FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR` | main cycle after Asia close |
| 20:45 Mon-Fri | same | forced flat |
| 21:00 Mon-Fri | same | nightly report |
| dynamic | `FREQ=DAILY;COUNT=1` | next wake from `next_wake.at` |

DTSTART format: `DTSTART;TZID=Asia/Tashkent:20261116T110500`.

## 7. Going live (demo only)

1. `state.json` -> `{"loop": {"live": true}}` (or call `xau_tick(live=true)`).
2. Confirm `xau_status` shows `mode: DEMO` and your login.
3. Watch the first few ticks; each one lands in the journal.

Pause: set `live` back to `false`. Emergency close: `xau_flat(live=true)`.

## Troubleshooting

| symptom | fix |
|---|---|
| `MT5 initialize failed` | terminal not running / not logged in; start it first |
| `login ... ruxsat etilmagan` | `XAU_TRADER_LOGINS` missing in the MCP env |
| `trade_allowed=False` | enable Algo Trading in the terminal |
| `no rates ...` | wrong symbol name; set `XAU_TRADER_SYMBOLS` |
| charts empty | market closed (weekend) - history exists but the render is flat |
| `ModuleNotFoundError: trader` | run from the repo root, or `pip install -e .` |
