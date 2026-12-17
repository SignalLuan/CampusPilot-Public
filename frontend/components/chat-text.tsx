import {Fragment,type ReactNode} from 'react';

// Render a small Markdown subset as React text nodes. Never interpret model HTML.
function inline(text:string):ReactNode{
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part,i)=>
    part.startsWith('**')&&part.endsWith('**')?<strong key={i}>{part.slice(2,-2)}</strong>:
    part.startsWith('`')&&part.endsWith('`')?<code key={i}>{part.slice(1,-1)}</code>:<Fragment key={i}>{part}</Fragment>);
}
export function ChatText({text}:{text:string}){
  return <div className="chat-text">{text.split(/(```[\s\S]*?(?:```|$))/g).filter(Boolean).map((block,i)=>{
    if(block.startsWith('```')){const body=block.slice(3).replace(/```$/,'');const line=body.indexOf('\n');const language=line<0?'':body.slice(0,line).trim();return <div className="chat-code" key={i}>{language&&<div>{language}</div>}<pre><code>{line<0?body:body.slice(line+1).replace(/\n$/,'')}</code></pre></div>;}
    return <Fragment key={i}>{block.split(/\n\s*\n/).filter(s=>s.trim()).map((paragraph,j)=>{
      const lines=paragraph.trim().split('\n');
      if(lines.every(line=>/^\s*[-*]\s+/.test(line)))return <ul key={j}>{lines.map((line,k)=><li key={k}>{inline(line.replace(/^\s*[-*]\s+/,''))}</li>)}</ul>;
      if(lines.every(line=>/^\s*\d+[.)]\s+/.test(line)))return <ol key={j}>{lines.map((line,k)=><li key={k}>{inline(line.replace(/^\s*\d+[.)]\s+/,''))}</li>)}</ol>;
      return <div key={j}>{lines.map((line,k)=>/^#{1,6}\s/.test(line)?<h3 key={k}>{inline(line.replace(/^#{1,6}\s+/,''))}</h3>:<p key={k}>{inline(line)}</p>)}</div>;
    })}</Fragment>;
  })}</div>;
}
