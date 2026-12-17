export function articleBatch<T>(items:readonly T[],requestedPage:number,size:number){
  if(!Number.isInteger(size)||size<1)throw new RangeError('Invalid batch size');
  const total=items.length,pageCount=Math.max(1,Math.ceil(total/size));
  const page=Math.min(pageCount-1,Math.max(0,Number.isFinite(requestedPage)?Math.floor(requestedPage):0));
  const offset=page*size;
  return {items:items.slice(offset,offset+size),page,pageCount,total,start:total?offset+1:0,end:Math.min(offset+size,total)};
}
