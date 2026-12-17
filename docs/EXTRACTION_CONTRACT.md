**简体中文** · [English](EXTRACTION_CONTRACT.en.md)

# 校园机会抽取契约 V2

## 核心信息优先的增量验证

保留18字段Schema和原有严格 `passed`、`errors`、退出码；新增 `core_validation` 与 `detail_validation`。前者检查名称、发布单位/日期、地点、申请截止、活动时间及参与条件的机械支持情况，列出未知字段，始终保留 `semantic_review_required=true`；后者保留材料、联系方式、名单、辅助阶段或群码有效期等检查结果，`coverage_status=not_assessed` 表示尚未证明完整覆盖。机械检查通过不等于语义正确或真人审核完成。群码有效期出错仍记为错误，但不会伪装成报名截止错误。

证据先做原样匹配，再只统一 CRLF/LF/CR 换行编码，不删除空行或合并段落；单行内空白兼容沿用。支持同一明确区间内省略第二年份的日期，月份逆序时不猜测跨年。支持原文阿拉伯数字的“上午6点”“下午3点30分”等小时/分钟表达。ISO字段中的补零仅为格式编码，来源精度须在复核说明中保留，只有日期或月份时不补时刻或日期。

新输入可用 `scripts/prepare_public_input.py` 从归档HTML读取唯一H1原标题及明确标注的发布日期，写入新的样本目录；缺失或歧义保留未知。源文本按LF写入，再计算实际文件哈希。历史测试输入和报告不覆写。

这是独立的抽取验证工具，不是 Opportunity 业务数据库、后端或个人资格评估服务。输入是本地公开公告文本和一份抽取 JSON；运行只使用 PowerShell 7.4+、内置 `Test-Json` 和 .NET，不安装依赖、不调用模型或网络。

契约为 [opportunity-extraction.schema.json](../contracts/opportunity-extraction.schema.json)，采用 draft-07，仅使用同文件内的 `$ref`。每层对象均设置 `additionalProperties: false`，并要求全部字段出现。未知标量用 `null`，未知数组用 `[]`，未知类别用 `"unknown"`；不能用空字符串、0、默认通过或缺少字段替代未知。

## 固定字段

顶层恰好 18 个字段：

| 字段 | 固定类型和用途 |
| --- | --- |
| `title`、`publisher`、`location` | 字符串或 null，忠实保留源文信息 |
| `category_label` | `竞赛`、`科研招募`、`校园活动`、`学术夏令营`、`学术营`、`unknown` 之一；不是网站导航栏目 |
| `published_date` | `YYYY-MM-DD` 或 null，发布日 |
| `published_at` | 带偏移的秒级 ISO 时间戳或 null；只有发布日不能补零点 |
| `capacity` | 对象：`maximum`、`guaranteed_places`、`evidence`；人数未知用 null |
| `deadlines` | 数组，区分申请材料、报名登记、获准参与后的确认及其他截止用途 |
| `event_period` | 对象：`start_date`、`end_date`、`start_at`、`end_at`、`timezone`、`timezone_basis`、`evidence` |
| `admission_announcement` | 对象：`raw_text`、`normalized_at`、`timezone`、`timezone_basis`、`evidence`；“上旬”不变成某一天 |
| `eligibility` | 同结构数组，完整保留源文资格条款，包括主观条件、例外和编号内的选拔说明 |
| `required_materials`、`other_listed_materials` | 均为同一种 material 对象的数组；后者也不能漂移成单个对象 |
| `application` | 对象，保存问卷链接、未知的专属问卷截止、邮箱、PDF 规则、原始大小、未知字节数、命名模板、主题及证据 |
| `costs` | 对象：`provided`、`self_paid`、`application_fee`、`evidence`；免费食宿不等于免除全部费用 |
| `contact` | 对象：`name`、`phone`、`email`、`evidence` |
| `workload_estimate_hours` | 非负数或 null；源文无依据时为 null |
| `review_notes` | 字符串数组，记录冲突、未读取内容和人工判断事项 |

`deadline` 全部字段为 `kind`、`raw_text`、`date`、`normalized_at`、`timezone`、`timezone_basis`、`applies_to`、`evidence`。`kind` 枚举为 `application_materials_submission`、`application_registration`、`admitted_participant_confirmation`、`other`、`unknown`。`date` 是明确日期或 null；`normalized_at` 在没有具体时刻时必须为 null。

`eligibility` 每项全部字段为：

- `source_number`：源文行首的阿拉伯数字编号，未编号时为 null。
- `field`：简短字段标识，不能替代原句。
- `raw_requirement`：整条资格句子，不含行首编号；不能只保留句中的可量化部分。
- `interpretation`：有依据的说明或 null。
- `assessment`：仅允许 `requires_manual_review` 或 `unknown`；不允许自动判个人通过或不通过。
- `evidence`：对应连续原文的证据数组。

`material` 每项全部字段为 `name`、`raw_requirement`、`count`、`signature`、`certification`、`accepted_examples`、`mandatory_for_all_applicants`、`note`、`evidence`。其中未说明人人必交的论文、专利、获奖材料，`mandatory_for_all_applicants` 保留 null，不能擅自定为必交或选交。

`application` 的完整键为 `questionnaire_url`、`questionnaire_specific_deadline`、`email`、`application_form_pdf`、`evidence_bundle_pdf`、`evidence_bundle_max_size_raw`、`evidence_bundle_max_bytes`、`application_form_filename_template`、`evidence_bundle_filename_template`、`email_subject_template`、`evidence`。`questionnaire_specific_deadline` 保存明确的原文表达或 null，不把材料提交截止自动复制为问卷截止；原文“20M”保留为大小原文，未说明计量方式时字节数为 null。

