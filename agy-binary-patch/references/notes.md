# agy 1.6.4 逆向/补丁笔记（编排器第三方模型）

基线：`agy` md5 `de4cca7f0bf31782bbe653dc3f1eabe1`（ELF64 PIE，Go 1.28/fieldtrack，stripped）。
实验产物：`agy-exp` md5 `ed423b5553209d32696f69d7f989a2fd`（含全部 patch），`agy-exp.bak2`（上一版），`agy_exp_settings.json`。
`.text` 中 VA == 文件偏移。`.data`(file 0x12a08740 / VA 0x13008740) 与 `.noptrdata`(file 0x12be2000 / VA 0x133e2000) 都是 VA−文件 = `0x600000`（工作区 ea0 里 noptrdata 差 `0x800000`，算之前先 readelf -l）。

## 关键函数（VA）

| VA | 函数 | 作用/备注 |
|---|---|---|
| 0xb5dd680 | modelcatalog.GetModelInfoMapWithContext | map32 种子：0→0x13009f80，0x146→0x13188998（ModelInfo @0x130c1570），0x3fd→ModelInfo @0x130c1660 |
| 0xe157340 | backend.constructFromCustomModelConfig | 构造 BYOM 模型；`movl $0x146,0x8(%rax)` @0xe1576f0 |
| 0xe1588c0 | backend.buildCustomAgentModel | 同上 0x146 |
| 0xe159ac0 | (*ServerBackend).applyPlanExecuteConfig | `Planner==Executor` 比较 @0xe159b68 → 单 agent 分支 |
| 0xe159940 | (*ServerBackend).planExecuteFor | |
| 0xe159f20 | (*ServerBackend).isNonOrchestratorModel | 只认 gemini-pro-orchestrator* |
| 0xe159740 | (*ServerBackend).SetPlanExecute | |
| 0xf64dc20 | store.eligibleOrchestratorCandidate | 拒 ModelID 空 / Provider=="Custom" / 枚举 0 / 0x146 |
| 0xf64dd60 | store.newOrchestratorRole | 只认 slug 命中 `orchestrator-model-roles` |
| 0xf64ef40 | store.(*Store).Orchestrator | |
| 0xf64f7a0 | store.(*Store).PlanExecute | @0xf64f96a 要求选中模型 ModelID 是 gemini-pro-coordinator/orchestrator |
| 0xbaea740 | config.validateConfig | 调 ValidateCheckpointConfigForModelInfo @0xbaea7ce |
| 0xbae93e0 | config.clampAndValidateConfig | |
| 0xbaea140 | config.maybeResolveRequestedModel | @0xbaea1ee–0xbaea214 检查 supports_model_info_override，否则 log `Ignoring...` |
| 0xbaf3a20 | config.GetModelInfoFromPlannerConfig | 同样 0xbaf3aa0–0xbaf3ab4 检查支持位，不满足就返回基础 ModelInfo |
| 0xba57e40 | utils.ValidateCheckpointConfigForModelInfo | 读 ModelInfo+0x14(ctx)、esi=planner MaxOutputTokens、config+0xc(MaxTokenLimit) |
| 0xba57820 | utils.GetCheckpointConfigForModelInfo | → GetCheckpointConfig → ClampCheckpointConfig → Validate |
| 0xba57ce0 | utils.ClampCheckpointConfigForModelInfo | |
| 0xe8945a0 | genaisdk.(*Client).resolveModelInfoAndName | wire model name 取自 ModelInfo.ModelName |
| 0xe8944a0 | genaisdk.(*Client).resolveWireModelName | |
| 0xe155f60 | backend.ResolveModel | 遍历 resolver 列表（含 customModelsResolver） |
| 0xe16c820 | (*ServerBackend).CustomModelsEnabled | `0x2b8==0 && (name=="jetski" \|\| 0x58!=0)` |
| 0xe16c860 | (*ServerBackend).appendCustomModels | |
| 0xe16c740 | (*ServerBackend).SetCustomModels | 写 backend+0xb0 |
| 0xe16c820/0xfcc9820 | entrypoints.newServerBackendConfig | 生成 allowCustomModels 选项（config+0x15c） |
| 0xf642540 | store.(*Manager).propagateModelOverride | 调 ResolveModel / SetCustomModelInfoOverride |
| 0xf63fd80 | store.(*Manager).applyModelFlag | 调 ResolveModel（自定义模型识别） |
| 0xc13c3e0 | geminimodels.Catalog | gemini 模式 catalog；0x3fd 条目 @VA 0x130beff0（f0 步长静态表），名字串 @0x935a906 "gemini-3.1-flash-image" |
| 0xe723de0 | jebox_state_store.parseAppState | prototext.Unmarshal（state 文件） |
| 0xe725140 | jebox_state_store.New | 选 `jetski_state.pbtxt`(18) / `antigravity_state.pbtxt`(23) 文件名 |
| 0xe153760 | backend.modelConfigFromData | |
| 0xba57e40 | utils.ValidateCheckpointConfigForModelInfo | 入口 patch 备选：xor eax,eax; xor ebx,ebx; ret 直接返回 nil |

