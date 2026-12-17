import test from 'node:test';
import assert from 'node:assert/strict';
import {directionCandidates} from '../lib/imported-opportunities.ts';
import {emptyProfile,type ProfileSnapshot} from '../lib/profile-client.ts';
import type {DiscoveryItem} from '../lib/discovery.ts';

const item={key:'collected:one',kind:'collected',source_url:'https://example.edu.cn/one'} as DiscoveryItem;
function snapshot(status:'related'|'undetermined'|'excluded',ineligible=false):ProfileSnapshot{
  return {profile:emptyProfile(),version:'v',last_scan:null,error:null,followed_sources_count:0,
    matches:[{key:item.key,url:item.source_url,status,...(ineligible?{rating:{eligibility:{status:'ineligible'}}}:{})} as any]};
}
test('a genuine public match is recommended without follows and despite old deadline metadata',()=>{
  assert.deepEqual(directionCandidates([item],snapshot('related'),[item.source_url]),[item]);
});
test('wider corpus still requires a real positive match and preserves exclusions and eligibility',()=>{
  for(const status of ['undetermined','excluded'] as const)assert.deepEqual(directionCandidates([item],snapshot(status),[]),[]);
  assert.deepEqual(directionCandidates([item],snapshot('related',true),[]),[]);
  assert.deepEqual(directionCandidates([item],null,[]),[]);
});
