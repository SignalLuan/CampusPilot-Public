import test from 'node:test';
import assert from 'node:assert/strict';
import {allowRequest,sameArticle,successfulDocument} from '../scripts/wechat-reader-policy.mjs';
const url='https://mp.weixin.qq.com/s/TestAccountArticle';
test('only exact original document and necessary static scripts can be requested',()=>{
  assert.equal(allowRequest(url,'Document','GET',url),true);
  assert.equal(allowRequest('https://res.wx.qq.com/a.js','Script','GET',url),true);
  for(const [u,t,m] of [[url+'/other','Document','GET'],['https://evil.test/x.js','Script','GET'],['http://127.0.0.1/x','Image','GET'],['https://mp.weixin.qq.com/cgi-bin/x','Fetch','GET'],['https://mmbiz.qpic.cn/photo.jpg','Image','GET'],[url,'Document','POST']])assert.equal(allowRequest(u,t,m,url),false);
});
test('redirect aliases, challenge statuses and non HTML cannot masquerade as the source',()=>{
  assert.equal(sameArticle(url+'#section',url),true);
  assert.equal(successfulDocument({url,status:200,mimeType:'text/html'},url),true);
  assert.equal(successfulDocument({url:url+'?other=1',status:200,mimeType:'text/html'},url),false);
  assert.equal(successfulDocument({url,status:403,mimeType:'text/html'},url),false);
  assert.equal(successfulDocument({url,status:200,mimeType:'application/json'},url),false);
});
