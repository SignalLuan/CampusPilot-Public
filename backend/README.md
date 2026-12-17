**简体中文** · [English](README.en.md)

# CampusPilot 后端

FastAPI提供公开查询、受限导入、自动更新、账号隔离、个人方向、独立助理与确认后的项目任务。运行库使用SQLite；当前仍为本机原型，公网部署需要单独验收。

[环境变量与配置示例](../docs/CONFIGURATION.md)

## 新克隆启用账号模式

在仓库根目录安装依赖并设置环境（不要对已有真实运行库重复初始化）：

```powershell
uv sync --project backend --frozen --group dev
$repoRoot = (Get-Location).Path
$env:CAMPUSPILOT_ACCOUNTS_DB = Join-Path $repoRoot 'runtime_data/accounts.sqlite3'
$env:CAMPUSPILOT_MODEL_BUDGET_DB = Join-Path $repoRoot 'runtime_data/model-budget.sqlite3'
$env:CAMPUSPILOT_SITE_ORIGIN = 'http://127.0.0.1:3000'
$env:CAMPUSPILOT_MODEL_DAILY_LIMIT = '0' # 新建账本；已有账本须沿用其保存策略
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在网页 `/account` 使用用户名和密码注册，无需生成或输入邀请码。新库不包含原有账号、画像、对话或采集记录。未配置模型时仍可验证注册、登录和公开样本；聊天不生成真实模型答案。

### 成员导入与运维管理员

注册默认都是普通成员，登录后即可手动导入及重新生成自己的报告，无需管理员。新手动报告仅创建者可读，管理员也不能读取别人的私人报告。后台共享采集的失败重试和来源审批等运维操作仍需管理员。仅需运维权限时，拥有该实例数据库的开发者可在`backend`目录另开终端，显式设置已注册账号：

```powershell
# 默认新克隆开发库。若实例使用别的路径，改为该实例实际账号库的绝对路径。
$dbPath = Join-Path (Split-Path (Get-Location).Path -Parent) 'runtime_data/accounts.sqlite3'
./.venv/Scripts/python.exe -m app.accounts.roles --database $dbPath --username '替换为本人已注册用户名' --role admin
```

随后刷新网页。命令只更新指定的已有账号，不创建新库、不改变其他人的角色；降级使用`--role member`。这只适用于自己管理的本机/服务器实例，普通用户应联系部署管理员。没有网页提权接口，也不需要共享或上传账号库。模型Key仍只配置在API服务进程；管理员权限不会自动提供模型Key或增加额度。

完整回归：在`backend`执行`./.venv/Scripts/python.exe -m pytest -q -ra`，核对skip原因。

代码未设置限额时默认为`unlimited`，取消本地日次数上限，服务商仍照常计费/限流；也可设0—1000。已有账本不会被自动改写。升级时报`model_budget_policy_mismatch`时先沿用旧数值，不要清空数据库。迁移前停止同实例全部写入者并备份。

## 可选的公开样本模式与模型配置

要求原生Python3.13。使用`backend/uv.lock`锁定依赖；推荐在仓库根目录执行：

```powershell
uv sync --project backend --frozen --group dev --python 3.13
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

本机已有的uv可用`./.tools/uv/uv.exe`替代`uv`；`.tools`和`.venv`不随克隆分发。API只监听回环地址。正在运行同一报告目录的API时，不再启动第二个实例。

浏览和读取检查不需要模型Key。生成AI重点需在启动API前配置服务环境。代码不自动加载根目录`.env`；推荐用项目启动脚本读取并只注入API子进程（Windows PowerShell 5.1 与 PowerShell 7 均可）：

```powershell
./scripts/Start-CampusPilotApi.ps1 -Port 8000
```

脚本先确认端口归属，已有健康实例时只报告状态、不启动第二个报告写入者；缺少或非法凭据在启动队列前失败，Key不进入命令行、输出或文件。手工启动时改用同一个校验读取器（不要复制解析逻辑）：

