export const mainNavigation=[
  {href:'/',label:'我的方向',icon:'home'},
  {href:'/discover',label:'发现机会',icon:'search'},
  {href:'/saved',label:'我的收藏',icon:'saved'},
  {href:'/following',label:'我的关注',icon:'compass'},
  {href:'/assistant',label:'智能助理',icon:'spark'},
  {href:'/actions',label:'行动中心',icon:'edit'},
] as const;
export const toolNavigation=[{href:'/updates',label:'采集状态',icon:'sync'},{href:'/import',label:'导入公告',icon:'add'}] as const;
export function navigationActive(path:string,href:string):boolean{
  if(href==='/')return path==='/'||path==='/profile';
  if(href==='/following')return path==='/following'||path.startsWith('/following/');
  if(href==='/discover')return path==='/discover'||path.startsWith('/opportunities/')||path.startsWith('/updates/');
  return path===href;
}
export function pageName(path:string):string{
  if(path==='/profile')return '编辑我的方向';
  if(path==='/following/review')return '来源申请处理';
  if(path.startsWith('/opportunities/')||path.startsWith('/updates/'))return '机会详情';
  return [...mainNavigation,...toolNavigation].find(n=>n.href===path)?.label??'CampusPilot';
}
const SIDEBAR_KEY='campuspilot.sidebar.v1';
type StorageLike={getItem:(key:string)=>string|null;setItem:(key:string,value:string)=>void};
export function readSidebarPreference(storage:Pick<StorageLike,'getItem'>):boolean{
  try{return storage.getItem(SIDEBAR_KEY)==='collapsed';}catch{return false;}
}
export function saveSidebarPreference(storage:Pick<StorageLike,'setItem'>,collapsed:boolean):void{
  try{storage.setItem(SIDEBAR_KEY,collapsed?'collapsed':'expanded');}catch{/* Optional UI preference; the navigation still works. */}
}
