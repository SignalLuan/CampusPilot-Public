import Link from "next/link";

export default function NotFound() {
  return <main id="main" className="page-shell error-page"><div className="state-panel"><span className="eyebrow">公告未找到</span><h1>这条公告暂不可用</h1><p>链接可能不完整，或该公告尚未收录。你可以回到列表继续查阅。</p><Link className="button button-primary" href="/discover">返回公告列表</Link></div></main>;
}
