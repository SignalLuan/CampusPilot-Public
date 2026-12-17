export function AssistantPictures({images,onRemove,disabled=false}:{images:{name:string;src:string}[];onRemove?:(index:number)=>void;disabled?:boolean}){
  if(!images.length)return null;
  return <div className="assistant-pictures" aria-label={onRemove?'待发送图片':'已发送图片'}>{images.map((image,index)=><figure key={index}>
    {/* Private pictures use the browser session, not Next's image optimizer. */}
    <a href={image.src} target="_blank" rel="noreferrer" aria-label={'查看图片：'+image.name}><img src={image.src} alt={image.name} loading="lazy" decoding="async"/></a>
    <figcaption title={image.name}>{image.name}</figcaption>{onRemove&&<button type="button" aria-label={'移除图片：'+image.name} disabled={disabled} onClick={()=>onRemove(index)}>×</button>}
  </figure>)}</div>;
}