### ModelInfo 字段偏移（codeium_common_pb.ModelInfo / modelcatalog.ModelInfo，由 Get* 访问器确认）
+0x8 ModelId int32、+0x10 ModelType、+0x14 MaxTokens、+0x30 ApiProvider、+0x38 ModelName ptr、+0x40 ModelName len、+0x70 MaxOutputTokens。
ApiProvider 值：`0x1e`=API_PROVIDER_GOOGLE_EVERGREEN，`0x18`=24(原 0x3fd 的 gemini 图像模型)。

### 关键日志串（VA）
- `Custom model config override: %+v` @0x93fc04a（server.go:3020）
- `Propagating selected model override to backend: label=%q` @0x94b8610（model_config_manager.go:507）
- `Ignoring CustomModelInfoOverride for model %v, which does not support it` @0x95079d5（resolve.go:110）
- `model %s is not recognized as a known model or custom model in settings` @0x950308b
- `Failed to resolve model flag %q: %v` @0x94125d3
- `config.MaxTokenLimit (%d) cannot exceed the planner model's context window limit (%d) minus the planner model's MaxOutputTokens (%d)` @0x956230e
- `unknown setting %q` @0x9303e4e、`invalid value for setting %q: %s` @0x93ef97f

## 最终 patch 集（agy vs agy-exp 共 20 处 diff run，对应下表 19 项；#2 的字符串改动拆成 2 个 run）

文件偏移按 VA（.text）或 VA−0x600000（.data）标注。

| # | 文件偏移 | 原 → 新 | 作用 |
|---|---|---|---|
| 1 | 0x1f3d9c8 (.rela.dyn idx 1363181) | addend 0x93dc591 → 0x9f5ae19 | modelcatalog 0x3fd ModelInfo 的 ModelName 指针指向新串（默认模式路径用） |
| 2 | 0x935a906 | `"gemini-3.1-flash-image"` → `"deepseek-v4.1-flash-wb"`（22 字节同长） | geminimodels.Catalog 1021 条目的名字（gemini 模式路径用；executor 名） |
| 3 | 0x9f5ae19 | 0 填充 → `"deepseek-v4.1-flash-wb"` | 新字符串（22 字节） |
| 4 | 0xbaea1fc | `488b5028` → `eb189090` | maybeResolveRequestedModel：直接跳 0xbaea216，跳过 supports_model_info_override 检查 |
| 5 | 0xbaf3a90 | `4885c07406` → `e921000000` | GetModelInfoFromPlannerConfig：跳 0xbaf3ab6，同上 |
| 6 | 0xe159b68 | `39d975084885c0e9e0000000` → `b9fd030000eb059090909090` | `mov ecx,0x3fd` 强制 Executor=0x3fd，跳过 Planner==Executor 单 agent 分支 |
| 7 | 0xf64dc38 | `0f84c6000000` → 6×90 | eligibleOrchestratorCandidate 不拒空 ModelID |
| 8 | 0xf64dc60 | `0f849e000000` → 6×90 | 不拒 Provider=="Custom" |
| 9 | 0xf64dd3b | `740b` → `9090` | 枚举 0 不拒 |
| 10 | 0xf64dd43 | `0f95c0` → `b00190` | 枚举!=0x146 恒真 |
| 11 | 0xf64e187 | `0f8495fdffff` → 6×90 | newOrchestratorRole 不要求 slug 命中 |
| 12 | 0xf64f96a | `0f84a7000000` → 6×90 | Store.PlanExecute 不要求 ModelID 是 orchestrator |
| 13 | 0x12abf004 (VA 0x130bf004 = 0x3fd 条目+0x14) | 65536 → 1048576 | geminimodels.Catalog 1021 的 MaxTokens |
| 14 | 0x12abf020 (+0x30) | 24 → 30 | ApiProvider → GOOGLE_EVERGREEN |
| 15 | 0x12abf061 (+0x70) | 65536 → 32768 | MaxOutputTokens |
| 16 | 0x12ac1674 (VA 0x130c1674, modelcatalog 0x3fd ModelInfo +0x14) | 1000000 → 1048576 | MaxTokens |
| 17 | 0x12ac1690 (+0x30) | 24 → 30 | ApiProvider |
| 18 | 0x12ac16a0 (+0x40) | 30 → 22 | ModelName len |
| 19 | 0x12ac16d1 (+0x70) | 65536 → 32768 | MaxOutputTokens |

要点：在 gemini 模式下实际生效的是 #2/#13/#14/#15（geminimodels.Catalog）；#1/#16–#19 是默认模式用的 modelcatalog map 对象。planner 侧靠 #4/#5 让自定义模型的 override 生效。

## 试过但失败的路径（坑）

