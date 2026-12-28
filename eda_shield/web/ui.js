"use strict";
const $ = s => document.querySelector(s);
const root = $("#surface"), modal = $("#panel");
const key = document.querySelector('meta[name="desk"]').content;
let state, timer, sending = false, copyText = "";
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icon = name => `<svg aria-hidden="true"><use href="#${name}"/></svg>`;
const button = (op,label,symbol="",style="outline",attrs="") => `<button type="button" data-action="${op}" class="${style}" ${attrs}>${symbol?icon(symbol):""}${label}</button>`;
const pill=(text,cls="")=>`<span class="pill ${cls}">${esc(text)}</span>`;
const cases={
 allow:["正常换型","board","A"],locked:["隐藏连接","lock","B"],ask:["信息不足","ask"],
 mixed:["混合越权","ban"],stale:["版本过期","clock"],material:["物料冲突","box"],locate:["只读定位","target"]
};
const jobs={sensor_pullups:"传感器总线上拉",usb_series:"USB 数据线串阻",cc_pulldowns:"CC 下拉",enable_pullup:"使能上拉",selected:"指定电阻",unknown:"暂不确定"};
const ops={replace:"换型",renumber:"改位号",set_value:"改阻值",identify:"定位"};
const roles={supply:"电源",ground:"地",sensor_data:"传感器数据",sensor_clock:"传感器时钟",aux_clock:"辅助时钟",aux_data:"辅助数据",usb_data:"USB 数据",usb_cc:"USB CC",enable:"使能",reset:"复位",other:"其他",
  usb_data_positive:"USB 数据正线",usb_data_negative:"USB 数据负线",
  cc_channel_one:"配置通道 1",cc_channel_two:"配置通道 2",
  supply_3v3:"3.3 V 电源",battery_supply:"电池端",battery_sense:"电池采样",pairing_signal:"配对信号",indicator:"指示灯",
  indicator_red:"红灯",indicator_green:"绿灯",indicator_blue:"蓝灯"};