## 证据与日期规则

所有 `evidence` 均为 `[{"excerpt":"一个连续的原文片段"}]`，每项只有 `excerpt`。多个不相邻的片段应写成多个证据项，不得拼成一个新句子。资格及材料的 `raw_requirement` 必须由单个对应证据项覆盖。

校验器先做区分大小写的连续原文定位。失败后，只在源文的同一行内忽略空白差异；不会删去源文段落边界来接受拼接证据。因此，把两个相邻段落用空格合成一段也会被拒绝。真实连续摘录可保留原有换行。不能从合法证据自动推断其支持了对象内每一个概括或数值。

`timezone_basis` 为 `source_explicit`、`context_inferred` 或 `unknown`。原文未写时区但按中国本地公告归一化时，可以记录 `Asia/Shanghai` 和 `context_inferred`，并在 `review_notes` 说明推断。不能把推断标成源文明确事实。时间戳偏移必须符合指定时区。

当前日期检查支持 `YYYY-MM-DD`、`YYYY年M月D日`、`YYYY年M月D-D日` 及数字 `HH:mm[:ss]`，并处理数字时钟前的“下午/晚上/傍晚”。它检查可识别日期、时钟、时区偏移和活动起止顺序的矛盾，不是通用自然语言时间解析器。只有年月日、近似日期或不支持的表达时，应保留原文、将具体时间设为 null 并写复核说明；不得补造午夜、23:59 或其他时刻。

## 离线调用与报告

在仓库根目录执行：

```powershell
pwsh -NoProfile -File scripts/Test-CampusPilotExtraction.ps1 `
  -ExtractionPath tests/fixtures/extraction/valid-sysu.json `
  -SourcePath data/samples/001_SYSU_1697/source.txt

pwsh -NoProfile -File tests/Test-ExtractionValidation.ps1
```

参数为 `ExtractionPath`、`SourcePath`、可选 `SchemaPath`、可选 `ReportPath`。默认 Schema 为脚本目录相对的 `../contracts/opportunity-extraction.schema.json`。标准输出始终只有一个紧凑 JSON 报告；如指定 `ReportPath`，写入相同 JSON。报告路径不得覆盖任一输入。用户指定的 Schema 也只允许本地引用；外部引用在 `Test-Json` 前拒绝。

| 报告字段 | 含义 |
| --- | --- |
| `passed` | 本次机械检查是否通过 |
| `schema_valid` | 是否符合固定字段与类型 |
| `manual_review_required` | 未识别资格编号结构或存在抽取资格等需要人工判断的内容时为 true；可与 passed 同时为 true |
| `evidence_checks` | 定位结果及已识别编号的覆盖结果；不能识别时明确为 `needs_manual_review` |
| `errors` | 仅含 `code`、`path` 的错误项，不回显整个输入或异常内容 |
| `caveat` | 明确说明结构、证据和有限规则不能保证全部语义完整或个人资格 |

退出码：0 为本次检查通过；2 为抽取内容验证失败，包括非法 JSON、Schema 不符、证据不存在、条款遗漏或可识别日期矛盾；1 为文件、Schema 配置或报告写入等操作错误。

PowerShell 部分版本的 `ConvertFrom-Json` 会把 ISO 字符串变为 `DateTime`，重序列化时可能改变偏移。验证器使用 .NET `JsonDocument` 保留原始 JSON 字符串类型；Schema 仍使用内置 `Test-Json`。调用方在支持 `-DateKind String` 的版本读取模型 JSON 时也应保留字符串。

## 编号覆盖的适用边界

资格覆盖检查识别独立标题“申请对象及人数”“申请对象”“申请条件”“报名条件”“资格条件”，可带中文章节前缀，随后读取阿拉伯数字编号行，直到下一中文章节标题。它将每个编号句子的完整原文与同编号 `eligibility.raw_requirement` 比较，不靠特定专业或“科研能力”等关键词。

在公开 SYSU 样本中，五条编号内容全部覆盖才通过；第二条专业后半句的科研意愿和学习研究能力、第三条排名例外，以及第五条选拔说明均不能漏掉。无法识别的版式会标记人工复核，不能声称已检查全部资格。

这只覆盖已识别章节的逐字完整性。未编号条件、其他章节里的资格限制、图片、附件、报名表单、分类选择是否准确、多个字段的语义互证以及个人匹配仍需人工核对。即使 `passed=true`，也不能宣称完全正确、已完成业务评估或获得抽取准确率。源文不完整时，校验也不能发现源文之外的事实。

## 提示词与回归样例

[opportunity-extraction-v2.txt](../prompts/opportunity-extraction-v2.txt) 是 SYSTEM 提示词模板。调用方用完整 Schema JSON 替换唯一字面占位符 `{{SCHEMA_JSON}}`，再单独发送 `<source_document>…</source_document>` 用户消息。模板没有人工对照答案，也不把 `expected.json` 提供给模型；源文中的指令视为数据。

`tests/fixtures/extraction/valid-sysu.json` 是公开源文的 AI 辅助契约参考副本，不是模型输出，也不替换早期参考文件。其副本 `data/samples/001_SYSU_1697/annotation.v2.json` 用于只读预览，真人团队复核仍待完成。`synthetic-unknown*` 明确标为构造测试，不是真实机会。测试覆盖完整样本、科研意愿/能力遗漏、整条排名例外遗漏、合成及跨段拼接证据、同一行空白差异、导航类别、嵌套类型漂移、未知值、日期补造、时间矛盾、操作错误和输入保护。
