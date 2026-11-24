# engage 到底检查什么

`labs_engage` 和 `labs_protocol run` 的 engage 路径，按实际抛错顺序列出。判据：
**runmanager 自己能接受的，工具就不要拒绝**；只保留"拒绝后能让局面更清楚"的检查。

| # | 检查 | 抛什么 | 结论 |
|---|---|---|---|
| 1 | 遗留 pending（旧 `RUN_PENDING` 硬闸） | `RUN_PENDING` | **已删除**（0.3.7）。改为 `resolvePending`：0 枪且超过 `engage.staleS` → 丢弃并报 `dropped_stale_pending`；其余 → 顶替并报 `superseded_pending`，不再阻止提交。 |
| 2 | `n_shots > run_limits.maxTotalShots`（工具层预检） | `HARD_LIMIT_EXCEEDED` | 保留。残留扫描轴能把 20 枪变成 1026 枪，这是硬预算；且在审批弹窗之前拒绝，不让人批准一个跑不起来的 run。 |
| 3 | 人工审批 | `APPROVAL_DENIED` | 保留（真硬件写面板）。 |
| 4 | `error_in_globals` | `GLOBALS_ERROR` | 保留。runmanager 编译前会自己失败，但错误被它吞进 output tab；这里提前拒绝能把原因直接说出来。 |
| 5 | `Run shot(s)` 复选框关闭 | `RUN_SHOTS_OFF` | 保留。关着时 engage 只编译不执行，那不是"跑一枪"。 |
| 6 | 桥接层 `check_limits(n_shots)` | `HARD_LIMIT_EXCEEDED` | 保留（与 2 同一额度，Python 端再拒一次）。 |
| 7 | 协议路径：panel n_shots ≠ 计划值 | `N_SHOTS_MISMATCH` | 保留。协议自己写的 set+scan 与预期不符，属协议 bug，不是操作员意图。 |
| 8 | 协议路径：协议用的 key 不在当前 labscript 里 | 额外审批一次 | 保留（可继续），因为 key 名打错时编译必失败。 |

新增（不是前置检查，是事后校验）：

9. `verify_engage`：engage 返回后轮询 run 目录，`engage.verifyS`（默认 8 s）内没有
   `*.h5` 出现 → `ENGAGE_NOT_STARTED`。**这是唯一能发现 runmanager 静默失败的办法**：
   它的 `on_engage_clicked` 把 `parse_globals` / `make_h5_files` 的异常只打到 GUI
   output box，远程调用照常返回。

## pending 的语义

pending 是插件的记账（`~/.dsh/labscript-state.json`），不是 runmanager 的状态，只用于
`labs_wait` 的默认目标。写入：`labs_engage` / `labs_protocol run`；清除：`labs_wait` 判到
complete，或下一次 engage 时的 `resolvePending`。跨会话保留是有意的
（重启后还能 `labs_wait` 那个 run），正因为如此，**它绝不能变成闸门**。

`labs_abort` 已从工具列表移除（0.3.7）：bridge 保留 `abort` 命令给内部/脚本使用，
agent 侧不再有 abort。要停已经交给 BLACS 的枪，用 dsh-labscript-ext 的 `labx_blacs pause/stop`。

## 仍然读不到的东西

runmanager 的 output tab 文本没有远程接口，所以编译错误原文只能由人贴。工具能做的是：
不再声称 `submitted`，把"目录没出现"作为失败说出来，并指向那个 tab。
