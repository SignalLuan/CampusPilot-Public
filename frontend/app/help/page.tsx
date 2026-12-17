import Link from 'next/link';
import {guideSteps} from '@/lib/user-journey';
import {GuideDemo} from '@/components/guide-demo';
export const metadata={title:'使用帮助'};
export default function HelpPage(){return <main id="main" className="page-shell help-page">
  <header className="simple-page-heading"><h1>使用帮助</h1><Link href="/" className="text-link">返回我的方向</Link></header>
  <section className="help-demo" aria-labelledby="help-demo-title"><h2 id="help-demo-title">先看功能动画，再开始使用</h2><p>选择一个功能，观看简短动画了解使用步骤。</p><GuideDemo/></section>
  <nav className="help-index" aria-label="功能帮助目录"><h2>按功能查找</h2><ol>{guideSteps.map((step,index)=><li key={step.id}><a href={`#help-${step.id}`}>{index+1}. {step.title}</a></li>)}</ol></nav>
  <div className="help-feature-list">{guideSteps.map((step,index)=><section id={`help-${step.id}`} className="help-feature" key={step.id} aria-labelledby={`help-title-${step.id}`}><h2 id={`help-title-${step.id}`}><span>{index+1}.</span> {step.title}</h2><p>{step.description}</p><Link className="text-link" href={step.href}>{step.action} →</Link></section>)}</div>
  <section className="help-common"><h2>几个常见问题</h2><details><summary>换手机或电脑，需要重新注册吗？</summary><p>不用。在同一套 CampusPilot 服务中，用原用户名和密码登录即可。登录状态需要在每台设备分别建立；个人方向、收藏和报告保存在账号下。不同网址或不同部署可能对应不同服务。</p></details><details><summary>没有推荐，先检查什么？</summary><p>确认已登录并保存了“我的方向”。填写具体目标或兴趣，例如“想参加编程比赛”。资料读取失败会单独提示；确实没有相关内容时，可以去“发现机会”主动搜索。</p></details><details><summary>关注了公众号，为什么还没看到文章？</summary><p>先查看“我的关注”中的检查进度。补读和后续更新需要后台运行；公开入口可能限制访问或漏列文章。急着查看某一篇时，可<Link href="/import">直接导入公告链接</Link>。</p></details><details><summary>AI 评分或计划可以直接当结论吗？</summary><p>请结合原公告核对报名条件和日期。资料不足的评分会标注预估；助理生成的计划要经过你确认后才创建。</p></details></section>
</main>;}
