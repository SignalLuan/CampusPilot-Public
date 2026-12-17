import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeFilters,listHref,detailHref,filterQuery} from '../lib/domain.ts';
import {matchesFilters,mergeDiscovery} from '../lib/discovery.ts';

test('old deadline links cannot exclude or propagate a deadline filter',()=>{
  for(const status of ['open','expired','unknown','future']){
    const filters=normalizeFilters({q:'比赛',temporal_status:status,scope:'all'});
    assert.equal(Object.hasOwn(filters,'temporal_status'),false);
    assert.equal(new URLSearchParams(filterQuery(filters)).has('temporal_status'),false);
    assert.equal(listHref(filters).includes('temporal_status'),false);
    assert.equal(detailHref('sample',filters).includes('temporal_status'),false);
  }
});
test('legacy runtime filter objects cannot hide collected and imported articles',()=>{
  const item={title:'智能体开发比赛',publisher:null,primary_category:'学科竞赛',kind:'collected'};
  for(const kind of ['collected','imported','reference']){
    assert.equal(matchesFilters({...item,kind} as any,{q:'智能体',category:'学科竞赛',temporal_status:'open'} as any,undefined),true);
  }
  assert.equal(matchesFilters(item as any,{q:'不存在',category:''} as any,undefined),false);
});
