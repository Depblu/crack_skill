---
name: agy-binary-patch
description: Reverse-engineer and patch the agy (antigravity CLI, Go/ELF PIE, stripped) binary — recover function names from pclntab, resolve string/type references, patch .text/.rodata/.data/.rela.dyn, verify with gdb and a logging HTTP proxy. Use when investigating or modifying agy's model routing (orchestrator planner/executor, BYOM/custom models), or when repeating the same workflow against a new agy version.
---

# agy binary reverse-engineering & patching

## 基本约束

- 只改拷贝 `agy-exp`，原 `agy` 不动；改前后 `md5sum agy` 必须一致。
- 改完立刻用 `md5sum` 记录 `agy-exp` 版本，并在改动前备份上一版（`agy-exp.bakN`）。
- 运行时用独立 `--app_data_dir=exp_dir`（落在 `~/.gemini/exp_dir`），不要污染默认 app data。
- 验证前先起本地 logging proxy，`GOOGLE_GEMINI_BASE_URL` 指向它，看请求路径里的模型名判断是否生效。

## 工具脚本（scripts/）

| 脚本 | 用途 |
|---|---|
| `dis.py` | 从 pclntab 恢复 `VA size name` 列表到 `/tmp/agy_funcs.txt`；`dis <addr\|substr>` 带符号与字符串注释反汇编 |
| `dis_at.py` | `python3 /tmp/dis_at.py begin end` 反汇编指定范围，自动注释目标函数名和字符串字面量 |
| `xrefs2.py` | `python3 -P xrefs2.py agy <hexVA>...` 全 .text 扫描 rip-relative 引用（end 偏移 4..7 全试），比 objdump 全量快 |
| `findstrref.py` | 旧版串引用查找（objdump 全量，慢，仅小范围用） |
| `gotypes.py` | moduledata 解析 Go rtype（本机版本偏移不一定对，容易 break；可直接用 gdb 看对象字段代替） |
| `agy_proxy_raw.py` | 纯转发 + 记录 path/req_model/body 到 `/tmp/agy_req_N.body` |
| `agy_proxy_two.py` | 按前缀改写模型名（如 `gemini-4-carbon*` → `<main>-wb`）的验证用代理 |
| `gdb_val2.py` / `gdb_bp2.py` | 示例 gdb 脚本：`starti` → `info proc mappings` 取 PIE base → `break *base+off` → 读寄存器/内存；用于在 `ValidateCheckpointConfigForModelInfo` 处看 rdi 指向的 ModelInfo |

注意：脚本里硬编码了 `/home/lius/tmp/tmp1/tmp3/agy`、`/tmp/agy_funcs.txt` 等路径，换机器/换版本先改路径；`/tmp/dis.py` 会遮蔽标准库 `dis`，导致 `import numpy` 失败 → 用 `python3 -P` 运行脚本。

## 关键操作路径

1. 恢复函数表：跑 `dis.py` 生成 `/tmp/agy_funcs.txt`（271k 函数）。后续一切按 VA 查函数名。
2. 找入口：从日志字符串（`strings`/`find` 拿 VA）出发，用 `xrefs2.py` 找引用它的指令，再 `dis_at.py` 反汇编看上下文。
3. 静态数据对象：`.text` VA==文件偏移；`.data`/`.noptrdata` VA−文件偏移 = `0x600000`（用 `readelf -l` 的 program header 算，不要假设）。
   字符串指针在 `*.rela.dyn`（file 0xa380 起的 24 字节条目：`r_offset, r_info, r_addend`），改指针要改 addend。
4. 动态确认：gdb `starti` → `info proc mappings` 取 `agy-exp` 的 load base → `break *base+VA` → 打印 `$rdi/$rsi/...` 指向对象的内存（字段偏移见 `references/notes.md`）。
   对象字段不要猜：先看 `Get<Field>` 访问器（`mov 0xNN(%rax),%eax`）确认偏移。
5. 行为验证：`GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:<port> GEMINI_API_KEY=dummy ./agy-exp --app_data_dir=exp_dir --settings <file> --model <m> --dangerously-skip-permissions -p '<task>'`，看 proxy 日志里的 `path`，看 `~/.gemini/exp_dir/log/cli-*.log` 里的报错行。
6. 编排器（plan-execute）要靠 app state 里的字段触发：
   - 文件：`~/.gemini/exp_dir/jetski_state.pbtxt`（`--app_data_dir` 下；默认品牌时文件名是 `antigravity_state.pbtxt`，见 `jebox_state_store.New` @0xe725140）
   - proto text：`orchestrator_model: MODEL_PLACEHOLDER_M467`、`orchestrator_executor_model: MODEL_PLACEHOLDER_M1021`
   - `jetbox_state_pb.State` 字段号：`custom_models_config=11`、`orchestrator_model=63`、`orchestrator_executor_model=64`（optional enum `exa.codeium_common_pb.Model`）；解析走 `prototext.Unmarshal`（`parseAppState` @0xe723de0）

## 本轮结论（编排器用两个第三方模型）

