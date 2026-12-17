export type AuthUser={id:string;username:string;role?:'member'|'admin';nickname?:string;avatar_version?:string|null};
export type AuthSession={mode:'local'|'accounts';user:AuthUser|null};
export const AUTH_CHANGE_KEY='campuspilot.auth.changed';
export function parseSession(input:unknown):AuthSession{
  if(!input||typeof input!=='object')throw new Error('登录状态无效');
  const value=input as Record<string,unknown>;
  if(value.mode!=='local'&&value.mode!=='accounts')throw new Error('登录状态无效');
  if(value.user===null)return {mode:value.mode,user:null};
  if(value.mode==='local'||!value.user||typeof value.user!=='object')throw new Error('登录状态无效');
  const user=value.user as Record<string,unknown>;
  if(typeof user.id!=='string'||!/^[A-Za-z0-9_-]{1,100}$/.test(user.id)||typeof user.username!=='string'||!user.username.trim()||[...user.username].length>128||/[\x00-\x1f\x7f]/.test(user.username))throw new Error('登录状态无效');
  if(user.role!==undefined&&user.role!=='member'&&user.role!=='admin')throw new Error('登录状态无效');
  if(user.nickname!==undefined&&(typeof user.nickname!=='string'||!user.nickname.trim()||[...user.nickname].length>128||/[\x00-\x1f\x7f]/.test(user.nickname)))throw new Error('登录状态无效');
  // Unedited legacy usernames can be longer than the new nickname limit.
  if(typeof user.nickname==='string'&&[...user.nickname].length>24&&user.nickname!==user.username)throw new Error('登录状态无效');
  if(user.avatar_version!==undefined&&user.avatar_version!==null&&(typeof user.avatar_version!=='string'||!/^[a-f0-9]{64}$/.test(user.avatar_version)))throw new Error('登录状态无效');
  return {mode:'accounts',user:{id:user.id,username:user.username,...(user.role===undefined?{}:{role:user.role as 'member'|'admin'}),...(user.nickname===undefined?{}:{nickname:user.nickname as string}),...(user.avatar_version===undefined?{}:{avatar_version:user.avatar_version as string|null})}};
}
export function parseFavoriteIds(input:unknown):string[]{
  const value=input as {ids?:unknown};
  if(!value||!Array.isArray(value.ids)||value.ids.length>500||!value.ids.every(id=>typeof id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(id)))throw new Error('收藏响应无效');
  return [...new Set<string>(value.ids)];
}
export function sessionIdentity(session:AuthSession|null):string{return session?session.mode==='local'?'local':session.user?.id??'anonymous':'pending';}
