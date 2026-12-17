export function safeReturnPath(value:string|null|undefined):string{
  if(!value||!value.startsWith('/')||value.startsWith('//')||/[\\\u0000-\u0020\u007f]/.test(value))return '/';
  try{
    const decoded=decodeURIComponent(value);
    if(decoded.startsWith('//')||/[\\\u0000-\u001f\u007f]/.test(decoded))return '/';
    const url=new URL(value,'http://campuspilot.local');
    if(url.origin!=='http://campuspilot.local'||url.pathname==='/account'||url.pathname.startsWith('/account/')||url.pathname==='/api'||url.pathname.startsWith('/api/'))return '/';
    return value;
  }catch{return '/';}
}
export const guideSteps=[
  {id:'direction',title:'我的方向',description:'填写你的目标方向，AI为你智能评分推荐机会。',href:'/',action:'打开我的方向'},
  {id:'discover',title:'发现机会',description:'输入关键词或选择类别，找到公告后点击查看详情。',href:'/discover',action:'打开发现机会'},
  {id:'saved',title:'我的收藏',description:'点击公告上的收藏，在这里集中查看和继续阅读。',href:'/saved',action:'打开我的收藏'},
  {id:'following',title:'我的关注',description:'粘贴公众号文章链接，确认关注后查看近一个月文章及后续更新。',href:'/following',action:'打开我的关注'},
  {id:'assistant',title:'智能助理',description:'输入问题或选择一篇公告，让AI解读要求、提供建议和生成计划草稿。',href:'/assistant',action:'打开智能助理'},
  {id:'actions',title:'行动中心',description:'确认计划草稿后创建项目，按任务清单完成准备并更新进度。',href:'/actions',action:'打开行动中心'},
  {id:'updates',title:'采集状态',description:'刷新查看来源的检查进度和读取结果，了解哪些文章尚未读到。',href:'/updates',action:'打开采集状态'},
  {id:'import',title:'导入公告',description:'粘贴公告链接并导入，生成活动报告并保存到自己的导入记录。',href:'/import',action:'打开导入公告'},
] as const;
type StorageLike={getItem:(key:string)=>string|null;setItem:(key:string,value:string)=>void};
const key=(userId:string)=>'campuspilot.guide.v1.'+encodeURIComponent(userId);
export function guideSeen(storage:Pick<StorageLike,'getItem'>,userId:string):boolean{try{return storage.getItem(key(userId))==='seen';}catch{return false;}}
export function markGuideSeen(storage:Pick<StorageLike,'setItem'>,userId:string):void{try{storage.setItem(key(userId),'seen');}catch{/* Help remains available when storage is disabled. */}}
