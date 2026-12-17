export const MAX_IMAGE_BYTES=4*1024*1024;
export const IMAGE_TYPES=['image/jpeg','image/png','image/webp'] as const;
export type ImageInput={name:string;data_url:string};
export type PictureMessage={text:string;images:ImageInput[];thinking:boolean;intent:'chat'|'plan'};
export function imageInputs(value:unknown):ImageInput[]{
  if(!Array.isArray(value)||value.length>3)throw new Error('最多添加3张图片。');
  return value.map(raw=>{
    if(!raw||typeof raw!=='object'||Array.isArray(raw))throw new Error('图片格式无效。');
    const v=raw as Record<string,unknown>;
    if(Object.keys(v).some(key=>!['name','data_url'].includes(key))||typeof v.name!=='string'||!v.name.trim()||[...v.name].length>200||/[\x00-\x1f]/.test(v.name)||typeof v.data_url!=='string')throw new Error('图片格式无效。');
    const prefix=/^data:(image\/(?:jpeg|png|webp));base64,/.exec(v.data_url);
    if(!prefix)throw new Error('仅支持 JPEG、PNG、WebP 图片。');
    const encoded=v.data_url.slice(prefix[0].length);
    if(!encoded.length||encoded.length>4*Math.ceil(MAX_IMAGE_BYTES/3)||encoded.length%4!==0||!/^[A-Za-z0-9+/]*={0,2}$/.test(encoded))throw new Error('图片格式无效或超过4 MiB。');
    const bytes=encoded.length/4*3-(encoded.endsWith('==')?2:encoded.endsWith('=')?1:0);
    if(bytes>MAX_IMAGE_BYTES)throw new Error('每张图片不能超过4 MiB。');
    return {name:v.name,data_url:v.data_url};
  });
}
function readDataURL(file:File):Promise<string>{return new Promise((resolve,reject)=>{
  const reader=new FileReader();reader.onload=()=>typeof reader.result==='string'?resolve(reader.result):reject(new Error('图片读取失败。'));
  reader.onerror=()=>reject(new Error('图片读取失败，请重新选择。'));reader.onabort=()=>reject(new Error('图片读取已取消。'));reader.readAsDataURL(file);
});}
export async function readImageFiles(files:File[],existing:ImageInput[],isCurrent:()=>boolean,read:(file:File)=>Promise<string>=readDataURL):Promise<ImageInput[]|null>{
  if(existing.length+files.length>3)throw new Error('最多添加3张图片。');
  for(const file of files){
    if(!IMAGE_TYPES.includes(file.type as typeof IMAGE_TYPES[number]))throw new Error('仅支持 JPEG、PNG、WebP 图片。');
    if(!file.size||file.size>MAX_IMAGE_BYTES)throw new Error('每张图片须大于0且不超过4 MiB。');
    if(!file.name.trim()||[...file.name].length>200||/[\x00-\x1f]/.test(file.name))throw new Error('图片名称过长，请重命名后重试。');
  }
  const added=await Promise.all(files.map(async file=>({name:file.name,data_url:await read(file)})));
  if(!isCurrent())return null;
  return [...existing,...imageInputs(added)];
}
export function pictureMessage(value:PictureMessage):PictureMessage{
  const images=imageInputs(value.images);
  if(value.intent==='plan'&&images.length)throw new Error('请先在普通聊天中分析图片，再添加通知生成计划。');
  const text=value.text.trim()?value.text:(images.length?'请帮我分析这些图片，说明主要内容和需要注意的地方。':'');
  if(!text||[...text].length>2000)throw new Error('请输入不超过2000字的问题，或添加图片。');
  return {text,images,thinking:value.thinking,intent:value.intent};
}
export function messageIdentity(value:PictureMessage):string{return JSON.stringify(pictureMessage(value));}
