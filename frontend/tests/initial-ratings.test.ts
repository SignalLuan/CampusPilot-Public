import assert from 'node:assert/strict';
import test from 'node:test';
import * as scoring from '../lib/direction-scoring.ts';
import {emptyProfile,uniqueMatches,type ArticleMatch} from '../lib/profile-client.ts';

test('every article has six manual estimates, including unknown types without a profile',()=>{
  assert.equal(typeof scoring.basicRating,'function');
  const result=scoring.basicRating(null,{title:'普通公告'});
  assert.deepEqual(result.dimensions.map(d=>d.score),[2,2,2,1,2,2]);
  assert.ok(result.dimensions.every(d=>d.basis==='estimate'));
  assert.equal(result.method,'estimate');assert.equal(result.status,'partial');assert.equal(result.total,null);
  assert.equal(result.eligibility.status,'unknown');assert.equal(result.advancement.status,'not_applicable');
  assert.doesNotThrow(()=>scoring.parseDirectionRating(result));
});
test('manual features use literal concepts, negative contexts and conservative type priors',()=>{
  assert.equal(typeof scoring.basicRating,'function');
  const profile={...emptyProfile(),goals:'学习Python',interests:'人工智能'};
  const local=(title:string,text='')=>scoring.basicRating(profile,{title,text}).dimensions.map(d=>d.score);
  assert.deepEqual(local('Python人工智能工作坊','实操 提交作品 一小时'),[4,4,4,1,4,4]);
  assert.deepEqual(local('讲座。不涉及Python、不含人工智能','不提供实操，不要求提交作品，并非一小时'),[2,3,2,1,4,2]);
  assert.deepEqual(local('普通公告','连续三个月 全职'),[2,2,2,1,2,2]);
});
test('explicit estimate DTOs do not claim AI evidence and AI ratings require actual quotes',()=>{
  assert.equal(typeof scoring.basicRating,'function');
  const base=scoring.basicRating(null,{title:'讲座'});
  assert.throws(()=>scoring.parseDirectionRating({...base,method:'ai'}));
  assert.throws(()=>scoring.parseDirectionRating({...base,dimensions:base.dimensions.map(d=>({...d,basis:'evidence'}))}));
  assert.throws(()=>scoring.parseDirectionRating({...base,method:'hybrid',dimensions:base.dimensions.map(d=>({...d,basis:'evidence',score:null}))}));
  assert.throws(()=>scoring.parseDirectionRating({...base,dimensions:base.dimensions.map(d=>({...d,score:0}))}));
  const quoted={...base,method:'ai',dimensions:base.dimensions.map((d,i)=>({...d,basis:undefined,score:i===0?5:null,evidence:i===0?[{location:'title',excerpt:'实际公告标题'}]:[]}))};
  const ai=scoring.parseDirectionRating(quoted);
  const merged=scoring.basicRating(null,{title:'讲座'},ai);
  assert.equal(merged.method,'hybrid');assert.equal(merged.dimensions[0].score,5);assert.equal(merged.dimensions[0].basis,'evidence');
  assert.ok(scoring.ratingQuality(ai)>scoring.ratingQuality(base));
  assert.equal(merged.total,null);assert.equal(merged.status,'partial');
  assert.throws(()=>scoring.parseDirectionRating({...quoted,dimensions:quoted.dimensions.map(d=>({...d,evidence:[{location:'title',excerpt:'  '}]}))}));
});

