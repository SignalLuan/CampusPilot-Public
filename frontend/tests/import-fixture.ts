// Synthetic report; never used by the runtime application.
export function importFixture() {
  const claim = {kind:"campus_submission",label:"校内提交",raw_text:"1月22日",date:null,source_url:"https://math.sysu.edu.cn/notice",resource_id:null,source_location:"正文"};
  return {
    schema_version:1,id:"a".repeat(32),status:"finished",source_url:claim.source_url,created_at:"2026-11-26T01:00:00Z",updated_at:"2026-11-26T01:01:00Z",
    classification:"historical_report",body:{status:"read",text:"公开正文 <script>alert(1)</script>",sha256:"b".repeat(64),selector:"article",reason:null,acquisition_method:null,title:null,author:null,published_at:null},
    resources:[{id:"r1",url:"https://math.sysu.edu.cn/a.zip",kind:"pdf",scope:"attachment",parent_id:null,archive_member:"附件/规则.pdf",read_state:"text_extracted",sha256:"c".repeat(64),text_excerpt:"1月25日",read_scope:"提取第1页文字",gap:"图示尚未核读",review_method:null,pages_total:2,pages_read:1,ocr_text:null,content_role:"unknown"}],
    gaps:[{resource_id:"r1",code:"visual_unread",description:"图示尚未核读"}],date_claims:[claim],date_conflicts:[{kind:claim.kind,label:claim.label,claims:[claim,{...claim,raw_text:"1月25日",resource_id:"r1",source_location:"附件第1页"}],explanation:"相同用途日期不一致，待发布方核验"}],
    coverage_status:"needs_review",full_read_verified:false,notes:["下载成功不代表已经核读"],activity:null,
  };
}