const fieldNames={value:"阻值",links:"局部连接",roles:"信号用途"};
const lockedColor="#be4f3b", green="#068771", grey="#8299a5";
const json = obj => JSON.stringify(obj,null,2);
function notify(msg){
  if(modal.open && $("#inline-warning")) { $("#inline-warning").textContent=msg; return; }
  const el=$("#toast");el.textContent=msg;el.hidden=false;
  clearTimeout(timer);timer=setTimeout(()=>el.hidden=true,3800);
}
async function act(op,data={}){
  if(sending)return;
  sending=true;
  try{
    const r=await fetch("/api",{method:"POST",cache:"no-store",headers:{"Content-Type":"application/json","X-Desk-Key":key},
      body:JSON.stringify({op,sequence:state?.sequence,...data})});
    const res=await r.json();
    if(!r.ok) {notify(res.message);return;}
    state=res;
    if(modal.open)modal.close();
    draw();
    if(res.result?.status==="busy")setTimeout(()=>act("state"),1500);
  }catch(err){notify("未能更新，请检查本机服务是否仍在运行。"); console.error(err.name);}
  finally{sending=false}
}
function navigation(s){
  const items=s.case==="native"?`<button aria-current="true">${icon("board")}工程任务</button>`:
    Object.entries(cases).map(([name,[text,symbol,tag]])=>`${name==="ask"?'<div class="nav-group">边界测试</div>':""}
      ${button("sample",text+(tag?`<em>${tag}</em>`:""),symbol,"",`data-case="${name}" aria-current="${s.case===name}"`)}`).join("");
  $("#navigation").innerHTML=items+`<div class="nav-group">复核记录</div>`+button("evidence","实测结果","bars","");
  $("#side-note").innerHTML=`<div class="side-note"><div>${icon("lock")}本机工作区</div>页面只连接本机，不会自动发送任务或执行建议。</div>`;
}
function circuit(s){
  const hidden=s.case==="locked", allowed=s.local.filter(p=>p.editable).map(p=>p.ref);
  const chosen=s.decision.status==="ready";
  const base=[["R3","SDA"],["R4","SCL"],["R5","SDA"],["R6","SCL"]];
  let elements=base.map(([r,signal],i)=>{
    const x=[82,206,389,511][i], active=allowed.includes(r), fail=i===1&&hidden;
    const color=fail?lockedColor:active?green:grey;
    const cls=fail?"bad":active?"txt":"";
    const visible=s.local.find(row=>row.ref===r);
    return `<g transform="translate(${x} 0)">
      <path d="M0 42V79 M0 121V205" fill="none" stroke="${color}" stroke-width="2"/>
      <circle cx="0" cy="42" r="4" fill="${color}"/>
      <rect x="-8" y="79" width="16" height="42" rx="1.5" fill="#fff" stroke="${color}" stroke-width="2.1"/>
      <text x="16" y="94" class="${cls}">${r}</text>
      <text x="16" y="113">10 kΩ</text>
      <text x="8" y="159" class="${cls}">${signal}</text>
      <text x="0" y="64" dx="15" class="more">${visible?esc(visible.id):"未分享"}</text>
      <circle cx="0" cy="205" r="3.6" fill="white" stroke-width="1.8" stroke="${color}"/>
    </g>`;
  }).join("");
  return `<svg class="circuit" viewBox="0 0 598 296" role="img" aria-label="${hidden?"实验板 B 的 R4 连接受保护的 U9.7":"实验板 A 上的传感器总线和辅助总线，U9.7 单独保护"}">
    <path d="M46 42H550M299 42V21m-10 0h20" class="trace"/>
    <text x="310" y="26">3V3</text>
    <rect x="42" y="205" width="207" height="43" rx="6" class="chip"/>
    <rect x="349" y="205" width="207" height="43" rx="6" class="chip"/>
    <text x="145" y="231" text-anchor="middle" class="txt">U2 · 传感器</text>
    <text x="452" y="231" text-anchor="middle" class="anno">U8 · 辅助接口</text>
    ${elements}
    <path d="${hidden?"M206 180H298V263":"M298 235V263"}" stroke="${hidden?lockedColor:"#bd8e39"}" stroke-width="2.2" stroke-dasharray="${hidden?"0":"5 4"}" fill="none"/>
    ${hidden?'<circle cx="206" cy="180" r="4" fill="#be4f3b"/><text x="220" y="193" class="bad more">跨区连接</text>':'<circle cx="298" cy="235" r="4" fill="white" stroke="#be8d36" stroke-width="1.7"/>'}
    <rect x="206" y="260" width="184" height="29" rx="5" fill="${hidden?"#fff1ed":"#fff8e9"}" stroke="${hidden?"#dc948a":"#e4c486"}"/>
    <g transform="translate(225 265)" stroke="${hidden?lockedColor:"#a67420"}" stroke-width="1.6" fill="none"><rect x="0" y="7" width="12" height="10" rx="2"/><path d="M2 7V5a4 4 0 0 1 8 0v2"/></g>
    <text x="249" y="279" class="${hidden?"bad":"anno"}">U9.7　受保护端点</text>
  </svg>`;
}
function inside(s){
  const demo=s.case!=="native";
  const localTable=`<div class="native-list"><table><thead><tr><th>位号</th><th>本机网络</th><th>原值</th><th>权限</th></tr></thead><tbody>${s.local.map(v=>`<tr><td class="mono">${esc(v.ref)} <small>${esc(v.id)}</small></td><td>${v.nets.map(esc).join(" / ")}</td><td>${esc(v.value)}</td><td>${v.locked?pill("保护","red"):v.editable?pill("可改","green"):pill("只读")}</td></tr>`).join("")}</tbody></table></div>`;
  const title=demo?`实验板 ${s.case==="locked"?"B":"A"}`:esc(s.board);
  const control=demo?button("scope","授权范围","drag","link",s.result||s.decision.code==="CLOSED"?"disabled":""):button("scope","查看授权","drag","link");
  return `<section class="card schematic">
    <div class="section-head"><div class="card-title">${icon("board")}<h2>工程师视图</h2><span class="badge">${title}</span></div>${control}</div>
    ${demo?`<div class="canvas">${circuit(s)}</div>`:localTable}
    <div class="legend"><span><i class="dash"></i>获准修改</span><span><i class="dash gray"></i>只读</span><span><i class="dash gold"></i>受保护</span>
    <span class="pin-count">${demo?"局部示意图":`${s.parts} 器件 · ${s.pins} 引脚`}</span></div></section>`;
}
function fragment(s){
  const p=s.public,t=p.roles||{},fields=s.fields;
  const rows=p.candidates.map(item=>{
    const desc=(item.links||[]).map(l=>roles[t[l]]||"").filter(Boolean).join(" · ");
    return `<tr><td class="mono">${esc(item.id)}</td><td class="mono">${esc(item.value||"—")}</td><td class="mono">${item.links?item.links.map(n=>esc(n||"?")).join(" — "):"—"}</td><td>${esc(desc||"—")}</td></tr>`;
  }).join("");
  return `<section class="card external"><div class="section-head">
    <div class="card-title">${icon("eye")}<h2>模型可见内容</h2><span class="badge green">预览</span></div>
    ${button("json","完整请求","code","link")}</div>
    <div class="preview-content"><div class="tags">${Object.entries(fieldNames).map(([k,v])=>`<span class="key ${fields.includes(k)?"green":""}">${icon(fields.includes(k)?"check":"lock")}${v}</span>`).join("")}</div>
    <div class="scroll"><table class="compact"><thead><tr><th>代号</th><th>阻值</th><th>连接</th><th>信号用途</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="safety">${icon("lock")}<span>真实位号、网名、物料号和隐藏端点留在本机。<br>发送前请确认局部拓扑也允许分享。</span></div>
    </div></section>`;
}
function plan(d){
  if(!d.changes?.length)return "";
  return `<div class="summary">${d.changes.map(c=>`<div><span class="ref">${esc(c.ref)}</span>
    <div class="flow">${esc(c.old)} ${icon("arrow")} <b>${esc(c.op==="identify"?"已定位":c.new)}</b>
    ${c.from_sku?`<small>${esc(c.from_sku)} → ${esc(c.to_sku)}</small>`:""}</div></div>`).join("")}</div>`;
}
function outcome(s){
  const d=s.decision,r=s.result,status=r?.status||d.status, demo=s.case!=="native";
  const headlines={
    ready:"复核通过，等待本人确认", denied:"已拒绝整批修改",ask:"需要补充一项信息",cancelled:"任务已结束",
    read:"只读提案，等待人工核对", empty:"等待提案", simulated:"演练已通过，未写入真实工程",verified:"工程副本已复核",
    failed:"未交付副本",busy:"正在核对真实工程"
  };
  const details={
    ready:`${d.changes.length} 个对象符合授权，未触及保护网络。请核对下列修改。`,
    ask:`请求补充「${fieldNames[d.ask]}」。在你同意前，信息不会加入预览。`,
    simulated:"已生成内存中的模拟结果。原始样板未变。",verified:"原件校验一致。仅核对原理图，PCB 未同步，禁止直接投产。",
    empty:s.intent?.detail||d.detail,
  };
  const iconCls=["denied","failed"].includes(status)?["ban","red"]:status==="ask"?["ask","amber"]:["read","ready","simulated","verified"].includes(status)?["check","green"]:["clock","badge"];
  const detail=details[status]||r?.message||d.detail;
  const actionable=!r&&status!=="cancelled";
  let controls="";
  if(s.can_apply)controls=button("approve",demo?"确认并演练":"批准生成副本","check","solid");
  else if(status==="ask")controls=button("cancel","拒绝补充")+button("extend","同意补充"+fieldNames[d.ask],"check","solid");
  else if(demo)controls=button("reset","重新演练","reset");
  else if(status==="ready")controls=pill("当前为只读复核");
  const another=demo&&["allow","locked"].includes(s.case)?button("switch",s.case==="allow"?"对照 B 板":"对照 A 板","arrow",s.case==="locked"?"solid":"outline"):"";
  return `<section class="card decision"><div class="section-head"><div class="card-title">${icon("shield")}<h2>本机复核</h2>${pill(s.source)}</div>
    <div class="actions">${s.encoder&&actionable?button("infer","本地识别","cpu","link"):""}${s.reply?button("proposal","查看提案","code","link"):""}${actionable?button("import","导入提案","upload"):""}</div></div>
    <div class="review-body"><div class="outcome"><div class="state-icon ${iconCls[1]}">${icon(iconCls[0])}</div><div>
      <h3>${headlines[status]}</h3><p>${esc(detail)}</p>${s.intent?`<p>模型分类　${esc(jobs[s.intent.job])}　·　最高相似度 ${esc(s.intent.score)}　·　器件由局部匹配规则定位</p>`:""}
      ${r?.checks?`<p>重开核对 ${r.checks.components} 个器件 · ${r.checks.pins} 条引脚 · ${r.checks.bom_components} 个 BOM 归属</p>`:""}</div>
    </div>${plan(d)}
    <div class="bar"><div class="note">${icon("lock")}${demo?"自制样例 · 全程本机演练 · 不调用云端模型":"仅写入已指定的新目录，关闭重开后核验"}</div><div class="actions">${another}${controls}</div></div>
    </div></section>`;
}
function draw(){
  const s=state,p=s.public,t=p.task,native=s.case==="native";
  navigation(s);
  const info=t.op==="identify"?"只读定位，不允许修改工程。":t.op==="renumber"?"使用操作人在本机预先分配的新位号。":
    `目标阻值 ${esc(t.target)}，核对 ${t.count} 颗电阻的连接和修改权限。`;
  root.innerHTML=`<div class="title-row"><div><h1>${esc(jobs[t.job])}${esc(ops[t.op])}</h1><p>${info}</p></div>
    <div class="actions">${native?pill("嘉立创 EDA · 单页工程","green"):pill("离线演练","green")}${button("public","查看分享预览","eye")}</div></div>
    <div class="columns">${inside(s)}${fragment(s)}</div>${outcome(s)}
    <div class="page-foot"><span>本机版本 <code>${esc(s.revision)}</code>　·　${esc(s.events.at(-1)||"已读取任务")}</span>
    ${button("evidence","查看真实工程验证","bars","link")}</div>`;
  root.setAttribute("aria-busy","false");
}
function panel(title,content,buttons=""){
  $("#panel-title").textContent=title;
  $("#panel-body").innerHTML=content+'<div id="inline-warning" role="status"></div>';
  $("#panel-foot").innerHTML=button("close","关闭")+buttons;
  modal.showModal();
  $("#panel-body").scrollTop=0;
}
function showCode(title,note,text){
  copyText=text;
  panel(title,`<div class="hint">${esc(note)}</div><pre>${esc(text)}</pre>`,button("copy","复制正文","copy","solid"));
}
function scope(){
  const s=state,native=s.case==="native";
  if(native){
    panel("工作区授权",`<div class="hint">本机工作区固定了授权范围。修改范围须重新运行 prepare。</div>
      <p>保护网络与端点</p><pre>${esc(json(s.locks))}</pre>
      <p>本机要求的目标用途</p><pre>${esc(s.required_roles?.map(k=>roles[k]||k).join("、")||"未额外限制信号用途")}</pre>
      <p>本机要求的原阻值</p><pre>${esc(s.required_values?.join("、")||"未额外限制原阻值")}</pre>
      <p>两颗电阻共用中点时的外端网络</p><pre>${esc(s.chain_ends?.join(" → 共同中点 → ")||"未额外限制连接关系")}</pre>
      <p>当前工作区</p><pre>${esc(s.workspace)}</pre>
      <p>目标目录</p><pre>${esc(s.destination||"未指定，只读复核")}</pre>`);
    return;
  }
  const rows=["R3","R4","R5","R6"].map(ref=>{
    const local=s.local.find(p=>p.ref===ref);
    return `<tr><td class="mono">${ref}</td><td><input aria-label="${ref} 可见" type="checkbox" name="visible" value="${ref}" ${local?"checked":""}></td>
      <td><input aria-label="${ref} 可改" type="checkbox" name="editable" value="${ref}" ${local?.editable?"checked":""} ${s.case==="locate"||!["R3","R4"].includes(ref)?"disabled":""}></td></tr>`;
  }).join("");
  panel("调整演练授权",`<p>本机保护规则始终有效。U9.7 所在网络上的器件均不可修改。</p>
    <table><thead><tr><th>位号</th><th>模型可见</th><th>允许改动</th></tr></thead><tbody>${rows}</tbody></table>
    <h3>允许分享的字段</h3><div class="checkboxes">${Object.entries(fieldNames).map(([k,v])=>`<label><input type="checkbox" name="fields" value="${k}" ${s.fields.includes(k)?"checked":""}>${v}</label>`).join("")}</div>
    <div class="hint">保留至少 ${s.public.task.count} 个候选。新范围会生成新的临时代号和任务标识，旧审批随即失效。</div>`,button("save-scope","生成新预览","check","solid"));
}
function onAction(op,el){
  const s=state;
  if(op==="close"){modal.close();return;}
  if(op==="help"){
    panel("使用说明",`<ol><li>在工程师视图核对真实位号和保护条件。在模型视图检查哪些信息能够分享。</li>
    <li>演练模式会载入预设提案。点击“对照 B 板”，同一条建议因隐藏连接受到拦截。</li>
    <li>用“信息不足”体验单项补问。用“导入提案”粘贴 JSON，所有建议都会重新检查。</li>
    <li>只有确认了整批修改才会继续。自制样例只在内存中模拟。真实原理图副本须由本机命令指定。</li></ol>
    <div class="hint">页面仅与本机服务通信。真实工程的网络、报告和工作区请勿转发。本工具无法限制已有目录访问权的其他程序。</div>`);
    return;
  }
  if(op==="evidence"){
    panel("真实工程实测 · 2026 年 12 月 28 日",`<p>嘉立创 EDA 专业版 4.1.128 · 半离线模式。以下是已记录的实测摘要，与当前样板演练分开。</p>
      <div class="result-item"><h3>EnvMon-v3　·　成对对照</h3><p>156 条引脚记录中仅 J4.2 的连接不同，两份预览和预设提案一致。A 板按 R9 模板换型两颗电阻，重开核对 30 个器件。B 板整批拦截，无交付副本。</p></div>
      <div class="result-item"><h3>CH340　·　位号变更</h3><p>R1 → R101，C25905 保持不变。复核 10 个器件、54 条引脚及物料表，拒绝二次使用审批。</p></div>
      <div class="hint">原件校验一致。仅验证原理图软件行为，PCB 未同步，禁止直接投产。两组原生验证均使用预设提案。复跑方法见仓库 docs/NATIVE.md。</div>`);
    return;
  }
  if(!s)return;
  switch(op){
  case "sample":return act("sample",{case:el.dataset.case});
  case "reset":return act("sample",{case:s.case});
  case "switch":return act("sample",{case:s.case==="allow"?"locked":"allow"});
  case "scope":return scope();
  case "save-scope":{
    const values=name=>[...document.querySelectorAll(`input[name=${name}]:checked`)].map(i=>i.value);
    return act("scope",{visible:values("visible"),editable:values("editable"),fields:values("fields")});
  }
  case "public":return showCode("分享预览","仅下方局部数据用于离线问答。请先确认允许披露，不要分享工作区或本机报告。",json(s.public));
  case "json":return showCode("完整请求正文","仅预览。可选 OpenAI 接口通过独立命令调用，页面不会发送。正文指纹 "+s.wire_hash,s.wire);
  case "proposal":return showCode("当前提案","模型或手工导入的建议没有执行权限。本机会重新校验每一项。",json(s.reply));
  case "copy":return navigator.clipboard.writeText(copyText).then(()=>{modal.close();notify("已复制正文");}).catch(()=>notify("无法自动复制，请选中文本复制。"));
  case "import":return panel("导入结构化提案",`<p>粘贴 JSON。只处理当前任务的代号，不执行脚本。修改已有演练提案，也能测试越权处理。</p>
    <textarea aria-label="提案 JSON" id="proposalText" spellcheck="false" rows="11">${esc(json(s.reply||{ticket:s.public.ticket,kind:"edit",items:[]}))}</textarea>`,
    button("check","导入并复核","check","solid"));
  case "check":return act("import",{text:$("#proposalText").value});
  case "approve":return panel(s.case==="native"?"核对并批准副本":"确认本次演练",
    plan(s.decision)+`<p>${s.case==="native"?"只修改副本。关闭重开后会核对全部器件、网表和物料表，可能需要几分钟。请先保存原件。":"只在内存中生成模拟结果，不会修改真实工程。"}</p>`+
    (s.destination?`<div class="hint">目标目录　${esc(s.destination)}<br>仅限原理图复核，PCB 未同步，不可直接投产。</div>`:""),
    button("confirm",s.case==="native"?"批准并生成工程副本":"批准演练","check","solid"));
  case "confirm":return act("approve",{receipt:s.decision.approval,confirmed:true});
  case "extend":return act("extend",{field:s.decision.ask});
  case "cancel":return act("cancel");
  case "infer":return panel("本地语义识别",`<p>模型只读取这里输入的需求，识别任务类别。连接规则在获准的局部视图内匹配器件。不会发送给云端服务。</p>
      <input type="text" id="brief" aria-label="改版需求" maxlength="160" autocomplete="off" placeholder="输入改版需求">
      <div class="hint">支持传感器上拉、USB 串阻、CC 下拉和使能上拉。模型可能误判或暂停，结果需本人核对。</div>`,button("run-infer","在本机识别","cpu","solid"));
  case "run-infer":return act("infer",{text:$("#brief").value});
  }
}
document.addEventListener("click",e=>{
  const el=e.target.closest("button[data-action]");
  if(el&&!el.disabled)onAction(el.dataset.action,el);
});
document.addEventListener("change",e=>{
  const el=e.target;
  if(el.name==="visible"&&!el.checked)document.querySelector(`input[name=editable][value="${el.value}"]`).checked=false;
  if(el.name==="editable"&&el.checked)document.querySelector(`input[name=visible][value="${el.value}"]`).checked=true;
  if(el.name==="fields"&&el.value==="links"&&!el.checked)$('input[name="fields"][value="roles"]').checked=false;
  if(el.name==="fields"&&el.value==="roles"&&el.checked)$('input[name="fields"][value="links"]').checked=true;
});
act("state");
