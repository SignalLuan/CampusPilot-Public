**简体中文** · [English](IMPORT_COMPLETENESS_CONTRACT.en.md)

# 实际导入与完整性检查契约

每次导入检查正文、图片、附件和链接，展示可读范围、缺口与日期冲突。模型配置见[自动活动报告](AUTOMATIC_ACTIVITY_REPORT.md)。

导入记录保存在运行目录，手动导入报告只对创建者可见。

## 实际入口

- `POST /api/v1/imports`，JSON `{ "url": "https://..." }`，202 返回 ImportReport；后台继续同一条受限读取流水线。
- `GET /api/v1/imports/{id}` 返回最新 ImportReport。ID 为32位小写十六进制，不用于任意文件路径。
- 新建 `/import` 页面输入公开网址、启动导入并轮询状态；可直接 `/import?id=...` 回读已保存结果。首页提供入口。
- 既有机会详情 `source` 增加可空 `inspection`；GET详情只关联该来源已有的最近一次报告，不触发网络。页面直接显示该报告。
- 所有真实网络读取都经过同一导入服务：请求正文后立即建立清单，再逐项处理图片、附件、归档成员、视频/字幕与正文链接，最后汇总缺口与日期。离线脚本也复用同一清单解析逻辑，不保留第二套漂移的HTML解析器。

## ImportReport（前后端精确共享）

```typescript
type DateClaim = {
  kind: string; label: string; raw_text: string; date: string | null;
  source_url: string; resource_id: string | null; source_location: string;
};
type ImportResource = {
  id: string; url: string; kind: string;
  scope: "body" | "attachment" | "page";
  parent_id: string | null; archive_member: string | null;
  read_state: "discovered" | "fetched" | "text_extracted" | "reviewed" | "decorative" | "not_relevant" | "failed" | "blocked" | "unsupported";
  sha256: string | null; text_excerpt: string | null;
  read_scope: string; gap: string | null;
  review_method: string | null;
  pages_total: number | null; pages_read: number | null;
  ocr_text: string | null;
  content_role: "text" | "decoration" | "unknown";
};
type ImportReport = {
  schema_version: 1; id: string;
  status: "queued" | "running" | "finished" | "failed" | "interrupted";
  source_url: string; created_at: string; updated_at: string;
  origin: "manual" | "automatic"; // 旧报告读取时默认为manual
  classification: "opportunity_notice" | "historical_report" | "opening_information" | "information_notice" | "unknown";
  body: {status: "unread" | "read" | "failed" | "blocked"; text: string; sha256: string | null; selector: string | null; reason: string | null; acquisition_method: "bounded_http" | "automated_public_browser" | null; title: string | null; author: string | null; published_at: string | null};
  resources: ImportResource[];
  gaps: Array<{resource_id: string | null; code: string; description: string}>;
  date_claims: DateClaim[];
  date_conflicts: Array<{kind: string; label: string; claims: DateClaim[]; explanation: string}>;
  coverage_status: "body_unavailable" | "needs_review" | "reviewed_scope";
  full_read_verified: false;
  notes: string[];
  activity: ActivityReport | null;
};
type ActivityReport = {
  status: "ready" | "pending" | "failed" | "unavailable";
  title: string | null; summary: string | null;
  sections: Array<{
    id: "overview" | "schedule" | "eligibility" | "materials" | "application" | "costs" | "contact" | "rules";
    title: string; availability: "provided" | "not_stated" | "needs_review";
    items: Array<{text: string; evidence: Array<{source_id: string; excerpt: string}>}>;
    key_points: Array<{text: string; evidence: Array<{source_id: string; excerpt: string}>}> | null; // 旧报告可缺失
  }>;
  warnings: string[]; method: "deepseek" | null;
};
```

不得把下载成功当作图片已核读、把PDF文本提取当作全部图示已看完、把视频缩略图当作已观看视频。解析正文可以标read；媒体默认fetched或text_extracted，仍带缺口。reviewed/decorative/not_relevant必须有匹配当前内容哈希的核读记录。所有API文本只按普通文字渲染，资源链接采用既有安全格式规则，不执行源HTML。

