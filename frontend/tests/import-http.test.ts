import assert from "node:assert/strict";
import test from "node:test";
import {createImportProxy as rawImportProxy} from "../lib/import-proxy.ts";
import type {ImportFetcher} from '../lib/import-client.ts';
import {readImport, startImport, pollImport} from "../lib/import-client.ts";
import {importFixture} from "./import-fixture.ts";

const id="a".repeat(32);
// These legacy tests stub report responses; mode discovery is explicit.
const createImportProxy=(configured?:string,fetcher:ImportFetcher=fetch)=>rawImportProxy(configured,async(input,init)=>
  new URL(String(input)).pathname==='/api/v1/auth/session'?Response.json({mode:'local',user:null}):fetcher(input,init));
const localRequest = (body='{"url":"https://math.sysu.edu.cn/notice"}',headers:Record<string,string>={}) => new Request("http://127.0.0.1:3110/api/imports",{method:"POST",headers:{host:"127.0.0.1:3110",origin:"http://127.0.0.1:3110","content-type":"application/json",...headers},body});
test("proxy rejects foreign origin, nonlocal host, unsupported body and oversized streamed body without fetching", async () => {
  let called=0;
  const proxy=rawImportProxy(undefined,async()=>{called++;return Response.json(importFixture());});
  for (const request of [localRequest(undefined,{origin:"https://evil.edu"}),localRequest(undefined,{host:"evil.edu"}),localRequest(undefined,{origin:"null"}),localRequest(undefined,{"content-type":"text/plain"}),localRequest('x'.repeat(9000)),localRequest('{"url":"file:///secret"}'),localRequest('{"url":"https://math.sysu.edu.cn","extra":true}')]) assert.ok((await proxy.post(request)).status>=400);
  assert.equal(called,0);
});
test("proxy sends only bounded URL JSON to configured local backend and preserves 202 report", async () => {
  let upstream="", options:RequestInit|undefined;
  const proxy=createImportProxy("http://127.0.0.1:8110",async(input,init)=>{upstream=String(input);options=init;return Response.json(importFixture(),{status:202});});
  const response=await proxy.post(localRequest(undefined,{cookie:"private=value",authorization:"secret"}));
  assert.equal(response.status,202);
  assert.equal(upstream,"http://127.0.0.1:8110/api/v1/imports");
  assert.equal(new Headers(options?.headers).has("cookie"),false);
  assert.equal(new Headers(options?.headers).has("authorization"),false);
  assert.equal(options?.redirect,"error");
  assert.equal(options?.cache,"no-store");
  assert.deepEqual(JSON.parse(String(options?.body)),{url:"https://math.sysu.edu.cn/notice"});
  assert.equal(response.headers.get("cache-control"),"no-store");
});

test("local framework loopback aliases do not reject a matching browser Host and Origin", async()=>{
  let calls=0;
  const proxy=createImportProxy("http://127.0.0.1:8110",async()=>{calls++;return Response.json(importFixture(),{status:202});});
  for(const [internalHost,browserHost] of [["localhost:3110","127.0.0.1:3110"],["127.0.0.1:3110","localhost:3110"]]) {
    const request=new Request(`http://${internalHost}/api/imports`,{method:"POST",headers:{host:browserHost,origin:`http://${browserHost}`,"content-type":"application/json"},body:JSON.stringify({url:"https://math.sysu.edu.cn/notice"})});
    assert.equal((await proxy.post(request)).status,202);
  }
  assert.equal(calls,2);
});
test("proxy validates IDs, malformed upstream reports and safe error status without leaking body", async () => {
  let calls=0;
  const proxy=createImportProxy(undefined,async()=>{calls++;return new Response("PRIVATE PATH secret",{status:500});});
  assert.equal((await proxy.get("../private")).status,400);
  assert.equal(calls,0);
  assert.equal((await proxy.get(id)).status,502);
  assert.doesNotMatch(await (await proxy.get(id)).text(),/PRIVATE|secret/);
  const invalid=createImportProxy(undefined,async()=>Response.json({full_read_verified:true}));
  assert.equal((await invalid.get(id)).status,502);
  const notfound=createImportProxy(undefined,async()=>new Response("secret",{status:404}));
  assert.equal((await notfound.get(id)).status,404);
});

test("storage capacity refusal stays actionable without exposing backend details", async()=>{
  const proxy=createImportProxy(undefined,async()=>new Response("private storage path",{status:507}));
  const response=await proxy.post(localRequest());
  assert.equal(response.status,507);
  assert.doesNotMatch(await response.text(),/private|path/);
  await assert.rejects(()=>startImport("https://math.sysu.edu.cn/notice",undefined,async()=>proxy.post(localRequest())),/存储上限/);
});
test("browser requests same-origin proxy with same-origin credentials and validates returned report ID", async()=>{
  const paths:string[]=[];
  const fetcher=async(input:string|URL|Request,init?:RequestInit)=>{paths.push(String(input));assert.equal(init?.credentials,"same-origin");return Response.json(importFixture(),{status:202});};
  assert.equal((await startImport("https://math.sysu.edu.cn/notice",undefined,fetcher)).id,id);
  assert.equal((await readImport(id,undefined,fetcher)).id,id);
  assert.deepEqual(paths,["/api/imports",`/api/imports/${id}`]);
  await assert.rejects(()=>readImport("b".repeat(32),undefined,fetcher));
});
test("polling rereads persisted running reports until interrupted and never treats it as complete", async()=>{
  const seen:string[]=[];
  const reports=[{...importFixture(),status:"running"},{...importFixture(),status:"interrupted"}];
  let reads=0;
  await pollImport(id,report=>seen.push(report.status),{fetcher:async()=>Response.json(reports[reads++]),wait:async()=>{}});
  assert.deepEqual(seen,["running","interrupted"]);
  assert.equal(reads,2);
});
test("poll errors stop instead of substituting a finished report, and cancellation stops reads", async()=>{
  const seen:string[]=[];
  await assert.rejects(()=>pollImport(id,report=>seen.push(report.status),{fetcher:async()=>new Response("secret",{status:500}),wait:async()=>{}}),/无法读取/);
  assert.deepEqual(seen,[]);
  const controller=new AbortController();controller.abort();
  let calls=0;
  await assert.rejects(()=>pollImport(id,()=>{}, {signal:controller.signal,fetcher:async()=>{calls++;return Response.json(importFixture());}}));
  assert.equal(calls,0);
});

test("stuck running jobs stop automatic polling at the read budget and keep the last snapshots", async()=>{
  let reads=0;
  const seen:string[]=[];
  const options={maxReads:3,fetcher:async()=>{
    if(++reads>3)throw new Error("test guard after unwanted fourth read");
    return Response.json({...importFixture(),status:"running"});
  },wait:async()=>{}};
  await assert.rejects(()=>pollImport(id,report=>seen.push(report.status),options),/暂停自动刷新/);
  assert.equal(reads,3);
  assert.deepEqual(seen,["running","running","running"]);
});

test("elapsed polling budget stops rereads without turning the saved running report into a completion", async()=>{
  let clock=0,reads=0;
  const seen:string[]=[];
  const options={maxElapsedMs:10,now:()=>clock,fetcher:async()=>{
    if(++reads>1)throw new Error("test guard after expired time budget");
    return Response.json({...importFixture(),status:"running"});
  },wait:async()=>{clock=11;}};
  await assert.rejects(()=>pollImport(id,report=>seen.push(report.status),options),/暂停自动刷新/);
  assert.equal(reads,1);
  assert.deepEqual(seen,["running"]);
});
