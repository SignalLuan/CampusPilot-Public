import Link from 'next/link';

export function RecommendationSourceNotice(){
  return <div className="dashboard-empty"><h3>可以关注更多来源</h3><p>你的个人方向已保存，现有公开文章会照常匹配。关注关心的公众号或学院网站，让后台继续检查这些来源的新文章。</p><Link href="/following" className="button button-primary">选择关注来源</Link></div>;
}
