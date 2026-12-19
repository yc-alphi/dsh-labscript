# dsh-labscript（中文说明，0.4.0）

在 DeepSeek Harness（DSH）里控制 labscript-suite 实验。0.4.0 起这个仓库只保留 DSH 适配层：
10 个 `labs_*` 工具、`labscript` runtime skill、DSH 的 allowed-once 审批接入，以及
`/dsh-labscript/api` 配置/诊断路由。工具实现、Python bridge、协议执行、lyse 多枪分析、mock
后端、MCP stdio server 都在伴随仓库 `labscript-mcp`。

## 两个仓库

- `dsh-labscript`：DSH 插件（本仓库）；依赖 `labscript-mcp`。
- `labscript-mcp`：host 无关核心 + Python + MCP server；版本 0.4.0。

## 安装

在 DSH profile 中添加 `"dsh-labscript": "^0.4.0"`（并在 `dsh.profile.bundles` 里加入
`"dsh-labscript"`），执行 `pnpm install` 并重启 DSH。`labscript-mcp@^0.4.0` 会作为依赖自动
安装。完整步骤见 [INSTALL.zh.md](INSTALL.zh.md)。

## 工具（10 个）

工具描述和行为在 `labscript-mcp` 仓库中维护，这里只列名称：

| 工具 | 作用 |
|---|---|
| `labs_doctor` | 只读诊断：python、依赖、路径、版本、审批状态 |
| `labs_status` | 读面板、shots、pending 进度、快照目录 |
| `labs_set` | 写面板 globals；写前快照，写后读回 |
| `labs_engage` | 提交当前面板；真机需 allowed-once 审批 |
| `labs_wait` | 等 run 完成；协议则收尾并执行声明的 analysis |
| `labs_data` | 读 run HDF5、scan 表、扩展结构 |
| `labs_analysis` | 重托管 lyse 多枪分析脚本，写自己的产物/日志 |
| `labs_branch` | 只读检查 labscript 分支可达性 |
| `labs_protocol` | list / show / run YAML 固定操作协议 |
| `labs_restore` | 用写前快照恢复面板 |

`labscript` skill 提供操作顺序和停止规则：先读现场、稳定流程优先协议、提交后可以结束回合、
不猜面板状态、不编造缺失数字。

## 配置

DSH profile 的 `cordis.patch.yml` 里配置，键与 `labscript-mcp` 完全相同：

    - id: dsh-labscript
      name: dsh-labscript
      config:
        backend: mock-labscript        # 真机显式写 labscript
        python: /path/to/python3
        protocolsDir: /path/to/protocols
        # runmanager: { host: 127.0.0.1, port: 42523 }   # 不写就读取 labconfig
        pathMap:
          - { remotePrefix: "Z:/data", localPrefix: "/mnt/data" }
        postprocess:
          entry: my_analysis.analyze:analyze
          pythonPaths: [/path/to/my_analysis]
        analysis:
          enabled: true
          scriptDirs: [/path/to/lyse_multishot_scripts]
          logRoot: /path/to/analysis_logs
          timeoutS: 180

完整键、协议 YAML、analysis 与后处理说明、所有边界在 `labscript-mcp` 仓库的 README 和
`docs/ENGAGE.md` 中。

## DSH 专属行为

- 真机 `labs_engage` / `labs_protocol run` 通过 DSH 审批服务请求 `allowed-once`；拒绝或没有
  审批服务时安全失败。面板写入不弹审批。审批不是硬件联锁。
- 网页配置页编辑 `backend`、`python`、`runmanager`、`protocolsDir`；其余高级键留在 profile。
- 运行状态默认 `$DSH_HOME/labscript-state.json`；快照和 mock 状态保持
  `~/.dsh-labscript/` 默认值。
- 同一 runmanager 同时只挂一个控制端。MCP server 在 `labscript-mcp` 包中，不要和 DSH 插件
  同时连同一个面板；没有跨进程锁。
- `hard_limits` / `run_limits.maxTotalShots` 是数值守卫，不是安全联锁。
- 编译错误只出现在 runmanager 的 output tab，工具读不到；没有 abort 工具，停 BLACS 队列属于
  操作员在 BLACS GUI 的工作。

## 开发与测试

    npm install
    npm test        # 8 个测试：client bundle + DSH 适配层集成

测试使用 JavaScript 假 bridge，不需要 Python。覆盖 10 工具挂载、skill 注册、allowed-once
审批（通过/拒绝/缺失审批服务）、`/dsh-labscript/api` 路由和 DSH 默认目录。
