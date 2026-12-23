# Reverse engineering notes (agy feature gating)

## 结论链（v1.6.3, 2026-12）

1. `codeassistclient.(*CodeAssistClient).ShouldUseExperimentSnapshot` 判断认证方式：
   - `gateway`、`gemini_api_key`、`adc`（默认）、`business_agent_platform_paygo` → 使用内嵌快照
   - 其他（OAuth/consumer）→ 用在线 Mendel，实验就是服务端下发的

2. 快照由 `snapshotmendelfp` 加载（`ensureLoaded` 读内嵌文件，`(*cohortSnapshot).materialize` / `responseForModel` 按 `base`/`subclients`/`os`/`model_profiles`/`models`/`enterprise` cohort 叠加）。

3. v1.6.3 的 `base` 缺 `enable-teamwork-subagent`、`enable-owl-slash-command`；`enterprise`（`CLI,linux` 等）里是 `true`。
   所以 API key/gateway 认证下两开关按 false 处理。

4. 开关的消费点：
   - `/teamwork` 可见性：`slashcommands.GetSystemSlashCommands` → `slashcommands.init.func12` → `slashcommands.hasBuiltinAgents("teamwork")`
   - `/boost` 可见性：`slashcommands.boostEnabled` → `hasBuiltinAgents("DeepCoder","DeepInvestigator")`
   - 默认子代理集合：`agents.defaultBuiltinSubagentNames` 读 `enable-owl-slash-command` 决定是否加入 `DeepCoder`/`DeepInvestigator`
   - 默认 agent 配置：`config.buildDefaultAgent` 读两个开关决定 allowed subagents / `teamwork`
   - `teamwork` agent 自身 feature：`agents.init.func8`（需要 `enable-teamwork-subagent` 且 planner config 为 `CascadePlannerConfig_Google`/`_Conversational`）
   - subagent 执行：`handlers.(*InvokeSubagentHandler).Handle` 对 `teamwork` 检查 `disable-teamwork-forced-flash-model`，否则强制 Flash tier

5. 判定现象：`agy acp` 的 `session/new` 会推送 `available_commands_update`。OAuth 登录（Pro/Ultra）有 27 条（含 teamwork、boost）；`modelProvider: "gemini"` + 任意 `GEMINI_API_KEY` 只有 25 条（缺 teamwork、boost）。

## 如何再定位（新版本 / 结构变化）

工具有限但足够：二进制是 stripped Go PIE，仍带 pclntab 与 Go 类型信息。

1. 找函数地址：
   ```bash
   python3 scripts/pclntab_funcs.py agy --find snapshotmendelfp
   python3 scripts/pclntab_funcs.py agy --find boostEnabled
   python3 scripts/pclntab_funcs.py agy --addr 0xcff5160
   ```
   脚本解析 ELF 的 pclntab（`.lrodata` 内 magic `f1ffffff00000108`），用 `R_X86_64_RELATIVE` 的 addend 找 moduledata，从 `moduledata+176` 取 `text`（Go 1.24–1.27 布局），functab + `_func` 解出 `entryoff` / `nameOff`（Go 1.2x 的 funcnametab 是 NUL 结尾字符串）。
   拿到地址后：`objdump -d --start-address=0x... --stop-address=0x... agy`。

2. 找开关字符串的引用：扫描 `.text` 里指向字符串地址的 RIP-relative `lea`（REX 前缀 `0x48`/`0x4c`，opcode `8d`，modrm `& 0xc7 == 0x05`）。例：`enable-teamwork-subagent`、`enable-owl-slash-command` 会落到 `admincontrols`、`config.buildDefaultAgent`、`agents.defaultBuiltinSubagentNames`、`agents.init.func8`。

3. 找内嵌快照 JSON：`scripts/patch_agy.py` 用正则 `\{\s*"base"\s*:` 找候选并校验 `base`/`subclients`/`models`/`enterprise`。v1.6.3 位于 `.noptrdata`（文件偏移 `0x12bdd292`，vaddr `0x133dd292`），由一个 relocation 引用（`r_offset` 指向 `snapshotmendelfp` 的 embed 文件数据指针）。
   如果想确认：找 `snapshotmendelfp.ensureLoaded.func1`，其内部引用全局 `0x12ec3820` 等；对应 `.rela.dyn` 的 addend 就是 JSON 的 vaddr。

4. 验证：`scripts/verify_agy.py` 走 ACP：`initialize` → `session/new` → 等待 `session/update` 的 `available_commands_update`，检查 `availableCommands` 是否含 `teamwork` / `boost`。

5. 若快照结构调整：先确认 `base` cohort 的 JSON key 名没变；如果 flags 被移进别的 cohort（如 `subclients.CLI`），把三个 flag 注入到实际会被叠加的那个 cohort，保持等长（紧凑 JSON + 尾部空格）。
