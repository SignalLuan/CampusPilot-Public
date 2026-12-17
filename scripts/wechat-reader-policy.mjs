const scriptHosts=new Set(['mp.weixin.qq.com','res.wx.qq.com','res2.wx.qq.com']);

export function sameArticle(value,target){
  try{const u=new URL(value),t=new URL(target);u.hash='';t.hash='';return u.href===t.href;}catch{return false;}
}

export function allowRequest(value,type,method,target){
  try{
    const u=new URL(value);
    if(u.protocol!=='https:'||u.port||u.username||u.password||method!=='GET')return false;
    if(type==='Document')return sameArticle(value,target);
    if(type==='Script')return scriptHosts.has(u.hostname)&&u.pathname.endsWith('.js');
    return false; // Images, videos, fonts, frames, metrics and arbitrary fetches are not needed for text.
  }catch{return false;}
}

export function successfulDocument(response,target){
  return response?.status===200&&sameArticle(response.url,target)&&['text/html','application/xhtml+xml'].includes(response.mimeType?.toLowerCase());
}
