import test from 'node:test';
import assert from 'node:assert/strict';

test('conversation history groups by Shanghai calendar days and keeps known time ranges',async()=>{
  const module=await import('../lib/conversation-history.ts').catch(()=>null);
  assert.ok(module,'conversation date grouping is implemented');
  const rows=[
    {id:'today',updated_at:'2026-12-02T16:30:00Z'},
    {id:'yesterday',updated_at:'2026-12-01T23:00:00Z'},
    {id:'week',updated_at:'2026-11-30T04:00:00Z'},
    {id:'month',updated_at:'2026-11-12T04:00:00Z'},
    {id:'old',updated_at:'2026-09-01T04:00:00Z'},
    {id:'unknown',updated_at:'unavailable'},
  ];
  assert.deepEqual(module.groupConversationHistory(rows,new Date('2026-12-03T04:00:00Z')).map(g=>({label:g.label,ids:g.items.map(r=>r.id)})),[
    {label:'今天',ids:['today']},{label:'昨天',ids:['yesterday']},{label:'7天内',ids:['week']},{label:'30天内',ids:['month']},{label:'更早',ids:['old']},{label:'时间未注明',ids:['unknown']},
  ]);
});

test('pinned conversations stay first, dates sort descending, and original order is not mutated',async()=>{
  const module=await import('../lib/conversation-history.ts').catch(()=>null);assert.ok(module);
  const rows=[{id:'early',updated_at:'2026-12-02T18:00:00Z'},{id:'pinned',updated_at:'2026-09-01T00:00:00Z',pinned:true},{id:'late',updated_at:'2026-12-03T03:00:00Z'}];
  const original=JSON.stringify(rows);
  assert.deepEqual(module.groupConversationHistory(rows,new Date('2026-12-03T04:00:00Z')).map(g=>({label:g.label,ids:g.items.map(r=>r.id)})),[{label:'置顶',ids:['pinned']},{label:'今天',ids:['late','early']}]);
  assert.equal(JSON.stringify(rows),original);
});

test('seven-day boundary and invalid dates remain explicit without empty groups',async()=>{
  const module=await import('../lib/conversation-history.ts').catch(()=>null);assert.ok(module);
  assert.deepEqual(module.groupConversationHistory([],new Date('2026-12-03T04:00:00Z')),[]);
  const groups=module.groupConversationHistory([{updated_at:'2026-11-27T04:00:00Z'},{updated_at:'2026-11-26T04:00:00Z'}],new Date('2026-12-03T04:00:00Z'));
  assert.deepEqual(groups.map(g=>g.label),['7天内','30天内']);
});
