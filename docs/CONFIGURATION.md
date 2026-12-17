**简体中文** · [English](CONFIGURATION.en.md)

# 环境配置

[配置示例](../.env.example) 列出了以下设置。应用不会自动加载根目录的 `.env`。按[本机运行](../README.zh-CN.md#本机运行)在启动前设置环境变量。

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_MODEL=deepseek-flash
CAMPUSPILOT_API_BASE_URL=http://127.0.0.1:8000
CAMPUSPILOT_ACCOUNTS_DB=
CAMPUSPILOT_MODEL_BUDGET_DB=
CAMPUSPILOT_SITE_ORIGIN=http://127.0.0.1:3000
CAMPUSPILOT_MODEL_DAILY_LIMIT=0
```

| 进程 | 设置 |
| --- | --- |
| 前端服务 | `CAMPUSPILOT_API_BASE_URL` 指向本机 API。不要把模型密钥放在前端或带 `NEXT_PUBLIC_` 前缀的变量中。 |
| 后端服务 | 账号模式需要为账号库和模型账本设置独立的绝对路径。两项留空时沿用公开样本模式。网站来源 `CAMPUSPILOT_SITE_ORIGIN` 要与浏览器访问地址一致。 |
| 模型调用 | 只在后端设置 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_MODEL`。示例日限额为 0。已有账本请沿用原策略。 |

不要提交真实密钥或数据库。详见[后端配置](../backend/README.md)。
