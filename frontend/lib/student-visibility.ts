export type StudentAssessment={visibility:'candidate'|'review'|'archive';reason:string};
/** Conservative display policy, independent from topical categories and personal relevance. */
export function assessStudentVisibility({title,expired=false}:{title:string;expired?:boolean}):StudentAssessment{
  if(expired)return {visibility:'archive',reason:'已知申请截止已过'};
  const studentRole=/(?:招募|招新|面向|欢迎|邀请).{0,16}(?:学生|本科生|研究生|大学生|同学|志愿者)|(?:学生|本科生|研究生|大学生|同学).{0,16}(?:报名|招募|申请|参加)|志愿者.{0,8}(?:招募|招新|报名)/.test(title);
  if(/圆满(?:落幕|结束|举办)|成功(?:举办|举行)|荣获|斩获|获奖|喜报|活动回顾|回顾[：丨|]|取得.{0,12}(?:进展|突破)/.test(title))return {visibility:'archive',reason:'活动回顾或成果报道'};
  const invitation=/报名|招募|招新|申请|预告|欢迎|邀请/.test(title);
  if(!studentRole&&!invitation&&/开展.{0,18}(?:党日|友谊赛|巡课)|召开.{0,15}(?:大会|会议)/.test(title))return {visibility:'archive',reason:'内部活动或会议报道'};
  if(!studentRole&&/教师党支部|专任教师|教职工.{0,16}(?:比赛|活动|团建)|教师.{0,20}(?:能力提升|教学竞赛|教学培训|职称|教研)/.test(title))return {visibility:'archive',reason:'教师内部工作或活动'};
  const action=/报名|招募|申请|招生|招聘|预告|通知|讲座|论坛|竞赛|大赛|工作坊|夏令营|微专业|奖学金/.test(title);
  if(!action&&/科研动态|研究成果|学院新闻|宣讲团|巡课|党支部/.test(title))return {visibility:'archive',reason:'资讯报道，未见明确参与入口'};
  if(action&&/(?:学生|本科生|研究生|大学生|同学)/.test(title))return {visibility:'candidate',reason:'标题有学生参与线索，具体条件及时效需核对'};
  return {visibility:'review',reason:'参与对象或时效仍需核对'};
}
