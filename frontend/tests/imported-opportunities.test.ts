import {test} from 'node:test';
import assert from 'node:assert/strict';
import {parseSnapshot,emptyProfile} from '../lib/profile-client.ts';
import {mergeOwnedOpportunities,directionCandidates} from '../lib/imported-opportunities.ts';
import {mergeDiscovery} from '../lib/discovery.ts';
import {groupDirectionItems,basicRating} from '../lib/direction-scoring.ts';
const id='a'.repeat(32),url='https://www.sysu.edu.cn/news/owned.htm';
const card={id,key:'imported:'+id,title:'Python科研招募',source_url:url,href:'/import?id='+id,primary_category:'科研升学',status:'finished',activity_status:'ready'};
const base={profile:null,version:null,matches:[],last_scan:null,error:null,followed_sources_count:0};
test('private cards survive the snapshot proxy without exposing arbitrary fields',()=>{
  const value=parseSnapshot({...base,imported_opportunities:[{...card,owner_id:'secret',text:'secret'}]});
  assert.deepEqual(value.imported_opportunities,[card]);
  assert.equal(JSON.stringify(value).includes('secret'),false);
});
test('private import links are strict; unsafe card urls and forged keys fail closed',()=>{
  for(const patch of [{href:'/import?id=../../secret'},{href:'https://evil.invalid'},{source_url:'file:///C:/secret'},{key:'reference:fake'},{id:'bad'},{status:'invented'}]){
    assert.throws(()=>parseSnapshot({...base,imported_opportunities:[{...card,...patch}]}));
  }
});
test('same article gets one private card and opens its saved report',()=>{
  const items=mergeOwnedOpportunities(mergeDiscovery([],[]),[card as any,card as any]);
  assert.equal(items.length,1);assert.equal(items[0].href,card.href);assert.equal(items[0].kind,'imported');
});
test('own imports are included in My Direction without follows or local word matches',()=>{
  const items=mergeOwnedOpportunities([],[card as any]);
  const snapshot=parseSnapshot({...base,profile:emptyProfile(),version:'v',imported_opportunities:[card]});
  assert.equal(directionCandidates(items,snapshot,[]).length,1);
  assert.equal(directionCandidates(items,null,[]).length,0);
});
test('My Direction retains imported cards without profile or a related match, with initial scores',()=>{
  const items=mergeOwnedOpportunities([],[card as any]);
  const snapshot=parseSnapshot({...base,imported_opportunities:[card]});
  assert.equal(directionCandidates(items,snapshot,[]).length,1);
  const grouped=groupDirectionItems(items,snapshot);
  assert.equal(grouped.complete.length+grouped.pending.length,1);
  assert.equal(basicRating(null,{title:card.title}).dimensions.filter(d=>d.score!==null).length,6);
});