1. **planner=BYOM(0x146) + executor=内置 gemini-4-carbon**，靠 proxy 把 `gemini-4-carbon*` 改写成 `deepseek-v4.1-flash-wb` → 能跑（4 个请求），但依赖代理改写，不算真的支持第三方。
2. **planner=executor=BYOM(0x146)** → `Planner==Executor` 命中单 agent 分支，退化成普通对话（3 次请求，无 plan prompt）。
3. **planner=内置 / executor=BYOM** → `could not resolve model name for model MODEL_GOOGLE_GEMINI_INTERNAL_BYOM`（executor 路径不传 override）。
4. **executor=0x3fd 复用** → 进入 `validateConfig` 报 `config.MaxTokenLimit (25536) cannot exceed the planner model's context window limit (65536) minus the planner model's MaxOutputTokens (65536)`。
   - 先改 `0x130c1660`（modelcatalog 的 0x3fd）的 MaxTokens/MaxOutputTokens → 无效；
   - gdb 打断点 `0xba57e40` 看 rdi：`+0x8=1021`、`+0x14=65536`、`+0x30=24`、名字指针 = base+0x935a906（`"gemini-3.1-flash-image"`）→ 才知走的是 `geminimodels.Catalog` 的 1021 条目，不是 modelcatalog 那份。
5. **customModelsConfig JSON 形状**：
   - `{"customModelsConfig":{"DeepSeek":{...}}}` → 解析通过但不识别（CLI 报 `model ... is not recognized`）
   - 正确形状是嵌套 `{"customModelsConfig":{"customModels":{"DeepSeek":{...}}}}`
   - `"thinkingLevel": 6`（数字）→ `invalid value for setting "customModelsConfig"`（结构里是 string）
   - `--settings '{"customModels": ...}'` → `unknown setting "customModels"`（键必须是 customModelsConfig）
   - 不设 `modelProvider:"gemini"` → customModelsConfig 不被识别（本轮未解）
6. **gemini-api:// URL 形态**（`--model gemini-api://http://127.0.0.1:29110/models/deepseek-v4.1-flash`）：`modelProvider:"gemini"` 下能被识别并生成 override，但 `http://` 的 `//` 被 URL 解析折叠，wire model 变成 `http:/127.0.0.1:29110/models/deepseek-v4.1-flash` 整串 → 放弃。
7. **`--model DeepSeek`（map key）vs `--model deepseek-v4.1-flash`（modelName）**：gemini 模式下按 modelName 匹配成功；非 gemini 模式两者都不识别。
8. patch `maybeResolveRequestedModel` 后仍报错 → 因为 `GetModelInfoFromPlannerConfig` 有同样的支持位检查，需要一起 patch（#5）。
9. 想直接 patch `ValidateCheckpointConfigForModelInfo` 入口返回 nil 也可（`0xba57e40` 写 `31 c0 31 db c3`），但改 catalog 数值后就不需要了。
10. `pkill -f agy_proxy_raw` 会把执行它的 bash 自己也杀掉（cmdline 含该串），返回 143；改用 `pgrep -af agy_proxy` 确认。
11. `/tmp/dis.py` 遮蔽 stdlib `dis` → `import numpy` 抛 `dis has no attribute COMPILER_FLAG_NAMES`；用 `python3 -P` 运行。
12. 全量 `np.int64` 数组（377MB 文件）被 OOM kill；改分块 uint32 或 bytes.find。

## 验证证据（agy-exp）

命令：
```
GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:29110 GEMINI_API_KEY=dummy ./agy-exp \
  --app_data_dir=exp_dir --settings agy_exp_settings.json \
  --model deepseek-v4.1-flash --dangerously-skip-permissions \
  -p 'create file /tmp/agy_hedge/pe1.txt with content hello'
```
`agy_exp_settings.json`：
```json
{"modelProvider":"gemini","customModelsConfig":{"customModels":{"DeepSeek":{"modelName":"deepseek-v4.1-flash","maxTokens":1048576,"maxOutputTokens":65536,"thinkingLevel":"high"}}}}
```
state 追加：`orchestrator_model: MODEL_PLACEHOLDER_M467`（planner；executor 被 patch #6 强制成 0x3fd）。

proxy 日志（raw 转发，不改名）：
- n=11 `/v1beta/models/deepseek-v4.1-flash`（systemInstruction 含 "A planner review turn is a planning turn…"）
- n=12..14 `/v1beta/models/deepseek-v4.1-flash-wb`（"This turn is an execution turn: you are the execution model…"）
- 结果：创建并校验 `/tmp/agy_hedge/pe1.txt`（内容 hello）。

## gdb 常用片段

```gdb
starti
info proc mappings   # 取 agy-exp 的 load base（本机 0x555555400000）
break *<base+0xba57e40>
continue
# 打印 rdi 指向的 ModelInfo 字段（配合 python 读内存）
```
（示例脚本见 `scripts/gdb_val2.py`、`scripts/gdb_bp2.py`，`--args ./agy-exp ...` 传参。）

## 未完成/限制

- 第二个模型名写死在二进制（#2、#3、#1）；换模型要重打字符串 + 对应 len。
- 未在默认（非 gemini）模式下跑通 customModelsConfig 识别。
- 需要占用一个空闲 `Model` 枚举（当前 0x3fd）。
- 上游只有 deepseek-v4.1-flash / -wb / -official，无 gpt-6.2-sol；换 gpt-6.2-sol 只需改字符串。
