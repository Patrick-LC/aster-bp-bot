# ASTER-BP Hedge Bot

以 Python 串接 Backpack 與 Aster 永續合約 API 的跨交易所對沖原型。程式處理限價掛單、成交確認、逾時撤單與重掛，並在另一家交易所送出反向市價單。

**離線回歸測試通過 32 項。** 在三段各五分鐘的模擬結算前暫停期間，兩家模擬交易所收到的送單呼叫合計由 60 次降至 0 次。三次測試都在結算點恢復執行。

[查看測試結果與重現步驟](tests/results/funding-pause.md) · [主迴圈](scripts/hedge_bp_aster_futures_loop.py) · [設定與操作說明](README_hedge_futures.md)

## 結算前如何暫停

原版能判斷是否進入暫停時段，主迴圈卻只顯示提醒，仍然啟動下一輪交易。修正後，主迴圈會依判斷結果等待，並在每次送單前重新檢查時間。測試直接記錄 Backpack 的 `execute` 和 Aster 的 `place_order` 被呼叫的時間。

`trade.stop_before_funding_minutes` 預設為 5，接受 0 至 479 的整數，0 表示停用。程式依固定的 UTC 00:00、08:00、16:00 計算，未向交易所查詢個別合約的實際結算時間。

| 以 UTC 08:00 結算為例 | 程式行為 |
| --- | --- |
| 07:55:00 起，尚未啟動新一輪 | 等待並重讀時鐘，暫停開啟新一輪交易 |
| 第一筆報價在暫停期間才返回 | 捨棄報價，不送出首單 |
| 本輪已有委託，下一筆下單、重掛或對沖被攔下 | 拋出 `FundingHalt` 並退出，需人工核對兩邊的委託、成交與部位 |
| 08:00:00 起，原本在空閒等待 | 重新判斷時間，允許啟動下一輪交易 |

**風險界線**　暫停不會自動撤清既有掛單或平倉。先前的委託仍可能成交，留下單邊部位。程式因 `FundingHalt` 退出後不會在結算點自行重啟。

## 離線執行測試

在儲存庫根目錄使用 Python 3.12 環境執行。測試透過 [模擬交易所與時鐘](tests/fakes/) 取代外部服務，不需要交易金鑰或實盤設定檔。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -o addopts= -q
```

列出三個結算時段的送單呼叫次數可執行下列指令。

```bash
python -m pytest -o addopts= -q -s tests/test_funding_pause.py::test_resume_only_at_settlement
```

| 測試檔 | 覆蓋情境 | 本次通過 |
| --- | --- | ---: |
| [test_hedge_logic.py](tests/test_hedge_logic.py) | 價格精度、查單 404、重掛後成交、對沖失敗 | 11 |
| [test_funding_pause.py](tests/test_funding_pause.py) | 結算邊界、跨日、自訂時間、延遲報價、中途攔截與恢復 | 21 |

需要 Allure 測試資料時，可執行 `python -m pytest --alluredir=allure-results`。該目錄由本機產生，已列入 `.gitignore`。

## 對沖流程

1. Backpack 限價做空，確認成交後在 Aster 送出買入市價單。
2. 經過設定的等待時間後，Backpack 限價做多，確認成交後在 Aster 送出賣出市價單。
3. 兩段流程都會監控掛單狀態，逾時後嘗試取消並依最新價格重掛。

目前原型沿用查單回傳 404 時可能視為已成交的處理方式。離線測試只驗證程式行為，無法證明實際成交或對沖成功。
