"use client";

export default function ErrorPage({reset}: {reset:()=>void}) {
  return <main id="main" className="page-shell error-page"><div className="state-panel" role="alert"><h1>页面暂时无法显示</h1><p>请重新加载后再试。</p><button className="button button-primary" onClick={reset}>重新加载</button></div></main>;
}
