# 公开公告详情补充契约



现有 18 字段 V2 抽取结构保持可追溯。在已登记样本目录增加固定文件 `notice_details.json`，承载多岗位、分组、阶段和提交链接；API 不枚举任意目录或接受客户端文件路径。此前 `annotation_info.json` 保留为历史复核记录。

## 文件与 API 类型

```typescript
type ContentSummary = {
  location: string | null;
  schedule: string | null;
  capacity: string | null;
};
type NoticeDetails = {
  schema_version: 1;
  summary: ContentSummary;
  sections: Array<{
    id: string; // 小写字母开头，只含小写字母、数字、横线；不得重复
    title: string;
    items: Array<{
      title: string;
      facts: Array<{label: string; value: string}>;
      links: Array<{label: string; url: string}>;
      evidence: Array<{excerpt: string}>;
    }>;
  }>;
  coverage: {
    body_scope: string;
    unread: string[];
    omitted: string[];
    not_stated: Array<"application_deadline" | "location" | "capacity" | "costs" | "materials" | "workload">;
    contact_status: "published" | "not_provided" | "redacted" | "unknown";
  };
};
```

`GET /api/v1/opportunities` 的每个 item 与详情 item 增加 `content_summary: ContentSummary | null`。`GET /api/v1/opportunities/{id}` 增加 `notice_details: NoticeDetails | null`。没有补充文件的既有样本均返回 null；不要求重写历史基线。前端可兼容缺失的新字段，但有值时必须校验类型。

`summary` 是有来源依据的展示说明，不写回统一地点、精确总人数、活动区间或报名截止。例如“按四个岗位安排，见详情”不能转成所有人连续到岗的活动时间。源文缺年份时保留原始月日，不凭空生成时间戳。

每个 item 必须有非空证据，摘录须能在保存的 `source.txt` 连续定位。facts 的 value 采用原文文字；链接只能来自公开原文，按既有 HTTP(S) 无凭据公网链接格式检查，不自动访问表单。summary 和小标题是整理文案，不假冒原文摘录。

来源中图片的公开规则若已实际核读，可将可确认文字另加带来源说明的转录段到 `source.txt`，记录图片地址及读取边界；不读得清的文字列入 unread。不能把图片、附件尚未读取写成原文没提供。网页导航、页脚和示例个人学号等非必要内容可省略，并列入 omitted。随附样本的联系方式已替换为占位内容，不再统一填 null。

## 页面行为与验证重点

- 补充章节位于申请条件之前，岗位、阶段、分组和链接直接可见，不藏在整理备注里；原文仍可回查。
- 列表和侧栏优先使用非空 content_summary 的地点、时间、名额展示说明，数值字段不补造。
- coverage 明确显示已整理范围、尚未读取和主动省略；contact 状态与内容一致。已核对 not_stated 字段使用“原文未提供”，其余空值使用“待核对原文”，不一律显示“未注明”。
- 模型调用状态不变：两条新增样本仍为 AI 辅助参考、human_review_status=pending、model_tested=false。本轮无需模型 API。
- 固定文件的符号链接、目录联接、非法结构、重复章节 ID、非连续证据、危险链接均拒绝，安全错误不回显内部路径。
- 保留 e67cf04 历史提交；最后运行完整前后端测试、类型检查、构建、真实浏览器联调和提交隐私检查，再更新原草稿 PR。用户在 Edge 查看使用的本地服务在更新后重新启动，保持仅本机访问。
