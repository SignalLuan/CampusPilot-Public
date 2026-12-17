**简体中文** · [English](API_PREVIEW_CONTRACT.en.md)

# 本地只读机会预览接口

保留原标题、报名截止与活动时间的用途和精度，未知值不补造。列表和详情 item 增加 `deadline_conflict: boolean`（默认 false）；已登记参考标注明确提示多个申请日期不一致时，摘要的 `application_deadline` 返回 null、时效为 unknown，页面显示“日期存在冲突，请核对原文”，详情保留各日期。该标记基于现有参考备注的保守识别，不代表通用冲突检测或事实审核已完成。不同岗位或阶段具有多个日期，本身不构成冲突。

用户可以从卡片和详情顶部直接打开原文。材料和完整规则属于已整理的辅助内容，不宣称已完整覆盖；没有读完全部细则不等于所有主字段都错误。默认端口仍为前端3000/API8000，均仅监听本机并由前端服务端读取API，不扩大CORS白名单。

本页的固定样本查询是Next.js与FastAPI的只读联调，不接入私人资料或触发模型。应用另外提供本机报告导入和API后台队列，不能把整个应用称为无数据库写入或无模型调用。数据为已审阅公开正文及AI辅助参考标注，真实模型响应仍保存在忽略目录。既有抽取 Schema 不改变。

## 路由

2026-11-26新增自动采集记录的两个只读接口：`GET /api/v1/updates`、`GET /api/v1/updates/{id}`，独立返回 `mode:automatically_collected`，保持待核验状态；其运行时数据库、字段投影和限制见[自动采集说明](AUTOMATIC_COLLECTION.md)。下文的固定参考样本契约仍只适用于 `/opportunities` 接口。

- `GET /api/v1/health`：返回 `{status:"ok", service:"CampusPilot", mode:"public_sample_preview"}`。
- `GET /api/v1/opportunities`：返回 `items`、`total`、`as_of`、`data_mode`。
- `GET /api/v1/opportunities/{id}`：返回 `item`、`extraction`、`source`、`notice_details`、`as_of`、`data_mode`。

`data_mode` 固定为 `reviewed_public_samples`。`as_of` 为北京时间的当前日期 `YYYY-MM-DD`，用于解释时效判断。列表仅支持可选的 `q`、`category`；旧链接的 `temporal_status` 查询参数忽略，不参与过滤。q 最多100字符，类别沿用抽取枚举。返回数据仍保留时效状态 `expired`、`open`、`unknown`。open只表示已知截止未到，前端显示“截止未到”，不据此声称已开放报名。缺少可靠截止日时为 unknown，不能仅靠活动日期推断报名开放。

## 列表项目

每个 item 固定包含：

```json
{
  "id": "001_SYSU_1697",
  "title": "公开通知标题",
  "category": "学术夏令营",
  "publisher": "公开发布单位",
  "location": "公开地点或null",
  "published_date": "2026-06-17",
  "application_deadline": "2026-06-29T12:00:00+08:00",
  "event_start_date": "2026-07-11",
  "event_end_date": "2026-07-13",
  "temporal_status": "expired",
  "source_url": "https://sges.sysu.edu.cn/article/1697",
  "annotation_status": "reference_reviewed",
  "model_tested": true,
  "manual_review_required": true,
  "content_summary": null
}
```

`title`、`category` 和 `id` 为字符串；publisher、location、published_date、application_deadline、event_start_date、event_end_date 可为 null。application_deadline 可以是YYYY-MM-DD或带时区的ISO时间戳；只有年月日而无时分时保留日期，不补时间戳。只从申请材料或报名登记截止提取该值，不能使用录取后确认时间。多个适用申请截止日采用最早可靠值，并在详情保留全部用途；不能据此隐藏冲突。只有日期且正好是当天时，截止时刻未知，时效状态为unknown。

## 详情

`item` 与列表中的项目一致。`extraction` 为18字段抽取契约的AI辅助参考数据。`source` 包含 `url`、`published_date`、`text`，text 仅来自已审阅的公开正文或明确说明裁剪范围的安全证据文本。固定样本正文只读取登记文件，不读取.env、凭据、任意客户端指定文件或实际用户资料；可空source.inspection另回读runtime_data/imports中的已有导入报告。

多岗位、竞赛分组、阶段、提交入口和来源覆盖通过增量的 `notice_details` 展示；列表/详情 item 的 `content_summary` 保存描述性的地点、安排和人数说明。没有补充文件时两者为 null，不从多岗位拼造统一时间、地点或总人数。结构与检查规则见[公开公告详情补充契约](NOTICE_DETAILS_CONTRACT.md)。随附样本的联系方式已替换为占位内容，尚未读取与原文未提供须分别标注。

未知 ID 返回404，错误结构为 `{error:{code:"not_found",message:"未找到该公告"}}`。请求或服务错误不得回显密钥、服务器文件路径或堆栈。上述机会目录没有写接口。

上述机会目录仍只读。后续新增的实际导入入口单独采用 [IMPORT_COMPLETENESS_CONTRACT.md](IMPORT_COMPLETENESS_CONTRACT.md)：只在本机保存检查报告，并把已有报告以可空 `source.inspection` 关联到详情。GET详情不触发新的网络读取，旧接口无报告时保持兼容。

## 本地目录与数据登记

由主任务维护 `data/public_catalog.json`，格式为：

```json
{
  "schema_version": 1,
  "data_mode": "reviewed_public_samples",
  "samples": [
    {
      "id": "001_SYSU_1697",
      "directory": "001_SYSU_1697",
      "annotation_file": "annotation.v2.json",
      "annotation_status": "reference_reviewed",
      "model_tested": true
    }
  ]
}
```

directory 必须是 data/samples 下的直接子目录。仓库只读取登记样本，不能用请求 ID 拼接磁盘路径。所有 annotation.v2.json 先通过既有 JSON Schema；源证据和AI辅助参考标注状态须单独核对。新的AI辅助参考标注不标为已经执行模型验证。

后端默认只监听127.0.0.1:8000，CORS限本机3000端口；前端默认只监听127.0.0.1:3000，通过服务端读取本地API。前端 API 地址使用 server-only 的 CAMPUSPILOT_API_BASE_URL，不使用任何模型Key，也不加载仓库根目录.env。浏览器端只传递选定ID和过滤条件。
