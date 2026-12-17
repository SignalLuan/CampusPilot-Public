"use client";
import {useEffect,useState} from "react";
import {pollImport} from "@/lib/import-client";
import type {ImportReport} from "@/lib/import-report";
import {ActivityReport} from "./activity-report";

export function ReportReader({initial}:{initial:ImportReport}){
  const [report,setReport]=useState(initial),[error,setError]=useState<string|null>(null);
  useEffect(()=>{
    setReport(initial);
    if(!['queued','running'].includes(initial.status))return;
    const controller=new AbortController();
    pollImport(initial.id,setReport,{signal:controller.signal}).catch(()=>{if(!controller.signal.aborted)setError('暂未取得最新状态，请刷新回读已保存的报告。');});
    return()=>controller.abort();
  },[initial]);
  return <>{error&&<p role="status" className="collection-warning">{error}</p>}<ActivityReport report={report}/></>;
}
