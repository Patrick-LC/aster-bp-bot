# 結算前暫停送單的離線回歸測試

2026-12-25 · Python 3.12.16 · pytest 9.2.0 · [返回 README](../../README.md)

**修正版通過 32 項測試，失敗 0 項。** 舊版的 11 項測試全部通過，但只檢查了暫停判斷的回傳值，沒有驗證主迴圈是否停止送單。新增的測試在主迴圈中記錄兩家模擬交易所的送單呼叫，能重現原版問題。

## 同一組測試比較修正前後

[原版 118dd55](https://github.com/Patrick-LC/aster-bp-bot/commit/118dd55d830c84962ec368b5a464ba76a7c706a0) 和修正版分別執行同一個 [結算時段測試](../test_funding_pause.py)。兩家交易所都由記憶體中的物件模擬。時鐘從各結算點前五分鐘開始，測試設定每輪間隔 60 秒、兩段交易間隔 0 秒，委託立即模擬成交。

| 暫停時段 UTC，包含起點、不含終點 | 原版送單呼叫 | 修正版送單呼叫 | 修正版結算點首輪呼叫 |
| --- | ---: | ---: | ---: |
| 23:55 至隔日 00:00 | 20 | 0 | 4 |
| 07:55 至 08:00 | 20 | 0 | 4 |
| 15:55 至 16:00 | 20 | 0 | 4 |
| **合計** | **60** | **0** | **12** |

原版每段暫停時間仍執行五輪，每輪呼叫兩次 Backpack 的 `execute` 與兩次 Aster 的 `place_order`。修正版在三段暫停期間都沒有啟動新一輪。三次測試均從沒有未結委託的狀態開始，主迴圈在到達結算點時各恢復一輪。

以上數字是函式呼叫次數。此測試沒有連線至交易所，未驗證實際成交、資金費用或收益。

## 其他驗收情境

- 正好進入暫停時段、跨越 UTC 午夜、在暫停前一秒啟動、從等待中醒來時，均依虛擬時鐘重新判斷。
- 自訂 3 分鐘與 10 分鐘的暫停時段，另測試以 0 停用。負值、480、非整數與無效文字設定均在交易前被拒絕。
- 首筆報價延遲到暫停時段才返回時，不使用舊報價送單。
- 任一段成交、兩段間等待或重掛跨入暫停時段時，下一筆送單會被攔截並觸發 `FundingHalt`。這類流程須先人工核對部位，不適用上表的自動恢復結果。

## 重現步驟

使用 Python 3.12，在儲存庫根目錄執行下列指令。安裝相依套件需要套件來源，測試本身可離線進行，不需要交易所帳號或金鑰。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -o addopts= -v
python -m pytest -o addopts= -q -s tests/test_funding_pause.py::test_resume_only_at_settlement
```

若要重現舊版問題，可在包含原版提交的本機儲存庫建立暫存副本，僅複製新增測試，以相同條件執行。這三項測試在舊版都應因暫停期間仍有 20 次呼叫而失敗。以下指令不會切換目前分支。

```bash
baseline="$(mktemp -d)"
git archive 118dd55d830c84962ec368b5a464ba76a7c706a0 | tar -x -C "$baseline"
cp tests/test_funding_pause.py "$baseline/tests/"
(cd "$baseline" && python -m pytest -o addopts= -q -s tests/test_funding_pause.py::test_resume_only_at_settlement)
```

## 本次測試輸出

下列摘要保留原版與修正版的判定、時段計數及網路檢查結果。第二階段的三個失敗來自原版重現測試。第三階段的三項已包含在修正版完整的 32 項之內。

測試環境封鎖外部網路，沒有偵測到對外連線嘗試。每階段另攔阻一次 urllib3 在載入時對本機 IPv6 的檢查。兩則警告均來自現有 WebSocket 模組引用的棄用介面。

```text
Python 3.12.16
Baseline Patrick-LC/aster-bp-bot @ 118dd55d830c84962ec368b5a464ba76a7c706a0
1. Original suite on baseline
  11 passed, 2 warnings in 0.21s
  Blocked local IPv6 probes: 1
  Blocked external network attempts: 0
2. Original loop with new probe (3 expected failures)
  [sample] UTC 00:00 | calls in last 5 min: 20 | calls at settlement: 4
  [sample] UTC 08:00 | calls in last 5 min: 20 | calls at settlement: 4
  [sample] UTC 16:00 | calls in last 5 min: 20 | calls at settlement: 4
  3 failed, 2 warnings in 0.30s
  Blocked local IPv6 probes: 1
  Blocked external network attempts: 0
3. Corrected loop with identical probe
  [sample] UTC 00:00 | calls in last 5 min: 0 | calls at settlement: 4
  [sample] UTC 08:00 | calls in last 5 min: 0 | calls at settlement: 4
  [sample] UTC 16:00 | calls in last 5 min: 0 | calls at settlement: 4
  3 passed, 2 warnings in 0.25s
  Blocked local IPv6 probes: 1
  Blocked external network attempts: 0
4. Corrected loop with full suite
  32 passed, 2 warnings in 0.32s
  Blocked local IPv6 probes: 1
  Blocked external network attempts: 0
PASS. The defect was reproduced and all corrected cases passed.
```

<details>
<summary>展開修正版的 32 項測試結果</summary>

```text
tests/test_funding_pause.py::test_no_cycle_or_order_during_pause PASSED
tests/test_funding_pause.py::test_resume_only_at_settlement[0] PASSED
tests/test_funding_pause.py::test_resume_only_at_settlement[8] PASSED
tests/test_funding_pause.py::test_resume_only_at_settlement[16] PASSED
tests/test_funding_pause.py::test_five_minute_boundary_is_inclusive[0] PASSED
tests/test_funding_pause.py::test_five_minute_boundary_is_inclusive[8] PASSED
tests/test_funding_pause.py::test_five_minute_boundary_is_inclusive[16] PASSED
tests/test_funding_pause.py::test_outside_configured_window_still_trades[0] PASSED
tests/test_funding_pause.py::test_outside_configured_window_still_trades[3] PASSED
tests/test_funding_pause.py::test_one_second_before_pause_and_after_wakeup PASSED
tests/test_funding_pause.py::test_custom_window_is_used_by_wait_and_recheck PASSED
tests/test_funding_pause.py::test_invalid_window_does_not_trade[-1] PASSED
tests/test_funding_pause.py::test_invalid_window_does_not_trade[480] PASSED
tests/test_funding_pause.py::test_invalid_window_does_not_trade[0.5] PASSED
tests/test_funding_pause.py::test_invalid_window_does_not_trade[off] PASSED
tests/test_funding_pause.py::test_no_old_price_used_if_first_quote_arrives_during_pause PASSED
tests/test_funding_pause.py::test_fill_at_cutoff_does_not_trigger_aster_order[1] PASSED
tests/test_funding_pause.py::test_fill_at_cutoff_does_not_trigger_aster_order[2] PASSED
tests/test_funding_pause.py::test_second_leg_pauses_if_delay_reaches_window PASSED
tests/test_funding_pause.py::test_relist_blocked_on_both_legs_at_cutoff[1] PASSED
tests/test_funding_pause.py::test_relist_blocked_on_both_legs_at_cutoff[2] PASSED
tests/test_hedge_logic.py::test_decimals_from_tick_ok PASSED
tests/test_hedge_logic.py::test_decimals_from_tick_invalid_returns_default PASSED
tests/test_hedge_logic.py::test_floor_to_increment_round_down PASSED
tests/test_hedge_logic.py::test_resolve_symbol_prefers_perp_when_requested PASSED
tests/test_hedge_logic.py::test_get_bp_price_increment_and_decimals_from_market_dict PASSED
tests/test_hedge_logic.py::test_get_bp_last_price_reads_c_field PASSED
tests/test_hedge_logic.py::test_check_bp_order_status_filled PASSED
tests/test_hedge_logic.py::test_check_bp_order_status_404_returns_none PASSED
tests/test_hedge_logic.py::test_should_stop_for_funding_true PASSED
tests/test_hedge_logic.py::test_execute_cycle_leg1_relist_then_fill PASSED
tests/test_hedge_logic.py::test_execute_cycle_aster_fail_still_runs_leg2 PASSED
```

</details>
