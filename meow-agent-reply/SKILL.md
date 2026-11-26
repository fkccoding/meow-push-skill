---
name: meow-agent-reply
description: 通过 MeoW 发送用户明确要求的可回复通知，在原会话接收回复。收到回复或完成任务时暂停定时拉取，适用于用户要求通过 MeoW 收发任务通知或续办时。
---

# MeoW Agent 回复

让用户在 MeoW 点开任务通知后，直接把后续要求送到原 Agent 会话。

## 安装和配置

将整个 `meow-agent-reply` 目录复制到 Agent 的 Skills 目录，保留 `scripts/`。Codex 可以放在 `~/.agents/skills/`，Claude Code 可以放在 `~/.claude/skills/`。脚本需要 Python 3，只用标准库。参考 [Codex Skills](https://learn.chatgpt.com/docs/build-skills) 和 [Claude Code Skills](https://code.claude.com/docs/en/skills)。

在支持 Agent 回复的 MeoW App 中打开「我的 → API Key」，生成以 `mw_` 开头的 API Key。向 **执行脚本和定时任务的环境**提供 `MEOW_AGENT_API_KEY` 和 `MEOW_AGENT_NICKNAME`。昵称大小写以 App 中显示的为准。使用 Agent 的密钥配置或安全的本地环境注入；密钥留在环境中，聊天、日志、脚本命令和仓库文件里只引用变量名。

在 macOS 上，若变量从 `~/.zshrc` 导出，用 `/bin/zsh -lic` 启动脚本和定时拉取。如果 Python 缺少默认 CA 证书库，可以给这一条命令指定 macOS 自带的证书库。以下是 Codex 用户级安装的拉取示例，同样可以把 `pull` 和参数替换为其他子命令。

```bash
/bin/zsh -lic 'exec env SSL_CERT_FILE=/etc/ssl/cert.pem python3 "$@"' meow-skill \
  "$HOME/.agents/skills/meow-agent-reply/scripts/meow_agent.py" pull --task-id "$TASK_ID"
```

## 通知和续办

### 任务完成时

- 每项任务完成后，默认暂停该任务的定时拉取。若定时任务已暂停，就保持暂停。普通完成通知发出后也保持暂停。
- 只有用户明确要求**本次任务完成后发送可回复的 MeoW 通知**时，才发送这种完成通知。先暂停拉取，再发送通知，确认返回 `reply_enabled` 后才重新启用拉取。
- 每项任务单独判断完成通知的授权，范围以用户对本次任务的明确指示为准。继续等待回复时，复用原定时任务 ID。

### 发送和拉取

以下命令从 Skill 目录运行。定时任务从别的目录运行时，使用脚本绝对路径。

1. 用户要求开启 MeoW 回复时，运行 `TASK_ID=$(python3 scripts/meow_agent.py new-task)` 生成一个 `taskId`。在原会话保存当前会话 ID、工作目录、准确的昵称和 `taskId`。同一任务的后续通知复用该 ID，新任务生成新 ID。创建定时任务后，把它的 ID 与这组信息关联起来。
2. 在约定的节点发通知。标题和摘要只包含用户准备通过 MeoW 接收的内容。

   ```bash
   python3 scripts/meow_agent.py notify --task-id "$TASK_ID" --title '测试完成' --message '12 项测试通过，可以在 MeoW 回复。'
   ```

   通知默认归入「Agent通知」，可用 `--category` 指定其他分类。

3. `notify` 返回 `reply_enabled` 后，在**原会话**启动每分钟一次的定时拉取，并告知用户可点击「回复 Agent」。首次发送时创建定时任务。同一昵称和 `taskId` 已有关联的定时任务时，用原定时任务 ID 恢复暂停的任务，已启用的直接复用。`ordinary` 或发送失败时保持定时任务当前状态，并报告通知的结果。

   定时提示写明固定的昵称、`taskId`、下面的命令和「收到 `message` 就先暂停定时任务」的规则。每次触发只执行一次拉取。

   ```bash
   python3 scripts/meow_agent.py pull --task-id "$TASK_ID"
   ```

4. 收到 `message` 后，先暂停这条定时任务，再把 `text` 交给原会话，沿用原会话的工作目录和权限设置处理，并在原会话给出结果。任务结束时按「任务完成时」处理。发送本任务获授权的可回复完成通知时，复用原 `taskId`。

## 定时任务操作

- Codex 桌面端使用绑定到原聊天的 `heartbeat`。通过 `automation_update` 创建或更新。收到回复或完成任务时，用同一个定时任务 ID 更新为 `PAUSED`。用户当次授权的可回复通知发送成功后更新为 `ACTIVE`。更新时保留原会话、定时频率和轮询命令。
- Claude Code 可在原会话用 `/loop 1m` 执行检查，会话需要保持打开。调度器只支持取消时，收到回复或完成任务后取消轮询，用户当次授权的可回复通知发送成功后再创建。
- 其他环境先确认调度器能把结果送进指定的原会话。无法保持会话关联时，在原会话按用户要求手动拉取。参考 [Codex 定时任务](https://learn.chatgpt.com/docs/automations) 和 [Claude Code 定时任务](https://code.claude.com/docs/en/scheduled-tasks)。

## 处理拉取结果

| 结果 | 行为 |
| --- | --- |
| `message` | 按第 4 步处理。 |
| `empty` | 队列为空，静默等待下一轮。 |
| `rate_limited` | 根据 `retryAfter` 记录下次可拉取时间，跳过这之前的定时触发。 |
| `closed` | 任务关闭或过期，停止它的定时任务。 |
| `unauthorized` / `forbidden` | 暂停轮询，提示用户核对 Key、昵称或任务归属。 |
| `unconfirmed` / `error` | 等下一轮或交由用户检查。拉取超时可能已经出队，立即重试取到的可能是下一条。 |

每条回复独立保留一小时，拉取成功即出队。任务自最近一次登记起有效七天，发送后续通知会续期。用户要求停止等待时，取消对应定时任务。用户明确要求结束任务并清理积压回复时，运行 `python3 scripts/meow_agent.py close --task-id "$TASK_ID"`。
