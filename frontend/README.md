**简体中文** · [English](README.en.md)

# CampusPilot 前端

Next.js中文页面通过本机FastAPI读取实际数据，包含公开机会、账号、个人方向、来源订阅、独立通知助理与行动中心。当前能力与限制见[项目入口](../README.zh-CN.md)。

## 安装与运行

项目验证环境为Node.js24 / npm11，精确依赖见`package.json`和`package-lock.json`。在本目录运行：

```powershell
npm ci --cache '../.tools/npm-cache' --registry 'https://registry.npmjs.org' --no-audit --no-fund
npm run dev
```

默认网页http://127.0.0.1:3000，API默认http://127.0.0.1:8000。使用其他本机API端口时，在启动进程前设置：

```powershell
$env:CAMPUSPILOT_API_BASE_URL = 'http://127.0.0.1:8100'
node scripts/next.mjs start --hostname 127.0.0.1 --port 3101
```

`start`需要先`npm run build`；也可用相同参数运行`dev`。

## 页面与数据流

| 路径 | 用途 |
| --- | --- |
| `/`、`/profile` | 我的方向与资料编辑 |
| `/discover`、`/opportunities/{id}` | 已登记参考机会、筛选、详情、原文证据 |
| `/saved` | 账号收藏 |
| `/updates`、`/updates/{id}` | 每小时公开发现、实际队列状态、自动文章报告 |
| `/import`、`/import?id={report_id}` | 网址导入与保存报告回读 |
| `/api/imports`、`/api/imports/{id}` | Next服务端代理，转发到本机FastAPI |
| `/assistant` | 独立聊天、选通知、流式回复与聊天历史 |
| `/actions` | 待确认计划、本人项目及任务进度 |

自动与手动报告共用ActivityReport：概况一句话，单场时间地点两行，其他栏目保留重点；完整依据按节折叠。多场活动保留时间地点对应，报名截止放报名流程；开放资讯用开放/预约标签。读取缺口与日期冲突仍可展开，未知不改成来源未提供。

## 边界

- `CAMPUSPILOT_API_BASE_URL`仅在服务端读取，只接受无凭据的HTTP回环origin。前端不读取根目录`.env`，不需要模型Key，不自行请求模型。
- 浏览器导入需同源Host/Origin和JSON。Next代理仅向本机API转发核验后的Origin和单个会话Cookie，不转发Authorization或其他Cookie；公开网站读取器不接收这些身份信息。所有登录成员可手动导入，新报告仅本人可读。详情GET和刷新只回读，不启动新模型调用。
- 报告轮询最多240次或360秒，到限保留快照和手动回读入口，不把停止轮询等同任务完成。
- 文本通过React节点显示，来源HTML不执行。外部链接经过格式校验并使用`noopener noreferrer`；链接检查不是网站可用性或语义核验。
- `open`显示“截止未到”，不代表报名已经开放或当前用户满足条件。AI摘要与OCR始终待核对原文。

## 检查

```powershell
npm test
npm run typecheck
npm run build
npm run smoke:dev
npm run smoke:start
```

`smoke:dev`和`smoke:start`使用空闲端口实际检查首页、账号、方向、通知、助理与行动页面，结束后关闭测试进程。它们不连接API或模型，不能代替登录和任务流程测试。`smoke:start`需要先完成默认生产构建。

`next.config.ts`将Turbopack根目录限定在仓库根目录，以读取`contracts/direction-estimation.json`。请克隆完整仓库，不能只复制`frontend/`。默认开发与构建均使用Turbopack，不依赖本机外部配置或切换Webpack绕过问题。

接口与资源范围：[公开查询](../docs/API_PREVIEW_CONTRACT.md) · [样本详情](../docs/NOTICE_DETAILS_CONTRACT.md) · [实际导入](../docs/IMPORT_COMPLETENESS_CONTRACT.md) · [报告与OCR](../docs/AUTOMATIC_ACTIVITY_REPORT.md)。其他材料从[文档导航](../docs/README.md)查找。