```powershell
. ./scripts/CampusPilotCredentials.ps1
$env:DEEPSEEK_API_KEY = Get-CampusPilotLocalApiKey -ProjectRoot (Get-Location).Path
$model = Get-CampusPilotLocalModel -ProjectRoot (Get-Location).Path
if ($model) { $env:DEEPSEEK_MODEL = $model }
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

不要输出Key或把Key放入前端环境、Git及报告。

## 接口与职责

| 接口 | 行为 |
| --- | --- |
| `GET /api/v1/health` | 存活检查，不证明来源数据可用 |
| `GET /api/v1/opportunities`、`/{id}` | 查询已登记参考样本；关键词/类别筛选；旧截止状态参数不再生效 |
| `POST /api/v1/imports` | 受限JSON网址导入；账号模式所有登录成员可用，新报告记录本人归属并入统一队列 |
| `GET /api/v1/imports/{id}` | 回读保存报告，不触发模型；私人报告仅本人可读，自动采集报告公开 |
| `GET /api/v1/updates`、`/{id}` | 查询已启用来源的自动记录、队列状态及完整报告 |
| `GET /api/v1/personal` | 读取当前账号的画像与匹配结果，仅本机上下文，`no-store` |
| `PUT /api/v1/personal` | 保存目标/想法/特长/关注点/兴趣/需求/排除项，立即重算已有文章；不调用模型 |
| `DELETE /api/v1/personal` | 删除画像和结果，停止个人匹配，公开采集继续 |
| `POST /api/v1/updates/{item_id}/retry` | 本机显式重试一条失败/中断的自动记录；只接受`expected_report_id`与`expected_fingerprint`，仅本机Host/Origin，重复提交或版本变化返回409，缺少生成配置返回503且不建任务 |

原机会目录GET保持只读；导入和API后台队列会写本机运行数据，不能把整个后端描述成纯只读。浏览器写入通过Next同源代理；CORS只允许既定回环3000端口的GET，不能替代POST的Host/Origin校验。

个人方向页面 `/profile` 通过Next同源 `/api/personal` 代理访问。默认私有库在采集索引同目录的 `personal.sqlite3`，与公开索引分开；缺省GET不会创建私有库。API生命周期内的独立线程每5秒检查已保存文章，关网页后仍执行，后端停止时不执行。画像不传给报告模型，具体规则边界见[个人方向说明](../docs/PERSONAL_PROFILE.md)。

## 数据与执行边界

- `data/public_catalog.json`只登记3条参考样本；未登记目录不会自动发布。`annotation_status=reference_reviewed`不代表真人团队复核已完成。
- `runtime_data/imports/`保存报告，`runtime_data/collector/collection.sqlite3`保存发现及版本索引，`data/samples/AUTO_*/`保存自动快照，均Git忽略。`data/import_reviews.json`是与内容哈希绑定的限定核读记录。
- 当前应用入口按创建顺序逐篇处理，两个输入共用队列。已排队且未开始的任务可恢复；进行中但结果不确定的任务标为中断，不自动重复付费。独立ImportService旧兼容入口的两任务限制不代表当前队列上限。
- 每小时只约束发现，不再用旧2篇/小时、6次/日模型门限。服务限流、认证、余额或不确定网络失败会暂停后续队列，并显示原因；恢复时间未知就保持未知。
- 请求及资源限额、允许域名、DNS/归档边界详见[导入契约](../docs/IMPORT_COMPLETENESS_CONTRACT.md)。当前支持有界PDF文本、ZIP/RAR成员及Windows OCR；旧Office文件等仍有明确不支持/未核读项，视频只提供原文入口。
- 证据层保留可定位的原文；重点层允许合并转述并校验引用、数字及部分必要条件。结构通过不等于语义正确、全部阅读或当前仍可报名，`full_read_verified`恒为false。
- 报告最多200份、单份2MiB、合计64MiB；用尽返回明确错误，不自动删旧报告。公众号使用独立项目Chrome，无用户登录或Cookie，验证码/客户端要求不绕过。

## 检查

在`backend/`运行，短临时路径避免Windows沙盒路径过长：

```powershell
./.venv/Scripts/python.exe -m pytest -q --basetemp ../runtime_data/pytest-local-check
```

HTTP测试需允许本机回环/socketpair，不需要外部网站或真实模型Key。符号链接权限不足会显式跳过对应项。

进一步阅读：[架构](../docs/ARCHITECTURE.md) · [公开查询契约](../docs/API_PREVIEW_CONTRACT.md) · [固定样本详情](../docs/NOTICE_DETAILS_CONTRACT.md) · [公众号读取](../docs/WECHAT_AUTOMATIC_READING.md) · [自动更新](../docs/AUTOMATIC_COLLECTION.md) · [报告与OCR](../docs/AUTOMATIC_ACTIVITY_REPORT.md)。
