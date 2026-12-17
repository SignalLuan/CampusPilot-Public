import test from 'node:test';
import assert from 'node:assert/strict';
import {mergeOwnedOpportunities} from '../lib/imported-opportunities.ts';
import {favoriteKeyOf,kindOfFavoriteKey,splitFavorites} from '../lib/discovery.ts';
import {noticeFromHref,assistantHref} from '../lib/assistant-selection.ts';
import {parseNotices,parseConversation} from '../lib/assistant-client.ts';
import {toggleArticleFavorite} from '../lib/favorites.ts';
import {favoriteKeysFor} from '../lib/detail-favorites.ts';

const id='a'.repeat(32),href='/import?id='+id,key='imported:'+id;
const owned={id,key,href,title:'合成科研公告',source_url:'https://www.sysu.edu.cn/owned.htm',primary_category:'科研升学',status:'finished',activity_status:'ready'} as const;

test('imported cards can be saved, shown in favorites and cancelled',()=>{
  const items=mergeOwnedOpportunities([],[owned]);
  const favorite=favoriteKeyOf({kind:'imported',id});
  assert.equal(favorite,'imported-'+id);
  assert.equal(kindOfFavoriteKey(favorite),'imported');
  assert.deepEqual(items[0].favorite_keys,[favorite]);
  let value:string|null=null;
  const storage={getItem:()=>value,setItem:(_key:string,next:string)=>{value=next;}};
  const saved=toggleArticleFavorite(storage,items[0].favorite_keys);
  assert.equal(saved.error,null);
  assert.equal(splitFavorites(items,saved.ids).shown[0].href,href);
  assert.deepEqual(toggleArticleFavorite(storage,items[0].favorite_keys).ids,[]);
});

test('imported report links select an assistant material and accept its citations',()=>{
  const notice=noticeFromHref(href,owned.title,owned.source_url);
  assert.equal(notice.key,key);
  assert.equal(assistantHref([notice]),'/assistant?notice='+encodeURIComponent(key));
  assert.equal(parseNotices({items:[notice],total:1}).items[0].href,href);
  const chat=parseConversation({id:'b'.repeat(32),title:'合成会话',notice_ids:[key],use_profile:false,revision:1,updated_at:'today',turns:[{id:'c'.repeat(32),text:'条件是什么',status:'finished',reason:null,profile_dependent:false,sources:[notice],created_at:'today',answer:{paragraphs:[{kind:'fact',text:'合成事实',citations:[{notice_id:key,href,title:owned.title,fingerprint:'f'.repeat(64),excerpt:'合成依据'}]}]}}]});
  assert.equal(chat.turns?.[0].answer?.paragraphs[0].citations[0].href,href);
  for(const forged of ['/import?id=../../secret',href+'&owner=someone',href+'#extra'])assert.throws(()=>noticeFromHref(forged,'forged'));
});

test('importing a previously saved public article preserves and cancels all favorite aliases',()=>{
  const publicCard={...mergeOwnedOpportunities([],[owned])[0],key:'notice-'+id,kind:'collected' as const,favorite_keys:['notice-'+id]};
  const items=mergeOwnedOpportunities([publicCard],[owned]);
  assert.equal(splitFavorites(items,['notice-'+id]).shown.length,1);
  assert.deepEqual(items[0].favorite_keys,favoriteKeysFor({kind:'imported',id,url:owned.source_url},[{kind:'collected',id,url:owned.source_url}]));
  let value=JSON.stringify({version:1,ids:items[0].favorite_keys});
  assert.deepEqual(toggleArticleFavorite({getItem:()=>value,setItem:(_key,next)=>{value=next;}},items[0].favorite_keys).ids,[]);
});

test('public details cancel imported aliases of the same owned article',async()=>{
  const mod=await import('../lib/imported-opportunities.ts');
  assert.equal(typeof mod.ownedArticleFavoriteKeys,'function');
  const publicKey='notice-'+id;
  const keys=mod.ownedArticleFavoriteKeys([publicKey],owned.source_url,[owned]);
  let value=JSON.stringify({version:1,ids:['unrelated',publicKey,'imported-'+id]});
  const result=toggleArticleFavorite({getItem:()=>value,setItem:(_key,next)=>{value=next;}},keys);
  assert.deepEqual(result.ids,['unrelated']);
  assert.equal(splitFavorites(mergeOwnedOpportunities([],[owned]),result.ids).shown.length,0);
  assert.deepEqual(mod.ownedArticleFavoriteKeys([publicKey],'https://example.edu.cn/other',[owned]),[publicKey]);
  assert.deepEqual(mod.ownedArticleFavoriteKeys([publicKey],undefined,[owned]),[publicKey]);
});
