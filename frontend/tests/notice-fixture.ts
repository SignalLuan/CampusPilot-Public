// Synthetic public-notice fixture. It is never loaded by the application.
export const noticeItem = {
  id:"notice_fixture", title:"公开活动测试公告", category:"校园活动", publisher:null, location:null,
  published_date:null, application_deadline:null, event_start_date:null, event_end_date:null,
  temporal_status:"unknown", source_url:"https://example.edu/notice", annotation_status:"reference_reviewed",
  model_tested:false, manual_review_required:true,
};
export const noticeSummary = {location:"按四个岗位安排，见详情", schedule:"分岗位、分阶段进行，保留原始月日", capacity:"各岗位分别招募，见岗位安排"};
export const noticeDetails = {
  schema_version:1,
  summary:noticeSummary,
  sections:[{
    id:"volunteer-roles", title:"志愿岗位安排", items:[
      {title:"入场引导", facts:[{label:"时间",value:"11月29日 8:00—12:00"},{label:"地点",value:"东门"},{label:"人数",value:"20人"},{label:"工作内容",value:"引导入场"}], links:[], evidence:[{excerpt:"入场引导：11月29日 8:00—12:00，东门，20人，引导入场。"}]},
      {title:"场内服务", facts:[{label:"时间",value:"11月29日 9:00—13:00"},{label:"地点",value:"主会场"},{label:"人数",value:"15人"}], links:[], evidence:[{excerpt:"场内服务：11月29日 9:00—13:00，主会场，15人。"}]},
      {title:"物资整理", facts:[{label:"工作内容",value:"清点并发放物资"}], links:[], evidence:[{excerpt:"物资整理：清点并发放物资。"}]},
      {title:"赛后协助", facts:[{label:"时间",value:"11月30日 15:00—17:00"}], links:[], evidence:[{excerpt:"赛后协助：11月30日 15:00—17:00。"}]},
    ],
  },{
    id:"contest-stages", title:"绘画分组与阶段", items:[
      {title:"低年级组", facts:[{label:"分组",value:"一至三年级"},{label:"初赛",value:"12月1日前提交作品"},{label:"决赛",value:"另行通知"}], links:[{label:"提交作品",url:"https://forms.qq.com/synthetic-public-entry"}], evidence:[{excerpt:"低年级组（一至三年级）：12月1日前提交作品；决赛另行通知。"}]},
    ],
  }],
  coverage:{body_scope:"网页正文与已核读图片的公开规则转录",unread:["附件尚未读取"],omitted:["页脚导航"],not_stated:["application_deadline","costs"],contact_status:"not_provided"},
};
export function noticePayload() {
  return structuredClone({
    as_of:"2026-11-26",data_mode:"reviewed_public_samples",item:{...noticeItem,content_summary:noticeSummary},
    extraction:{
      title:noticeItem.title,publisher:null,category_label:"校园活动",published_date:null,published_at:null,location:null,
      capacity:{maximum:null,guaranteed_places:null,evidence:[]},deadlines:[],
      event_period:{start_date:null,end_date:null,start_at:null,end_at:null,timezone:null,timezone_basis:"unknown",evidence:[]},
      admission_announcement:{raw_text:null,normalized_at:null,timezone:null,timezone_basis:"unknown",evidence:[]},
      eligibility:[],required_materials:[],other_listed_materials:[],
      application:{questionnaire_url:null,questionnaire_specific_deadline:null,email:null,application_form_pdf:null,evidence_bundle_pdf:null,evidence_bundle_max_size_raw:null,evidence_bundle_max_bytes:null,application_form_filename_template:null,evidence_bundle_filename_template:null,email_subject_template:null,evidence:[]},
      costs:{provided:null,self_paid:null,application_fee:null,evidence:[]},contact:{name:null,phone:null,email:null,evidence:[]},workload_estimate_hours:null,review_notes:[],
    },
    source:{url:noticeItem.source_url,published_date:null,text:noticeDetails.sections.flatMap(section => section.items.flatMap(entry => entry.evidence.map(evidence => evidence.excerpt))).join("\n")},
    notice_details:noticeDetails,
  });
}
