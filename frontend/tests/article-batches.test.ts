import {test} from 'node:test';
import assert from 'node:assert/strict';
import {articleBatch} from '../lib/article-batches.ts';

test('three-item groups cover the full list without losing or duplicating articles',()=>{
  const rows=Array.from({length:8},(_,i)=>i+1);
  const groups=[0,1,2].map(p=>articleBatch(rows,p,3));
  assert.deepEqual(groups.map(g=>g.items),[[1,2,3],[4,5,6],[7,8]]);
  assert.deepEqual(groups.flatMap(g=>g.items),rows);
  assert.equal(groups[2].start,7);assert.equal(groups[2].end,8);assert.equal(groups[2].total,8);
});
test('empty and changed lists clamp the current group to a valid page',()=>{
  const empty=articleBatch([],9,3);
  assert.deepEqual(empty.items,[]);assert.equal(empty.start,0);assert.equal(empty.end,0);
  assert.equal(articleBatch([1,2],9,3).page,0);
  assert.equal(articleBatch([1,2,3,4],-1,3).page,0);
  assert.equal(articleBatch([1,2,3,4],NaN,3).page,0);
});
test('discovery shows five per page and rejects invalid page sizes',()=>{
  assert.equal(articleBatch(Array.from({length:12}),0,5).items.length,5);
  assert.throws(()=>articleBatch([1],0,0),RangeError);
});
