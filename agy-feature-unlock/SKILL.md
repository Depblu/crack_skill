---
name: agy-feature-unlock
description: Patch Antigravity CLI (agy) so paid-tier slash commands (/teamwork, /boost) are enabled under third-party-model auth (modelProvider gemini + GEMINI_API_KEY, LLM gateway, ADC). Use after an agy auto-update re-locks them.
---

# Agy Feature Unlock

给 `agy` 二进制打补丁，让 `/teamwork`、`/boost` 在第三方模型认证方式下可用（`modelProvider: "gemini"` + `GEMINI_API_KEY`、Enterprise LLM Gateway、ADC/PAYG）。只改功能开关，不改计费/配额。

适用时机：`agy` 自动更新后再次出现 `/teamwork`、`/boost` 消失；或用户要求“用第三方模型解锁付费指令”。

## 快速执行

1. 打补丁（会生成 `<binary>.bak`，已有备份则沿用）：
   ```bash
   python3 <skill>/scripts/patch_agy.py /path/to/agy
   ```
2. 端到端验证（临时把 `~/.gemini/antigravity-cli/settings.json` 改成 `modelProvider: "gemini"` 跑一次 `agy acp`，结束自动恢复）：
   ```bash
   python3 <skill>/scripts/verify_agy.py /path/to/agy
   ```
   通过标准：输出 `api-key mode: 27 slash commands advertised`，`/teamwork: present`、`/boost: present`。未打补丁时是 25 条，缺这 2 条。
3. 其他命令：`--check` 只检查状态；`--restore` 用 `.bak` 回滚。

## 原理（改了什么）

认证为 `gemini_api_key` / `gateway` / `adc` 时，`codeassistclient.(*CodeAssistClient).ShouldUseExperimentSnapshot` 返回 true，`agy` 改用内嵌 Mendel 快照（`snapshotmendelfp`）取实验开关。快照的 `base` cohort 没写 `enable-teamwork-subagent` 和 `enable-owl-slash-command`（只有 `enterprise` cohort 有），所以 `/teamwork`、`/boost` 的可见性判定（`hasBuiltinAgents("teamwork")` / `hasBuiltinAgents("DeepCoder","DeepInvestigator")`）为 false。

`patch_agy.py` 在二进制里找到内嵌快照 JSON（含 `base`/`subclients`/`models`/`enterprise` 的 JSON），向 `base` 写入：
- `enable-teamwork-subagent: true`
- `enable-owl-slash-command: true`
- `disable-teamwork-forced-flash-model: true`（`teamwork` 子代理用当前模型，不强制 Gemini Flash tier）

然后紧凑重序列化并尾部补空格到原快照 span 长度，文件大小与内嵌 TOC 不变；原文件备份到 `<binary>.bak`。

## 约束

- 只改 feature flags；不做 tier/配额伪造。
- `verify_agy.py` 会临时改用户 `settings.json`，必须在 `finally` 中恢复；不要手工留下 `modelProvider`。
- `agy` 自动更新会覆盖补丁，更新后重跑 `patch_agy.py`。
- 若脚本找不到快照或 `--check` 报 MISSING 但 flags 确实存在，读 `references/reverse-engineering.md` 重新定位（版本升级可能改结构）。
