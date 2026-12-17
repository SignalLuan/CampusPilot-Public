import test from 'node:test';
import assert from 'node:assert/strict';
import {parseFacts,parseDraft,parseProject} from '../lib/actions-client.ts';
import {createActionsProxy} from '../lib/actions-proxy.ts';

test('facts preserve unknowns and reject guessed or foreign fields',()=>{
  assert.deepEqual(parseFacts({graduation_year:2027,cet4_score:425}),{graduation_year:2027,cet4_score:425});
  assert.throws(()=>parseFacts({cet4_score:true}));assert.throws(()=>parseFacts({owner_id:'other'}));
});
test('drafts and tasks require bounded local source identity and revisions',()=>{
  const value={id:'a'.repeat(32),status:'pending',revision:1,title:'Plan',notice_ids:['reference:a'],facts:{},checks:[],tasks:[{title:'Read',notes:'',due_date:null,due_kind:'unset'}],sources:[{key:'reference:a',title:'Notice',href:'/opportunities/a',fingerprint:'b'.repeat(64)}],context:{},expires_at:'2026-12-01T00:00:00Z',project_id:null};
  assert.equal(parseDraft(value).tasks.length,1);
  assert.throws(()=>parseDraft({...value,sources:[{...value.sources[0],href:'https://evil.test'}]}));
  assert.throws(()=>parseProject({id:'a'.repeat(32),title:'X',sources:[],tasks:[{id:'b'.repeat(32),title:'T',notes:'',due_date:'2026-02-31',due_kind:'personal',done:false,revision:1}]}));
});
test('confirmation proxy rejects cross-site and caller-supplied owner without fetching',async()=>{
  let calls=0;const proxy=createActionsProxy('http://127.0.0.1:8000',async()=>{calls++;throw new Error();},'http://127.0.0.1:3000');
  const url='http://127.0.0.1:3000/api/actions/drafts/'+'a'.repeat(32)+'/confirm';
  const request=(body:unknown,origin='http://127.0.0.1:3000')=>new Request(url,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(body)});
  assert.equal((await proxy(request({revision:1},'https://evil.test'),['drafts','a'.repeat(32),'confirm'])).status,403);
  assert.equal((await proxy(request({revision:1,owner_id:'other'}),['drafts','a'.repeat(32),'confirm'])).status,422);
  assert.equal(calls,0);
});
