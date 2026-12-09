@echo off
REM Download 1-min NIFTY/SENSEX candle data to D:\algobani\candle-data
REM Double-click or run from cmd

set WSLPATH=/mnt/c/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader
wsl bash -c "cd '%WSLPATH%' && bash deploy/download_candles.sh"
pause
