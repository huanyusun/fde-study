"""Small local review UI; confirmation is a distinct human request."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from http.cookies import SimpleCookie
import json,secrets,threading
from .actions import ActionError
from .interaction import error_message
PAGE=r'''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>标准会员运营 Agent</title><style>body{font:16px system-ui;max-width:980px;margin:0 auto;padding:16px 24px 0;color:#17304b;background:#f5f7fa}header h1{font-size:22px;margin:8px 0 4px}header p{margin:0 0 4px}#log{padding-bottom:260px}.turn{margin:18px 0}.user{margin:0 0 10px auto;max-width:80%;width:fit-content;background:#215ed2;color:white;padding:10px 14px;border-radius:14px 14px 4px 14px;white-space:pre-wrap;overflow-wrap:anywhere}.agent{background:white;padding:14px 18px;border-radius:14px 14px 14px 4px;margin:8px 0;overflow-wrap:anywhere}.agent>details{margin-top:8px;font-size:14px}.agent>details>summary{cursor:pointer;color:#586b80}.meta{display:block;margin-top:6px}.card{border:2px solid #dd9b31;border-radius:10px;padding:12px;margin:10px 0;overflow-wrap:anywhere;word-break:break-word}.card.done{border-color:#9fb3c8;background:#f7f9fb}.card details{margin:8px 0;padding:6px 10px;background:#fff;border-left:4px solid #9fb3c8}.card summary{cursor:pointer;font-weight:bold}#composer{position:fixed;left:0;right:0;bottom:0;background:#f5f7fa;border-top:1px solid #d5dde6;padding:8px 0 12px}#composer>div{max-width:980px;margin:0 auto;padding:0 24px;box-sizing:border-box}#composer p{margin:4px 0}.bar{display:flex;align-items:center;gap:4px}.bar #status{flex:1;color:#586b80;font-size:14px}textarea{width:100%;height:72px;box-sizing:border-box;border-radius:10px;padding:8px}button{padding:10px 18px;margin:8px;border:0;border-radius:8px;background:#215ed2;color:white}pre{white-space:pre-wrap;background:#f7f9fb;padding:12px;border-radius:8px}pre{overflow-wrap:anywhere}small{color:#586b80}</style><header><h1>标准会员运营 Agent</h1><p>松果生活 · 独立虚构样例 · 业务参考日期：2026-09-01</p><small>分析默认只读。动作模式仅操作本地样例标签系统；需要逐项明确确认。</small></header><main id="log" aria-live="polite"></main><footer id="composer"><div><p><label><input id="actions" type="checkbox">样例标签动作模式</label></p><textarea id="text">找出 2026 年 8 月相较 7 月消费下降至少 20% 的老会员，比较前后消费，给出召回建议并说明依据。</textarea><div class="bar"><span id="status"></span><button id="new">新会话</button><button id="send">发送</button></div></div></footer><script>
let session=null,confirmation=null,lastAction=null;const el=id=>document.getElementById(id);
async function call(path,data){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-FDE-Client':'local-ui'},body:JSON.stringify(data)});let v=await r.json();if(!r.ok)throw Error(v.message||v.error);return v}
function node(tag,text,style){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(style)n.style.cssText=style;return n}
function group(title,rows,style){const g=node('div',undefined,'margin:8px 0;padding:6px 10px;background:#fff;border-left:4px solid #9fb3c8;'+(style||''));g.append(node('strong',title));for(const r of rows)g.append(node('div',r));return g}
function rows(v){const text=x=>x!==null&&typeof x==='object'?JSON.stringify(x):String(x);if(Array.isArray(v))return v.length?v.map(text):['（无）'];if(v&&typeof v==='object')return Object.entries(v).map(([k,x])=>k+'：'+text(x));return [text(v)]}
function brief(v){if(Array.isArray(v)&&v.length>5)return '共 '+v.length+' 个：'+v.slice(0,5).map(x=>typeof x==='object'?JSON.stringify(x):String(x)).join('、')+' 等';return v}
function paramsBox(p){const d=node('details'),s=node('summary','参数（点开查看）');d.append(s);const b={};for(const [k,v] of Object.entries(p||{}))b[k]=brief(v);for(const r of rows(p&&typeof p==='object'&&!Array.isArray(p)?b:p))d.append(node('div',r));return d}
function actionDraft(c){const summary=[],out=[],notable=[],isGroup=v=>v!==null&&typeof v==='object';
 out.push(node('div','动作：'+(c.action_name||c.action)+'；确认人角色：'+(c.confirmer_role_name||c.confirmer_role||'发起人本人')));
 for(const [k,v] of Object.entries(c.diff||{})){if(/排除|例外|超出|风险/.test(k))notable.push(...rows(v).map(r=>k+'：'+r));else if(isGroup(v))out.push(group(k,rows(v)));else summary.push(k+'：'+v)}
 for(const x of c.excluded||[])notable.push(x&&typeof x==='object'?(x.member_id||'')+'：'+(x.reason||JSON.stringify(x)):String(x));
 if(c.excluded_hidden)notable.push('另有 '+c.excluded_hidden+' 位不在你的权限范围内，已记录，这里不显示');
 if(c.params_hidden)notable.push('本批另有 '+c.params_hidden+' 位不在你的权限范围内，这里不显示');
 if(summary.length)out.splice(1,0,group('概要',summary));
 if(notable.length)out.push(group('例外与排除',notable,'border-left-color:#c0392b;background:#fdf1ef;'));
 out.push(paramsBox(c.params));out.push(node('div',c.message));return out}

const CH={sms:'短信',telephone:'电话',phone:'电话',wechat:'企业微信',email:'邮件'};
const METRIC={net_sales_cents:['近 12 个月净消费',v=>(v/100).toLocaleString('zh-CN')+' 元'],order_count:['订单数',v=>v+' 笔']};
const OP={gte:'不少于',gt:'多于',lte:'不超过',lt:'少于',eq:'等于'};
const SHOW=10,FLOW_KEY='fde-page-flow';
const NOREC={program_blocked:'程序不允许',facts_pending:'事实待核',no_applicable_knowledge:'没有适用的业务知识',evidence_missing:'缺少证据',not_requested:'本轮没有要求给建议'};
let turnInput=null,turnBox=null,pendingCard=null,agentBox=null;
function claim(id,n){const old=document.getElementById(id);if(old&&old!==n)old.removeAttribute('id');n.id=id;return n}
function cohortOf(v){return (v.observations||[]).filter(o=>o.name==='member_cohort'&&o.result&&o.result.member_ids).at(-1)}
function conditions(a,res){const c=[];a=a||{};
 if(a.reference_date)c.push('参考日 '+a.reference_date);
 if(a.tiers?.length)c.push('会员等级 '+a.tiers.join('、'));
 for(const f of a.metric_filters||[]){const m=METRIC[f.metric];c.push(m?m[0]+' '+(OP[f.op]||f.op)+' '+m[1](f.value):f.metric+' '+f.op+' '+f.value)}
 if(a.dormant_days)c.push('最近一次有效购买距参考日满 '+a.dormant_days+' 天');
 if(a.active_within_days)c.push('最近一次有效购买距参考日不足 '+a.active_within_days+' 天');
 const ch=a.channel||res?.channel;c.push('联系渠道 '+(ch?(CH[ch]||ch):'没有指定'));
 if(a.store_ids?.length)c.push('门店 '+a.store_ids.join('、'));
 return c}
function memberLine(m){const parts=['会员 '+m.member_id];for(const [k,x] of Object.entries(m.metric_values||{})){const d=METRIC[k];parts.push(d?d[0]+' '+d[1](x):k+' '+x)}
 if(m.last_effective_purchase)parts.push('最近一次有效购买 '+m.last_effective_purchase+(m.dormant_days!=null?'（'+m.dormant_days+' 天前）':''));else if(m.dormant_days===null||m.last_effective_purchase===null)parts.push('最近一次有效购买：没有权限查看');
 return parts.join('；')}
function prose(r){const s=r.summary||'',head=(r.action_lines||[]).join('\n');let t=head&&s.startsWith(head)?s.slice(head.length):s;const i=t.indexOf('本轮按');if(i>=0)t=t.slice(0,i);return t.trim()}
function human(v,box,resumed,note){const r=v.result||{};const o=resumed?null:cohortOf(v);const words=note||box;
 if(r.task_scope?.statement)words.append(node('p','本轮理解：'+r.task_scope.statement,'color:#586b80'));
 const said=prose(r);if(said)words.append(node('p',said));
 if(o){const res=o.result,ids=res.member_ids||[],members=res.members||[],byId=Object.fromEntries(members.map(m=>[m.member_id,m]));
  const total=res.page?.total??ids.length;
  box.append(node('p','名单：共 '+total+' 人'+(res.page&&res.page.complete===false?'（还没取全）':'')+'。条件：'+conditions(o.args,res).join('；')+'。','font-weight:bold'));
  const aside=[];if(res.unknown_members?.length)aside.push(res.unknown_members.length+' 人信息不全，待核，没有列入');if(res.blocked_members?.length)aside.push(res.blocked_members.length+' 人有联系限制，没有列入');
  if(res.operational_excluded_count)aside.push(res.operational_excluded_count+' 人被运营核验排除');if((res.excluded_member_ids||[]).length)aside.push('排除：'+res.excluded_member_ids.slice(0,SHOW).join('、')+(res.excluded_member_ids.length>SHOW?' 等':''));
  if(aside.length)box.append(node('p','另外：'+aside.join('；')+'。'));
  const list=node('ol',undefined,'margin:4px 0;padding-left:20px');for(const id of ids.slice(0,SHOW))list.append(node('li',memberLine(byId[id]||{member_id:id})));box.append(list);
  if(ids.length>SHOW){const d=node('details'),s=node('summary','展开全部 '+ids.length+' 人');d.append(s);const all=node('ol',undefined,'padding-left:20px');for(const id of ids)all.append(node('li',memberLine(byId[id]||{member_id:id})));d.append(all);box.append(d)}}
 else if(!said&&r.summary&&!(r.action_lines||[]).length)box.append(node('p',r.summary));
 for(const rec of r.recommendations||[])words.append(node('p','会员 '+rec.member_id+'：'+rec.suggestion));
 const no=r.non_recommendations||[];if(no.length){const l=node('ul',undefined,'margin:4px 0;padding-left:20px');for(const x of no.slice(0,SHOW))l.append(node('li','会员 '+x.member_id+'：不建议（'+(NOREC[x.reason_code]||x.reason_code)+'）'+(x.explanation?'，'+x.explanation:'')));words.append(node('p','不给建议的会员：共 '+no.length+' 人','font-weight:bold'),l);
  if(no.length>SHOW){const d=node('details');d.append(node('summary','展开全部 '+no.length+' 人'));const all=node('ul',undefined,'padding-left:20px');for(const x of no)all.append(node('li','会员 '+x.member_id+'：不建议（'+(NOREC[x.reason_code]||x.reason_code)+'）'+(x.explanation?'，'+x.explanation:'')));d.append(all);words.append(d)}}
 if(r.limitations?.length)words.append(node('p','适用限制：'+r.limitations.join('；')))}
function toolLines(v){const out=[];for(const o of v.observations||[]){const x=o.result||{};out.push(o.name+'：'+(x.status||x.draft_status||'—')+(x.code?'（'+x.code+'）':'')+(x.evidence_id||x.draft_id?'　证据 '+(x.evidence_id||x.draft_id):''))}return out}
function newTurn(text){const s=node('section');s.className='turn';if(text){const u=node('div',text);u.className='user';s.append(u)}el('log').append(s);turnBox=s;return s}
function saveFlow(){try{let h=el('log').innerHTML;while(h.length>1500000&&el('log').children.length>1){el('log').firstElementChild.remove();h=el('log').innerHTML}
 sessionStorage.setItem(FLOW_KEY,JSON.stringify({session,html:h}))}catch(e){}}
function card(c){const box=node('div');box.className='card';const d=claim('draft',node('div'));box.append(d);
 const yes=claim('yes',node('button','确认并执行')),no=claim('no',node('button','拒绝'));
 const why=claim('reject-reason',node('input'));why.maxLength=200;why.placeholder='拒绝理由（选填，只写进动作日志）';why.style.cssText='width:100%;box-sizing:border-box';
 const p=node('p');p.append(why);box.append(yes,no,p);
 for(const [b,approved] of [[yes,true],[no,false]])b.onclick=()=>{pendingCard=box;busy(()=>call('/api/resume',{session_id:session,draft_hash:confirmation.draft_hash,params_sha256:confirmation.params_sha256,approved,...(approved||!why.value?{}:{reason:why.value})}))};
 return claim('approval',box)}
function showConfirmation(){const c=confirmation;
 if(!c){return}
 let box=pendingCard&&pendingCard.isConnected&&!pendingCard.classList.contains('done')?pendingCard:null;
 if(!box){box=card(c);(agentBox||turnBox||newTurn()).append(box);pendingCard=box}else{claim('approval',box);for(const [id,sel] of [['draft','div'],['yes','button'],['no','button'],['reject-reason','input']]){const n=box.querySelectorAll(sel)[id==='no'?1:0];if(n)claim(id,n)}}
 const d=el('draft');
 if(c.kind==='action_confirmation'){d.replaceChildren(...actionDraft(c));el('yes').hidden=el('no').hidden=el('reject-reason').hidden=c.can_confirm===false;if(c.can_confirm===false)d.append(node('div','等确认人确认：请在上方换确认人的账号登录。'))}
 else{d.textContent='会员 '+c.payload.member_id+'；添加标签 '+c.payload.tag+'。确认后调用本地样例标签系统。'}}
function settle(v,lines){const box=pendingCard;if(!box||box.classList.contains('done'))return;box.classList.add('done');
 for(const b of box.querySelectorAll('button,input'))b.remove();for(const n of box.querySelectorAll('[id]'))n.removeAttribute('id');
 const state=v.page_status||v.status;box.append(node('p',(state==='rejected'?'已拒绝，没有执行。':'已确认。')+(lines.length?'\n'+lines.join('\n'):''),'white-space:pre-wrap;font-weight:bold;margin:8px 0 0'));pendingCard=null}
async function recheck(){if(!session)return el('new').click();const v=await call('/api/confirmation',{session_id:session});if(!v.pending)return el('new').click();
 confirmation=v.confirmation||null;showConfirmation();if(!v.confirmation&&pendingCard){for(const b of pendingCard.querySelectorAll('button,input'))b.hidden=true;el('draft').textContent=v.message}}
function display(v){
 session=v.session_id||session;
 const turn=turnInput||!turnBox?newTurn(turnInput?.text):turnBox;const agent=node('div');agent.className='agent';turn.append(agent);agentBox=agent;
 const result=claim('action-result',node('pre',undefined,'padding:8px 12px;background:#fff;border-left:4px solid #2e7d5b'));const answer=claim('answer',node('div'));agent.append(result,answer);
 const dates=claim('dates',node('div'));dates.hidden=!(v.time_options?.length);dates.append(node('p','确认比较时段（不含结束日）：'));const db=claim('date-buttons',node('div'));dates.append(db);agent.append(dates);
 for(const option of v.time_options||[]){const b=document.createElement('button');b.textContent=option.label;b.onclick=()=>busy(()=>call('/api/select-time',{session_id:session,option_id:option.id,options_token:v.time_options_token,action_mode:el('actions').checked}));db.append(b);}
 const labels={completed:'已完成',clarification:'需要补充条件',refused:'当前操作不允许',incomplete:'尚未完成',applied_incomplete:'动作已执行，分析尚未完成',awaiting_approval:'等待你确认',applied:'标签已生效',unknown:'执行结果待核对',undone:'标签动作已撤销',rejected:'已拒绝执行',partial:'部分成功，没有成功的部分不会自动补',failed:'动作没有成功'};
 const executed=(v.observations||[]).filter(o=>o.name==='tag_execution').at(-1)?.result;
 const actual=executed?.result||(!v.session_id&&v.result?.action_id?v.result:null);
 const state=v.page_status||v.status;el('status').textContent=actual?(labels[actual.status]||actual.status):(labels[state]||state||'已完成');
 const r=v.result||{};let lines=[];
 if(actual){lines.push((labels[actual.status]||actual.status)+'；会员 '+actual.payload.member_id+'；标签 '+actual.payload.tag);lines.push('当前标签：'+(actual.label_active?'存在':'不存在')+'；版本 '+actual.label_version);}
 else if(executed){lines.push(labels[executed.status]||executed.status);}
 const done=r.action_lines||[],head=done.join('\n');result.hidden=!done.length||!!(pendingCard&&!v.confirmation&&agent.previousElementSibling);result.textContent=done.length?'动作结果\n'+head:'';
 const said=done.length&&r.summary?.startsWith(head)?r.summary.slice(head.length).trim():r.summary;
 if(said)lines.push(said);
 for(const rec of r.recommendations||[])lines.push('会员 '+rec.member_id+'：'+rec.suggestion+'\n依据：'+(rec.rationale||rec.evidence_ids?.join('、')||'见工具依据与运行记录'));
 if(r.limitations?.length)lines.push('适用限制：\n'+r.limitations.join('\n'));
 if(r.evidence_ids?.length)lines.push('依据编号：'+r.evidence_ids.join('、'));
 const resumed=!!(pendingCard&&!v.confirmation&&agent.previousElementSibling);if(pendingCard&&!v.confirmation)settle(v,done);
 const actionTurn=done.length>0||!!v.confirmation,note=actionTurn?node('div'):null;human(v,answer,resumed,note);const hasNote=!!(note&&note.childNodes.length);if(actual||executed)answer.prepend(node('p',lines.slice(0,actual?2:1).join('\n'),'white-space:pre-wrap'));if(!answer.childNodes.length&&!done.length&&!v.confirmation)answer.append(node('p','（这一轮没有文字回答）'));
 confirmation=v.confirmation;showConfirmation();
 lastAction=executed?.status==='applied'?executed.id:null;if(lastAction){const u=claim('undo',node('button','撤销刚才的标签动作'));u.onclick=()=>busy(()=>call('/api/undo',{session_id:session,action_id:lastAction}));agent.append(u)}
 if(hasNote){const said=node('details');said.className='said';said.append(node('summary','Agent 的说明'),...note.childNodes);agent.append(said)}
 const fold=node('details');fold.append(node('summary','工具调用与运行记录'));const ev=claim('evidence',node('pre'));fold.append(ev);agent.append(fold);
 ev.textContent=['工具调用：',...(toolLines(v).length?toolLines(v):['（这一轮没有调用工具）']),'','请求标识：'+(v.request_id||'（产品还没有返回）'),'trace_id：'+(v.trace_id||'—'),'会话：'+(v.session_id||session||'—'),'','原始回答文本：',lines.join('\n\n'),'','运行记录（JSON）：',JSON.stringify(v,null,2)].join('\n');
 const meta=node('small','请求 '+(v.request_id||v.trace_id||'—')+(v.request_id&&v.trace_id?'　trace '+v.trace_id:'')+'　会话 '+(v.session_id||session||'—')+(v.confirmation?.draft_id?'　草案 '+v.confirmation.draft_id:''));meta.className='meta';agent.append(meta);
 if(resumed&&!hasNote&&!answer.childNodes.length&&!(v.time_options?.length)&&!lastAction&&!v.confirmation){const prev=agent.previousElementSibling,pf=prev&&prev.querySelector(':scope>details:not(.said)');
  if(pf){const sec=node('div',undefined,'margin-top:8px;border-top:1px dashed #9fb3c8;padding-top:6px');sec.append(node('strong','第 2 条：确认执行'),ev);pf.append(sec);result.hidden=answer.hidden=true;prev.append(result,answer);
   const pm=prev.querySelector(':scope>small.meta');if(pm)pm.textContent+='　确认执行 '+(v.request_id||v.trace_id||'—');agent.remove();agentBox=prev}}
 turnInput=null;saveFlow();window.scrollTo(0,document.body.scrollHeight);
}
async function busy(fn){for(let b of document.querySelectorAll('button'))b.disabled=true;el('status').textContent='正在运行…';try{display(await fn())}catch(e){el('status').textContent=e.message;turnInput=null}finally{for(let b of document.querySelectorAll('button'))b.disabled=false}}
el('send').onclick=()=>{const text=el('text').value;if(!text.trim())return;turnInput={kind:'输入',text};el('text').value='';busy(async()=>{try{return await call('/api/run',{text,session_id:session,action_mode:el('actions').checked})}catch(e){el('text').value=text;throw e}})};el('new').onclick=()=>{session=null;confirmation=null;lastAction=null;pendingCard=null;turnBox=null;el('log').replaceChildren();el('status').textContent='新会话';try{sessionStorage.removeItem(FLOW_KEY)}catch(e){}};(()=>{const lg=el('login');if(lg)document.querySelector('header').append(lg)})();(()=>{let saved=null;try{saved=JSON.parse(sessionStorage.getItem(FLOW_KEY)||'null')}catch(e){}if(!saved||!saved.html)return;el('log').innerHTML=saved.html;session=saved.session||null;turnBox=el('log').lastElementChild;const open=[...el('log').querySelectorAll('.card:not(.done)')].at(-1);for(const b of el('log').querySelectorAll('button,input'))b.remove();for(const n of el('log').querySelectorAll('[id]'))n.removeAttribute('id');if(open&&session){pendingCard=open;call('/api/confirmation',{session_id:session}).then(v=>{if(v.pending&&v.confirmation){open.replaceChildren();const fresh=card(v.confirmation);open.replaceWith(fresh);pendingCard=fresh;confirmation=v.confirmation;showConfirmation()}else{open.classList.add('done');open.append(node('p','刷新后这份草案已不在等待确认。'));pendingCard=null}}).catch(()=>{})}window.scrollTo(0,document.body.scrollHeight)})();</script></html>'''

ACCOUNT_UI='''<p id="login">以测试账号登录：<select id="account"></select><button id="signin">登录</button> <small id="who"></small></p><script>
(async()=>{const r=await fetch('/api/accounts');const v=await r.json();for(const a of v.accounts){const o=document.createElement('option');o.value=a.account_id;o.textContent=a.account_id+'（'+a.role_name+'）';document.getElementById('account').append(o);}})();
document.getElementById('signin').onclick=async()=>{const id=document.getElementById('account').value;const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-FDE-Client':'local-ui'},body:JSON.stringify({account_id:id})});const v=await r.json();document.getElementById('who').textContent=r.ok?'当前账号：'+v.account_id:(v.message||v.error);if(r.ok&&confirmation?.kind==='action_confirmation')recheck().catch(e=>{document.getElementById('status').textContent=e.message});else document.getElementById('new').click();};
</script>'''

SSO_UI='''<p id="sso">青禾统一认证：<a id="sso-signin" href="/auth/start">用青禾账号登录</a> <small id="sso-who"></small></p><script>
(async()=>{const r=await fetch('/api/me');if(r.ok){const v=await r.json();document.getElementById('sso-who').textContent='当前：'+v.employee_no+'（'+v.position+'）';}})();
</script>'''
LOGIN_ERRORS={'TEST_LOGIN_DISABLED':'生产配置下测试账号登录已关闭，请用青禾账号登录。','POSITION_UNMAPPED':'你的岗位没有对应的助手角色，不能登录。请联系项目组。',
              'CREDENTIAL_EXPIRED':'登录凭证已过期，请重新登录。','CREDENTIAL_SIGNATURE_INVALID':'登录凭证签名不对，不能登录。','CREDENTIAL_REVOKED':'登录凭证已被收回，不能登录。',
              'STATE_MISMATCH':'登录请求已失效，请从助手页面重新登录。','CODE_INVALID':'授权码无效或已用过，请重新登录。','SSO_UNAVAILABLE':'连不上统一认证服务，请稍后再试。',
              'CREDENTIAL_ORG_UNKNOWN':'凭证里的门店或大区不在现有门店表里，不能登录。'}
SSO_SIGN_IN_FIRST='请先用青禾账号登录，再提问。'   # W09: with production: true the test-account login is off, so the W06 wording (测试账号) would point nowhere
PAGE_MESSAGES={'SIGNED_IDENTITY_UNKNOWN':'这份草案的发起人登录信息已失效（服务重启过）。请发起人用青禾账号重新登录一次，再确认；草案保留，没有执行。',
               'CREDENTIAL_REVOKED':'发起人的青禾账号已被收回，这份草案不能执行。需要的话由在岗的同事重新提出。',
               'CREDENTIAL_EXPIRED':'发起人的登录凭证已过期。请发起人用青禾账号重新登录一次，再确认；草案保留，没有执行。',
               'REVOCATION_CHECK_UNAVAILABLE':'现在查不了账号是否已被收回（连不上青禾统一认证），动作没有执行，请稍后再试。','CONFIRMER_ROLE_REQUIRED':'当前账号不是这个动作的确认人，没有执行，草案继续等待确认。请换确认人的账号登录后再确认。',
 'REJECT_REASON_INVALID':'拒绝理由最多 200 字，草案还在等待确认。','REJECT_REASON_RESIDUAL':'拒绝理由里有不能写进日志的会员信息，请改写后再拒绝，草案还在等待确认。'}

def make_server(agent,port=0,actions=False,deploy=None,root=None):
    # W06: a local login issues an HttpOnly session cookie on the server side; the account behind every request
    # comes from that cookie, never from the request body. Agents without an account table keep the W05 page.
    accounts=agent.accounts_public() if hasattr(agent,'accounts_public') else None
    signed={};signed_lock=threading.Lock()
    # W09: customer/w09/deploy.yaml. production: true turns the W06 test-account login off; sso: sign-in through Qinghe's sign-on.
    from .business import ROOT as ENGINE
    from .w09.login import load_deploy,load_mapping,SignOn,LoginError
    ROOT=root or ENGINE
    deploy=deploy if deploy is not None else load_deploy(ROOT) if accounts is not None else {'production':False}
    production=deploy.get('production') is True
    signon=SignOn(ROOT,deploy) if accounts is not None and deploy.get('sso') else None
    if production and signon is None:raise LoginError('SSO_REQUIRED_IN_PRODUCTION')
    if signon is not None:agent.member_service.directory.revocation_check=signon.revoked.get   # the same 30 s cache as every request
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def send(self,status,value,html=False):
            data=(value if html else json.dumps(value,ensure_ascii=False)).encode();self.send_response(status);self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
        def account(self):
            cookie=SimpleCookie(self.headers.get('Cookie',''))
            token=cookie['fde_w06_login'].value if 'fde_w06_login' in cookie else None
            with signed_lock:who=signed.get(token)
            if isinstance(who,dict) and signon is not None and not signon.still_valid(who):   # expired or taken back: sign in again
                with signed_lock:signed.pop(token,None)
                return None
            return who
        def local_host(self):
            host=self.headers.get('Host','')
            return host if host in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'] else None
        def redirect(self,where,cookies=()):
            self.send_response(302);self.send_header('Location',where);self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0')
            for c in cookies:self.send_header('Set-Cookie',c)
            self.end_headers()
        def sign_in(self,identity):
            token=secrets.token_urlsafe(24)
            with signed_lock:signed[token]=identity
            return 'fde_w06_login='+token+'; HttpOnly; SameSite=Strict; Path=/'
        def sso(self,path):
            host=self.local_host()
            if signon is None or host is None:return self.send(404,{'error':'NOT_FOUND'})
            if path=='/auth/start':
                state=signon.new_state()
                return self.redirect(signon.authorize_url('http://'+host+'/auth/callback',state),['fde_sso_state='+state+'; HttpOnly; SameSite=Lax; Path=/auth; Max-Age=300'])
            import html
            q={k:v[0] for k,v in parse_qs(urlsplit(self.path).query).items()};cookie=SimpleCookie(self.headers.get('Cookie',''))
            expected=cookie['fde_sso_state'].value if 'fde_sso_state' in cookie else None
            try:
                if not expected or not secrets.compare_digest(q.get('state',''),expected):raise LoginError('STATE_MISMATCH')
                claims=signon.exchange(q.get('code',''),'http://'+host+'/auth/callback')
                try:identity=agent.member_service.directory.resolve_claims(claims,load_mapping(ROOT))
                except ValueError as e:raise LoginError(getattr(e,'code','POSITION_UNMAPPED')) from None
            except LoginError as e:
                return self.send(403,'<!doctype html><meta charset="utf-8"><p>登录没有成功（'+html.escape(e.code)+'）：'+html.escape(LOGIN_ERRORS.get(e.code.split(':')[0],'请联系项目组。'))+'</p><p><a href="/">回到助手</a></p>',True)
            return self.redirect('/',[self.sign_in(identity),'fde_sso_state=; HttpOnly; SameSite=Lax; Path=/auth; Max-Age=0'])
        def do_GET(self):
            if urlsplit(self.path).path in ('/auth/start','/auth/callback'):return self.sso(urlsplit(self.path).path)
            if self.path=='/api/me' and accounts is not None:
                who=self.account()
                if not isinstance(who,dict):return self.send(401,{'error':'NOT_SIGNED_IN_WITH_SSO'})
                return self.send(200,{k:who.get(k) for k in ('employee_no','position','role','mode')})
            if self.path=='/api/accounts' and accounts is not None and not production:return self.send(200,{'accounts':accounts})
            if self.path!='/':return self.send(404,{'error':'NOT_FOUND'})
            import html
            label=getattr(agent,'customer_label',None)
            page=PAGE.replace('松果生活 · 独立虚构样例 · 业务参考日期：2026-09-01',html.escape(label)+' · 已加载指标库；松果生活样例分析与动作能力继续保留') if label else PAGE
            if label:page=page.replace('<textarea id="text">找出 2026 年 8 月相较 7 月消费下降至少 20% 的老会员，比较前后消费，给出召回建议并说明依据。', '<textarea id="text" placeholder="请输入指标问题，例如指定月份、指标与分析范围。">')
            if accounts is not None:page=page.replace('<textarea id="text"',(SSO_UI if signon else '')+('' if production else ACCOUNT_UI)+'<textarea id="text"',1)
            if getattr(agent,'member_service',None):
                page=page.replace(html.escape(label)+' · 已加载指标库；松果生活样例分析与动作能力继续保留',html.escape(label)+' · 会员分析与建议')
                page=page.replace('分析默认只读。动作模式仅操作本地样例标签系统；需要逐项明确确认。','查询、圈选和建议均为只读分析；联系由业务人员另行确认。')
                page=page.replace('<p><label><input id="actions" type="checkbox">','<p hidden><label><input id="actions" type="checkbox" disabled>')
                if getattr(getattr(agent,'actions',None),'specs',None):page=page.replace('查询、圈选和建议均为只读分析；联系由业务人员另行确认。','查询、圈选和建议是只读分析。发券、打标签先由助手提出；要确认的动作，确认人核对下面的内容后才会执行。换确认人时，在上方换账号登录，草案保留。')
                page=page.replace('请输入指标问题，例如指定月份、指标与分析范围。','请输入指标、会员圈选或资料查询问题，明确时间、门店和联系渠道。')
            self.send(200,page,True)
        def do_POST(self):
            host=self.headers.get('Host','');origin=self.headers.get('Origin')
            if host not in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'] or self.headers.get('X-FDE-Client')!='local-ui' or (origin and origin not in ['http://'+host]):return self.send(403,{'error':'ORIGIN_REJECTED'})
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=12000:raise ValueError()
                body=json.loads(self.rfile.read(n));session=body.get('session_id')
                if self.path=='/api/login' and accounts is not None and production:
                    return self.send(403,{'error':'TEST_LOGIN_DISABLED','message':LOGIN_ERRORS['TEST_LOGIN_DISABLED']})
                if self.path=='/api/login' and accounts is not None:
                    account=body.get('account_id')
                    if account not in {a['account_id'] for a in accounts}:raise ActionError('ACCOUNT_UNKNOWN')
                    token=secrets.token_urlsafe(24)
                    with signed_lock:signed[token]=account
                    data=json.dumps({'account_id':account},ensure_ascii=False).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
                    self.send_header('Set-Cookie','fde_w06_login='+token+'; HttpOnly; SameSite=Strict; Path=/');self.end_headers();self.wfile.write(data);return
                who={} if accounts is None else {'identity':self.account()}
                if accounts is not None and who['identity'] is None:raise ActionError('IDENTITY_REQUIRED')
                if self.path=='/api/run':
                    text=body.get('text')
                    if not isinstance(text,str) or not text.strip() or len(text)>6000:raise ValueError()
                    result=agent.run(text,session,bool(actions and body.get('action_mode')),**who)
                elif self.path=='/api/select-time':
                    if not session:raise ValueError()
                    result=agent.run(session=session,action_mode=bool(actions and body.get('action_mode')),time_choice={'id':body.get('option_id'),'token':body.get('options_token')},**who)
                elif self.path=='/api/resume':
                    if not session:raise ValueError()
                    result=agent.run(session=session,resume={'approved':body.get('approved'),'draft_hash':body.get('draft_hash'),'params_sha256':body.get('params_sha256'),**({'reason':body['reason']} if body.get('reason') else {})},**who)
                elif self.path=='/api/undo':result=agent.ledger.undo(body['action_id'],session,agent.role)
                elif self.path=='/api/confirmation' and hasattr(agent,'confirmation_view'):return self.send(200,agent.confirmation_view(session,**who))
                else:return self.send(404,{'error':'NOT_FOUND'})
                self.send(200,agent.page_view(result,**who) if hasattr(agent,'page_view') else result)
            except (ValueError,TypeError,KeyError,AttributeError):self.send(400,{'error':'INVALID_REQUEST','message':error_message('INVALID_REQUEST')})
            except ActionError as e:self.send(409,{'error':e.code,'message':(SSO_SIGN_IN_FIRST if e.code=='IDENTITY_REQUIRED' and production else None) or PAGE_MESSAGES.get(e.code) or error_message(e.code)})
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)

def serve(agent,port,actions):
    server=make_server(agent,port,actions);print('Product UI: http://127.0.0.1:'+str(server.server_port),flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
