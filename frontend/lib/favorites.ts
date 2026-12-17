export const FAVORITES_KEY = "campuspilot.favorites.v1";
export type Store = Pick<Storage, "getItem" | "setItem">;
export type FavoriteResult = {ids:string[]; error:string | null};
const validId=(id:unknown):id is string=>typeof id==="string" && /^[A-Za-z0-9_-]{1,100}$/.test(id);
export function readFavorites(store:Store):FavoriteResult {
  try {
    const raw=store.getItem(FAVORITES_KEY);
    if(raw===null) return {ids:[],error:null};
    if(raw.length>60000) throw Error();
    const data=JSON.parse(raw);
    if(data?.version!==1 || !Array.isArray(data.ids) || data.ids.length>500 || !data.ids.every(validId)) throw Error();
    return {ids:[...new Set<string>(data.ids)],error:null};
  } catch { return {ids:[],error:"无法读取收藏，请检查浏览器存储设置。原有数据未被覆盖。"}; }
}
export function toggleFavorite(store:Store,id:string):FavoriteResult {
  return toggleArticleFavorite(store,[id]);
}
/**
 * Toggle one article that may be known under more than one id (for example a reference
 * sample and its collected record). Saving writes every id so both detail pages agree;
 * cancelling removes only this article's ids and leaves everything else untouched.
 */
export function toggleArticleFavorite(store:Store,keys:string[]):FavoriteResult {
  const current=readFavorites(store);
  if(current.error) return current;
  const unique=[...new Set(keys)];
  if(!unique.length || unique.some(key=>!validId(key))) return {...current,error:"无法收藏这条机会。"};
  const saved=unique.some(key=>current.ids.includes(key));
  const ids=saved?current.ids.filter(value=>!unique.includes(value)):[...current.ids,...unique.filter(key=>!current.ids.includes(key))];
  if(ids.length>500) return {...current,error:"收藏已满，请先取消部分收藏。"};
  try { store.setItem(FAVORITES_KEY,JSON.stringify({version:1,ids})); return {ids,error:null}; }
  catch { return {...current,error:"收藏未保存，请检查浏览器存储空间和权限后重试。"}; }
}