test('local concept matching respects ASCII boundaries and title type wins over body',()=>{
  const profile={...emptyProfile(),goals:'AI',interests:'C++'};
  assert.deepEqual(scoring.basicRating(profile,{title:'MAIL教程 工作坊',text:'篮球比赛'}).dimensions.map(d=>d.score),[2,4,3,1,3,2]);
  assert.deepEqual(scoring.basicRating(profile,{title:'AI与C++课程',text:'练习 一对一指导 成果展示 半天'}).dimensions.map(d=>d.score),[4,4,4,1,4,4]);
  assert.deepEqual(scoring.basicRating(profile,{title:'讲座：AI我不感兴趣、C++不喜欢'}).dimensions.map(d=>d.score),[2,3,2,1,4,2]);
});
test('Unicode content limits and negation windows count characters consistently with the backend',()=>{
  assert.deepEqual(scoring.basicRating(null,{title:'😀'.repeat(260)+'Python工作坊'}).dimensions.map(d=>d.score),[3,4,3,1,3,3]);
  assert.deepEqual(scoring.basicRating(null,{title:'公告',text:'😀'.repeat(3000)+'Python训练营'}).dimensions.map(d=>d.score),[3,4,3,1,3,3]);
  const profile={...emptyProfile(),goals:'Python'};
  assert.equal(scoring.basicRating(profile,{title:'不涉及'+'😀'.repeat(12)+'Python'}).dimensions[0].score,2);
});
test('postfix negation does not invent hands-on growth, outputs or a short commitment',()=>{
  for(const text of ['导师反馈不提供，提交作品不要求。','导师反馈未提供，提交作品未要求。','导师反馈均不提供，提交作品都不要求。','导师反馈：不提供，提交作品（不要求）。'])assert.deepEqual(scoring.basicRating(null,{title:'普通公告',text}).dimensions.map(d=>d.score),[2,2,2,1,2,2]);
  assert.deepEqual(scoring.basicRating(null,{title:'普通公告',text:'导师反馈。其他不提供。提交作品\n其他不要求。'}).dimensions.map(d=>d.score),[2,4,4,1,2,2]);
});
test('server estimates and complete grounded AI remain authoritative while unknown AI dimensions get filled',()=>{
  const server=scoring.basicRating(null,{title:'工作坊',text:'连续三个月 提交作品'});
  assert.equal(scoring.basicRating(null,{title:'讲座'},server),server);
  const ai=scoring.parseDirectionRating({...server,method:'ai',status:'complete',total:80,coverage:100,range:{min:80,max:80},dimensions:server.dimensions.map(d=>({...d,score:4,basis:'evidence',evidence:[{location:'body',excerpt:'实际原文'}]})),eligibility:{status:'eligible',reason:'符合已知条件',evidence:[{location:'body',excerpt:'实际条件'}]}});
  assert.equal(scoring.basicRating(null,{title:'普通公告'},ai),ai);
  const budget=scoring.parseDirectionRating({...ai,status:'budget',total:null,dimensions:ai.dimensions.map((d,i)=>i?{...d,score:null,basis:undefined,evidence:[]}:d)});
  const merged=scoring.basicRating(null,{title:'讲座'},budget);
  assert.equal(merged.ai_status,'budget');assert.equal(merged.status,'partial');assert.equal(merged.total,null);
  assert.deepEqual(merged.dimensions.map(d=>d.score),[4,3,2,1,4,3]);
});
test('canonical aliases prioritize real AI dimensions over six estimates and preserve exclusions',()=>{
  const estimate=scoring.basicRating(null,{title:'讲座'});
  const evidence=scoring.parseDirectionRating({...estimate,method:'ai',coverage:25,dimensions:estimate.dimensions.map((d,i)=>({...d,basis:undefined,score:i===0?5:null,evidence:i===0?[{location:'body',excerpt:'原文'}]:[]}))});
  const base:ArticleMatch={key:'estimate',title:'讲座',primary_category:'unknown',url:'https://example.edu.cn/a',href:'/updates/a',fingerprint:'f',status:'related',reasons:[],excluded:[],unrecognized:[],rating:estimate};
  assert.equal(uniqueMatches([base,{...base,key:'ai',rating:evidence}])[0].key,'ai');
  assert.equal(uniqueMatches([{...base,key:'ai',rating:evidence},base])[0].key,'ai');
  assert.equal(uniqueMatches([base,{...base,key:'ai',rating:evidence},{...base,key:'excluded',status:'excluded'}])[0].key,'excluded');
});
