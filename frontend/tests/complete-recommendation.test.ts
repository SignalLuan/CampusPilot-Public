import test from 'node:test';import assert from 'node:assert/strict';
import {basicRating,recommendationScore,groupDirectionItems} from '../lib/direction-scoring.ts';
import {emptyProfile} from '../lib/profile-client.ts';
test('six scores, one value and certificate utility',()=>{
 const r=basicRating(null,{title:'大学英语四、六级报名即将开始'});
 assert.ok(r.dimensions.every(d=>d.score!==null));assert.equal(r.dimensions[3].score,5);assert.ok(recommendationScore(r)!>=4);
});
test('recommendations descend by the same score shown on cards',()=>{
 const titles=['音乐讲座','大学英语四、六级报名'],items=titles.map((title,i)=>({title,key:'imported:'+i,source_url:'https://example.edu.cn/'+i}));
 const result=groupDirectionItems(items,{profile:emptyProfile(),version:'v',matches:[],last_scan:null,error:null});
 assert.equal(result.complete[0].title,titles[1]);
});
test('cancelled exams and an incidental body mention are not boosted',()=>{
 for(const title of ['大学英语四、六级考试已取消通知','本次不组织大学英语四、六级考试','大学英语四、六级报名已截止'])assert.ok(basicRating(null,{title}).dimensions[3].score!<5);
 assert.ok(basicRating(null,{title:'音乐讲座',text:'不要求大学英语四、六级'}).dimensions[3].score!<5);
});