相同来源与资源去重，正文区域外附件保留；页脚/导航资源标记范围，避免把整站导航当报名材料。正文缺失、验证码、登录页或抓取失败不能标为完整。API在取得独占锁后恢复日志：queued未开始任务保留，running且结果不确定的任务标为interrupted；已完成报告与SQLite重新对账，不自动再次付费。这仍不是多机可靠Worker。

## 资源核读记录

根目录登记 `data/import_reviews.json`：

```typescript
type SourceReview = {
  source_url: string;
  classification: "opportunity_notice" | "historical_report" | "opening_information" | "information_notice" | "unknown";
  body_text_sha256: string | null;
  resources: Array<{
    url: string; archive_member: string | null; sha256: string;
    status: "reviewed" | "decorative" | "not_relevant";
    method: string; scope: string; checked_at: string;
    pages_total: number | null; pages_read: number | null;
    notes: string[];
  }>;
  date_claims: DateClaim[];
  notes: string[];
};
// registry: {schema_version: 1, sources: SourceReview[]}
```

核读记录只覆盖实际检查过的资源。哈希变化后需要重新核对。视频仅提供原文入口。

日期按用途分组。校内提交、赛事报名、活动时间和录取后确认不可合并；相同用途不同值展示两边来源与摘录，不选择“正确”值。缺年份不补日期。已发现的官网1月22日与附件1月25日必须保留为待核验冲突，另列赛事主办方节点。

## 读取与写入边界

- 入口仅允许无凭据HTTPS公开高校域名（sysu.edu.cn及子域）与指定来源域名（mp.weixin.qq.com、mmbiz.qpic.cn等经列明的官方媒体主机）；不能接受任意上游或本地文件。
- 每次请求、重定向和资源URL均重新检查允许域名与解析地址，拒绝本机/内网/特殊用途IP，禁用环境代理和默认认证。只做受限GET，带明确时限、请求数量、单文件/累计体积及归档成员限制。
- 外部报名表、登录系统、邮箱、群二维码不自动提交/进入；发现后列出未读及原因。视频不在自动读取范围内并提供原文入口；正文范围外普通导航链接单独展示、不作为正文/附件核读缺口，附件及嵌入PDF仍检查。
- 本机POST拒绝不可信Origin/Host，不能只依赖CORS。API入口统一队列逐篇处理；报告写入固定runtime目录，以独立ID与原子替换防止覆盖或任意路径读写。API错误不含本机路径、堆栈、请求头或密钥。
- 不执行附件，不按归档路径批量解压；拒绝路径穿越、符号链接、解压炸弹和超限成员。PDF使用固定依赖提取；不支持格式明确标unsupported。

## 验收

真实导入请求必须在报告中产生正文、资源清单、已读范围与缺口，刷新可回读；新导入自动调用检查，不需要另外运行离线命令。受控HTTP测试覆盖资源遗漏、缺正文、跳转、私网、超限、归档、部分失败、日期用途/冲突、哈希漂移及重启状态；页面覆盖轮询、错误、历史报道、资源表、冲突及既有接口兼容。最后在本机独立端口联调数学建模与体育来源，报告真实已读和仍失败的资源。

## 微信公开文章自动读取补充

正文增加向后兼容的可空字段 acquisition_method（bounded_http 或 automated_public_browser）、title、author、published_at。当前API对微信文章优先使用共享隔离普通浏览器；原HTTP全部网络限额不能直接套用到浏览器，方法、配置和单独边界见[公众号自动读取](WECHAT_AUTOMATIC_READING.md)。失败仍保留正文受阻状态，不用旧缓存代替当前成功。

## 简明重点与完整依据

默认展示`key_points`，概况一句话、单场时间地点两行、其他栏目少量关键要求。`items`保留完整逐字依据并按节折叠；重点允许有依据的转述，与原文摘录分开校验。无效摘要不删除已定位的依据，多场配对及截止用途不能为压缩而混淆。自动与主动导入使用同一报告模型，见[活动报告](AUTOMATIC_ACTIVITY_REPORT.md)。
