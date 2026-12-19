# 安装（DSH desktop profile，0.4.0）

## 0. 环境要求

- DSH >= 0.2，Node.js ^22.19 或 >= 24。
- Python >= 3.9。mock 模式只需 numpy >= 1.23、h5py >= 3.8；真机模式用 labscript-suite 的
  Python 环境（labscript、runmanager、labscript_utils、zprocess 可导入）。

## 1. 安装

在 DSH desktop profile 的 `package.json` 依赖里加入 `"dsh-labscript": "^0.4.0"`，并在
`dsh.profile.bundles` 里加入 `"dsh-labscript"`；然后在 profile 目录执行 `pnpm install` 并重启
DSH。`dsh-labscript` 会自动安装 `labscript-mcp@^0.4.0` 依赖，不需要另外安装 MCP 包（要使用
MCP host 时再单独安装 `labscript-mcp`）。

本地源码调试（可选）：先在 `dsh-labscript` 仓库执行 `npm install`，再把 profile 依赖写成
`"dsh-labscript": "link:<root>/dsh-labscript"`，执行 `pnpm install` 并重启。

## 2. 配置

优先在 DSH 界面配置：侧边栏 → 插件 → dsh-labscript，填 backend、python、runmanager
host/port、protocolsDir，保存后下一次工具调用生效（不用重启）。

高级配置（scriptsFile、hard limits、postprocess、analysis、pathMap、超时等）仍写在 profile 的
`cordis.patch.yml`：

    - id: dsh-labscript
      name: dsh-labscript
      config:
        backend: mock-labscript
        python: /path/to/python3
        protocolsDir: /path/to/protocols
        scriptsFile: /path/to/scripts.json
        hardLimitsFile: /path/to/hard_limits.json

完整配置键、协议 YAML、analysis 块和后处理说明在 `labscript-mcp` 仓库的 README 中。配置默认
`backend: mock-labscript`，真机必须显式写 `backend: labscript`。

## 3. 默认目录与隔离

- 运行状态：`$DSH_HOME/labscript-state.json`（未设置时是 `~/.dsh`）。
- 网页配置：`$DSH_HOME/labscript.config.json`（只存 backend/python/runmanager/protocolsDir）。
- 面板快照与 mock 状态：默认 `~/.dsh-labscript/panel_history`、`~/.dsh-labscript/mock`。
- MCP 入口属于 `labscript-mcp` 包，状态默认 `~/.labscript-mcp`。**同一 runmanager 同时只挂一个
  控制端**：不要一边运行本 DSH 插件，一边再启动 MCP server；没有跨进程锁。

## 4. 冒烟顺序

1. `labs_doctor`：确认 python/依赖/路径/版本身份；
2. mock：`labs_status` → `labs_protocol list` → `labs_protocol run demo_scan` → `labs_wait`；
3. 真机：只读 `labs_status` → 单键 `labs_set` + `labs_restore` → ≤10 shots →
   `labs_data` → 一条协议。

真机 engage / protocol run 会通过 DSH 审批服务请求一次 `allowed-once`；面板写入不弹审批。
