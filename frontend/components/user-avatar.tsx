'use client';
import {useState} from 'react';
import type {AuthUser} from '@/lib/auth-client';

export function avatarHref(user:AuthUser){return user.avatar_version?'/api/auth/avatar?account='+encodeURIComponent(user.id)+'&v='+user.avatar_version:undefined;}
export function UserAvatar({user,preview,large=false}:{user:AuthUser;preview?:string|null;large?:boolean}){
  const src=preview===undefined?avatarHref(user):preview??undefined;
  const [failed,setFailed]=useState('');
  const initial=[...(user.nickname??user.username).trim()][0]??'我';
  return <span className={'user-avatar'+(large?' user-avatar-large':'')} aria-hidden="true">{src&&src!==failed?<img key={src} src={src} alt="" onError={()=>setFailed(src)}/>:<span>{initial}</span>}</span>;
}
