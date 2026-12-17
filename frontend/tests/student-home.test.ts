import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mainNavigation,navigationActive,readSidebarPreference,saveSidebarPreference} from '../lib/navigation.ts';
import {assessStudentVisibility} from '../lib/student-visibility.ts';
import {listHref,normalizeFilters,detailHref} from '../lib/domain.ts';

test('recommendation home is first and discovery owns list/filter links',()=>{
  assert.deepEqual(mainNavigation.map(n=>n.href),['/','/discover','/saved','/following','/assistant','/actions']);
  assert.equal(listHref({q:'遥感',category:''}),'/discover?q=%E9%81%A5%E6%84%9F');
  assert.equal(navigationActive('/profile','/'),true);
  assert.equal(navigationActive('/updates/abc','/discover'),true);
  assert.equal(navigationActive('/updates','/discover'),false);
});
test('sidebar remembers only UI preference and tolerates unavailable storage',()=>{
  const values=new Map<string,string>();
  const storage={getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>{values.set(k,v);}};
  assert.equal(readSidebarPreference(storage),false);
  saveSidebarPreference(storage,true);assert.equal(readSidebarPreference(storage),true);
  saveSidebarPreference(storage,false);assert.equal(readSidebarPreference(storage),false);
  assert.equal(values.size,1);assert.equal([...values.keys()][0],'campuspilot.sidebar.v1');
  const blocked={getItem(){throw new Error();},setItem(){throw new Error();}};
  assert.equal(readSidebarPreference(blocked),false);assert.doesNotThrow(()=>saveSidebarPreference(blocked,true));
});
test('faculty internal events and retrospective news are archived without deleting the article',()=>{
  for(const title of ['挥拍聚合力，运动促发展 —— 智能交通专任教师党支部开展党日匹克球友谊赛','我院学子荣获建模大赛一等奖','科研动态：星载激光雷达反演研究取得新进展','2026全国优秀大学生夏令营圆满落幕','中山大学“AI赋能教师教学”能力提升计划——智能体应用实战专题培训预告']){
    assert.equal(assessStudentVisibility({title}).visibility,'archive',title);
  }
});
test('student participation roles override faculty organizers; unknown stays reviewable',()=>{
  assert.notEqual(assessStudentVisibility({title:'教师党支部篮球赛招募学生志愿者'}).visibility,'archive');
  assert.notEqual(assessStudentVisibility({title:'青年教师讲座：欢迎全校同学报名'}).visibility,'archive');
  assert.equal(assessStudentVisibility({title:'青年论坛预告'}).visibility,'review');
  assert.equal(assessStudentVisibility({title:'大学生数学建模竞赛报名通知'}).visibility,'candidate');
  assert.equal(assessStudentVisibility({title:'大学生夏令营报名通知',expired:true}).visibility,'archive');
  assert.notEqual(assessStudentVisibility({title:'关于召开大学生创新创业交流大会的报名通知'}).visibility,'archive');
  assert.notEqual(assessStudentVisibility({title:'教师党支部开展主题党日活动，招募学生志愿者'}).visibility,'archive');
});
test('archive scope survives list and detail links alongside filters',()=>{
  const filters=normalizeFilters({scope:'all',category:'科研升学'});
  assert.match(listHref(filters),/scope=all/);
  assert.match(detailHref('sample',filters),/scope=all/);
});