- 编排器 `PlanExecute{Planner, Executor int32}` 只存枚举；`applyPlanExecuteConfig` @0xe159ac0 用 `Planner == Executor` 判单/双 agent。
- 所有 BYOM 自定义模型共用枚举 `0x146` (`MODEL_GOOGLE_GEMINI_INTERNAL_BYOM`)，靠 `CustomModelInfoOverride.model_name` 区分 → 两个自定义模型枚举相同会退化单 agent。要让 planner/executor 用两个不同第三方模型，必须给第二个模型占一个未用枚举（本轮用 `0x3fd` = `MODEL_PLACEHOLDER_M1021` 并把该枚举的 ModelInfo 模型名改成第二个模型）。
- 可用输入（实测）：`--settings` 里
  `{"modelProvider":"gemini","customModelsConfig":{"customModels":{"DeepSeek":{"modelName":"deepseek-v4.1-flash","maxTokens":1048576,"maxOutputTokens":65536}}}}`
  并 `--model deepseek-v4.1-flash`；需 `GEMINI_API_KEY` + `GOOGLE_GEMINI_BASE_URL`。
- 已验证的 patch 集与地址表见 `references/notes.md`（含每处 patch 的作用、尝试过但失败的路径、全部坑）。

## 最常见的坑（先看这里）

- `--settings` 的键是 `customModelsConfig`（不是 `customModels`）；其值是**嵌套** `{"customModels": {label: {...}}}`；字段 camelCase；`thinkingLevel` 必须是**字符串**（数字 → `invalid value`）。
- 非 `modelProvider:"gemini"` 模式下 `customModelsConfig` 在本轮没被 CLI 识别（`model X is not recognized as a known model or custom model in settings`）。
- gemini 模式下自定义模型拿到的枚举是占位枚举 `MODEL_PLACEHOLDER_M467`（467），其 ModelInfo 没有 `supports_model_info_override` → `CustomModelInfoOverride` 被忽略（日志 `Ignoring CustomModelInfoOverride for model ...`）。要同时 patch `maybeResolveRequestedModel` @0xbaea140 和 `config.GetModelInfoFromPlannerConfig` @0xbaf3a20 的"支持位"检查。
- 同一个枚举 id 在**两套 catalog** 里各有一份 ModelInfo：默认模式用 `modelcatalog.GetModelInfoMapWithContext` 的 map（0x3fd → 0x130c1660，名字指针在 `.rela.dyn`）；gemini 模式用 `geminimodels.Catalog` @0xc13c3e0（0x3fd → 静态表项 @0x130beff0，名字是指向 `"gemini-3.1-flash-image"` @0x935a906 的直接指针，表里指针由 init 填）。只改一份不生效——用 gdb 在 `ValidateCheckpointConfigForModelInfo` 看 rdi 的 `+0x38/0x40` 名字确认命中哪份。
- `validateConfig` 会算 `MaxTokenLimit(25536) <= plannerMaxTokens - plannerMaxOutputTokens`；若 catalog 条目的 MaxTokens/MaxOutputTokens 仍是 65536/65536 就必然失败（25536 > 0）→ 改大 MaxTokens、改小 MaxOutputTokens。
- 大文件别用 `np.int64` 全量数组（OOM）；分块 uint32 或 bytes.find。`pkill -f agy_proxy_raw` 会匹配到自己的 bash cmdline 把自己杀掉，用 `pgrep -af` 确认。
- gdb 的 `watch` 要设在写之前（例如 launchCLI 拿到 Store 指针后、初始化以前的写入抓不到）。

## 升级到新 agy 版本时

本 skill 里写死的 `VA`/文件偏移/原字节都是按某一版二进制算的，换版本后**必须重算**；方法论、脚本、字符串锚点基本不变。

保持不变（可直接复用）：
- 工具链与流程（pclntab 函数表、字符串锚点 + `xrefs2.py`、gdb 动态确认、proxy 验证）
- 关键函数名（pclntab 里保留 `store.eligibleOrchestratorCandidate`、`(*ServerBackend).applyPlanExecuteConfig`、`utils.ValidateCheckpointConfigForModelInfo`、`config.maybeResolveRequestedModel`、`config.GetModelInfoFromPlannerConfig`、`geminimodels.Catalog` 等）
- 日志/错误串锚点（`Custom model config override`、`Ignoring CustomModelInfoOverride`、`cannot exceed the planner model's context window limit`、`not recognized as a known model or custom model in settings`）
- 模型枚举 `MODEL_GOOGLE_GEMINI_INTERNAL_BYOM`（0x146）、settings 键 `customModelsConfig`、state 字段 `orchestrator_model`(63) / `orchestrator_executor_model`(64)

必须重算/复查（写进新版 notes）：
1. 新版 `md5sum`、`readelf -l` 段偏移（VA−文件 差值）、`.rela.dyn` 位置。
2. 重新生成 `/tmp/agy_funcs.txt`，按函数名查新地址；逐个确认 patch 点的原字节仍匹配（不匹配就重新反汇编找等价跳转）。
3. 确认两套 catalog 仍在、0x3fd（或其它空闲枚举）未被新版占用、静态 ModelInfo 表步长/条数、目标名字串长度（同长才能原地替换）。
4. 复查结论是否仍成立：新版可能已原生支持 orchestrator 自定义模型 / 默认模式识别 customModelsConfig —— 先用未打补丁的 `agy` 跑一次基线，确认哪些 patch 已不需要。
5. 复查校验算法（`ValidateCheckpointConfigForModelInfo` 的公式）与 `MaxTokenLimit` 计算方式是否变化。
6. 重跑验证：proxy 日志里 planner/executor 应是两个不同的 `path` 模型名，且 `agy` 原文件 md5 不变。

更新时：改 `references/notes.md` 的地址表/字节表与基线 md5，保留失败尝试与坑（除非新版已修复）。
