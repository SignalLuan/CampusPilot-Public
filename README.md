# CampusPilot · 校园机会助手

在一篇很长的通知里，学生通常先找三个答案。**我能参加吗？什么时候截止？现在要准备什么？** CampusPilot 把这些信息和原文放在一起，再根据个人目标推荐机会，把选中的通知整理成可确认的任务清单。

[功能演示](#功能演示) · [本机运行](#本机运行) · [技术文档](docs/README.md) · [反馈问题](CONTRIBUTING.md)

欢迎开发者在 [Issues](https://github.com/SignalLuan/CampusPilot-Public/issues) 中分享想法，提出改进建议！

Have an idea for improving CampusPilot? We’d love to hear from you in [Issues](https://github.com/SignalLuan/CampusPilot-Public/issues)!

## 功能演示

下图是应用内的功能引导，使用示例数据。点击图片打开对应的 12 秒视频。

<table>
<tr><th>发现机会</th><th>我的方向</th><th>智能助理</th><th>行动中心</th></tr>
<tr>
<td><a href="frontend/public/guide-videos/discover.mp4"><img src="frontend/public/guide-videos/discover.webp" width="200" alt="筛选校园公告"></a></td>
<td><a href="frontend/public/guide-videos/direction.mp4"><img src="frontend/public/guide-videos/direction.webp" width="200" alt="查看推荐理由"></a></td>
<td><a href="frontend/public/guide-videos/assistant.mp4"><img src="frontend/public/guide-videos/assistant.webp" width="200" alt="基于通知提问"></a></td>
<td><a href="frontend/public/guide-videos/actions.mp4"><img src="frontend/public/guide-videos/actions.webp" width="200" alt="确认准备计划"></a></td>
</tr>
</table>

例如，准备参加一场竞赛时，你可以按下面的顺序使用它。

1. 在「发现机会」搜索竞赛，打开详情，分别核对报名截止时间和比赛日期。信息冲突时可以展开原文依据。
2. 在「我的方向」填写目标、兴趣和特长，查看推荐分及匹配理由。资料不足时分数会标为预估。
3. 选择 1 至 5 篇通知交给助理，询问资格条件或材料清单。使用模型需要额外配置。
4. 编辑计划草稿，确认后再创建项目和任务。系统不会替你报名或提交材料。

## 本机运行

这是可自行运行的多用户原型。仓库提供源码和演示数据，不提供托管账号。以下步骤适用于 Windows PowerShell，使用 Python 3.13、uv、Node.js 24.20+ 和 npm 11.19+。

```powershell
git clone https://github.com/SignalLuan/CampusPilot-Public.git
cd CampusPilot-Public
uv sync --project backend --frozen --group dev --python 3.13
$root = (Get-Location).Path
New-Item -ItemType Directory -Force runtime_data | Out-Null
$env:CAMPUSPILOT_ACCOUNTS_DB = Join-Path $root 'runtime_data/accounts.sqlite3'
$env:CAMPUSPILOT_MODEL_BUDGET_DB = Join-Path $root 'runtime_data/model-budget.sqlite3'
$env:CAMPUSPILOT_SITE_ORIGIN = 'http://127.0.0.1:3000'
$env:CAMPUSPILOT_MODEL_DAILY_LIMIT = '0'
cd backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

保留第一个终端，在仓库根目录打开第二个终端。

```powershell
cd frontend
npm ci
npm run dev
```

打开 [注册页](http://127.0.0.1:3000/account)，无需邀请码。进入 [发现机会](http://127.0.0.1:3000/discover) 浏览三份[脱敏样本](data/README.md)，尝试收藏和查看依据。示例将新账本的模型日限额设为 0，浏览无需密钥。若要启用模型，请先阅读[后端配置](backend/README.md)，调用可能产生费用。

## 技术结构

| 模块 | 主要职责 |
| --- | --- |
| [Next.js 前端](frontend/README.md) | 页面交互、同源代理、报告与原文对照 |
| [FastAPI 后端](backend/README.md) | 账号与权限、文章读取、规则匹配、模型调用和任务确认 |
| [数据契约](contracts/) 与 [测试样本](data/) | 统一字段、校验来源、离线回归 |
| [脚本](scripts/) | 采集任务、数据检查与评测 |

后台采集需单独启用。来源可能漏读，OCR 和模型也可能误判。资格、日期及报名方式请以发布单位最新通知为准。

本项目由 CampusPilot 团队共同完成。此仓库展示赛后整理的源码，未附加开源许可证。第三方公告及依赖的权利归各自权利人所有。
