import type { CollectedNotice } from "./types.ts";

export const collectionLabels:Record<CollectedNotice["status"],string> = {
  queued:"已进入报告队列", extracting:"正在读取与生成完整报告", validated:"完整报告已生成 · 待核验",
  needs_review:"整理结果需要核对", failed:"AI 整理未完成", interrupted:"整理中断 · 原文已保存",
};

export function collectedReadingState(item:Pick<CollectedNotice,'status'|'processing_reason'|'body_text_available'>){
  const historical=item.processing_reason==='historical_backfill_text_only';
  const sourceOnly=historical||item.processing_reason==='source_text_only';
  const messages:Record<CollectedNotice['status'],string>={queued:'原文已保存，等待生成整理报告。',extracting:'正在读取与生成整理报告，完成后页面会自动更新。',validated:'原文已保存，关联的整理报告暂时不可读取。',needs_review:'整理结果仍需核对，可先查阅已保存的原文。',failed:'本次整理报告未能完成，已保存的原文仍可阅读。',interrupted:'本次整理已中断，已保存的原文仍可阅读。'};
  const humanReason=item.processing_reason&&/[\u3400-\u9fff]/.test(item.processing_reason)?item.processing_reason:null;
  if(item.body_text_available===false)return {message:'正文主要为图片或媒体，尚未核读；目前保存了标题、日期和资源位置。',poll:!sourceOnly&&(item.status==='queued'||item.status==='extracting'),revealSource:true};
  return {message:historical?'历史补读已保存原文，可直接阅读；未自动调用 AI 生成报告。':sourceOnly?'这篇公告已保存原文，尚未生成 AI 整理报告。你可以直接阅读下方原文。':humanReason??messages[item.status],poll:!sourceOnly&&(item.status==='queued'||item.status==='extracting'),revealSource:sourceOnly};
}

export function workerOnline(state:{watch_enabled:boolean;heartbeat:string|null},now=Date.now()){
  const age=state.heartbeat ? now-Date.parse(state.heartbeat) : Infinity;
  return state.watch_enabled && Number.isFinite(age) && age>=0 && age<10*60*1000;
}

export function checkedTime(value:string|null){
  if(!value || !Number.isFinite(Date.parse(value)))return "尚未检查";
  return new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(value));
}

export function collectionIssue(code:string|null){
  const labels:Record<string,string>={
    wechat_client_required:"公开历史列表需要微信客户端，目前仅能读取已知文章。",
    wechat_verification_required:"部分文章要求微信人工验证，未取得这些文章正文；其他可读文章仍会保存并继续更新。",
    browser_unavailable:"专用读取浏览器暂不可用。",
    account_unverified:"文章发布账号尚未确认，未加入列表。",
    listing_unavailable:"公开入口暂未列出可读文章。",
    article_unavailable:"部分文章暂未读到，已保留记录。",
    authentication_required:"部分官网通知需要校内账号登录，未取得这些正文；其他公开文章会继续保存。",
    tls_unavailable:"来源的 HTTPS 连接暂未成功，未取得页面内容，将按计划重试。",
    wechat_external_unread:"官网列出的部分文章仍跳转微信，这些正文尚未取得；可直接读取的官网文章会继续保存。",
    redirect_blocked:"部分官网通知转到其他页面，正文尚未取得；可打开来源原文确认是否需要校内登录。",
    publication_date_unknown:"文章已取得，但发布日期未确认，暂未加入时间范围内的列表。",
    outside_collection_window:"文章发布时间早于采集起点，已正常跳过。",
  };
  return code ? labels[code]??"本轮读取未完成，已保留记录。" : null;
}
