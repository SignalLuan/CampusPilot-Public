import Link from "next/link";
import { FILTER_CATEGORIES, filterQuery, primaryCategoryLabel, type Filters } from "@/lib/domain";

export function FilterForm({filters,includeArchived=false}: {filters:Filters;includeArchived?:boolean}) {
  const active = Boolean(filters.q || filters.category);
  return <section className="filter-panel" aria-labelledby="filter-heading">
    <div className="section-heading"><h2 id="filter-heading">筛选公告</h2></div>
    <form className="filter-form" action="/discover" method="get" key={`${filterQuery(filters)}:${includeArchived}`}>
      {includeArchived&&<input type="hidden" name="scope" value="all"/>}
      <div className="filter-field keyword-field"><label htmlFor="keyword">关键词</label><div className="search-input"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" stroke="currentColor" strokeWidth="1.6"/><path d="m15.5 15.5 4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/></svg><input id="keyword" name="q" type="search" maxLength={100} defaultValue={filters.q} placeholder="搜索标题、发布单位或地点"/></div></div>
      <div className="filter-field"><label htmlFor="category">机会类别</label><select id="category" name="category" defaultValue={filters.category}><option value="">全部类别</option>{FILTER_CATEGORIES.map((category) => <option key={category} value={category}>{primaryCategoryLabel(category)}</option>)}</select></div>
      <button className="button button-primary filter-submit" type="submit">筛选</button>
    </form>
    {filters.category_note && <p className="filter-note" role="status">{filters.category_note}</p>}
    {active && <div className="active-filter-note"><span>已应用筛选条件</span><Link href={includeArchived?'/discover?scope=all':'/discover'} className="text-link">清除筛选</Link></div>}
  </section>;
}
