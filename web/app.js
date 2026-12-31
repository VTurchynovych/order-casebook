"use strict";
const byId = id=> document.getElementById(id);
const query = new URLSearchParams(location.search);
let lang = query.get("lang")==="pl" ? "pl" : "en";
let selected = location.hash.slice(1) || "BK-4101";
let items = [];
let filter = "all", search = "", working = false, uncertain = false;
let claim = "", tested = "", showTest = false;
const t = name => words[lang][name] || name;
const reason = row=>words[lang].reason[row.reason];
const details = row=>[row.order_id,row.parcel,row.sku,t(row.item),reason(row)[0]].join(" ");
const el = (name,cls,value) => {
  const e=document.createElement(name);
  if(cls) e.className=cls;
  if(value!==undefined) e.textContent=value;
  return e;
};
const button = (name,cls,act) => {
  const b=el("button",cls,name);
  b.type="button";
  b.addEventListener("click",act);
  return b;
};
const vline = row=>t("revision")+" "+row.revision;
const banner = message=>{byId("banner").textContent=message?t(message):"";};
function resetTest(){claim=""; tested=""; showTest=false;}
function context(x){return {order:x.order_id,revision:x.revision,policy:x.policy};}
function chosen(){return items.find(r=>r.order_id===selected);}
function pickFilter(f){
  filter=f;
  resetTest();
  render();
  byId("counts").querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
}
function choose(id){
  selected=id;
  banner("");
  resetTest();
  render();
  if (matchMedia("(max-width: 760px)").matches){
    byId("workspace").focus({preventScroll:true});
    byId("workspace").scrollIntoView({block:"start"});
  } else byId("cases").querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
}
function render(){
  document.documentElement.lang=lang;
  document.querySelectorAll("[data-i]").forEach(v=>v.textContent=t(v.dataset.i));
  byId("mode").textContent=t(transport.local?"offline":"live");
  byId("refresh").textContent=t(transport.local?"reset":"refresh");
  byId("refresh").disabled=working;
  for(const key of ["en","pl"]) byId(key).setAttribute("aria-pressed",String(key===lang));
  byId("search").placeholder=t("search");
  byId("search").setAttribute("aria-label",t("search"));
  byId("download").setAttribute("aria-label",t("report"));
  const counts=byId("counts");
  counts.replaceChildren();
  counts.setAttribute("role","group");
  counts.setAttribute("aria-label",t("filter"));
  const subset=items.filter(x=>!search || details(x).toLowerCase().includes(search.toLowerCase()));
  for (const key of ["all","hold","review","closed"]){
    const n=subset.filter(x=>key==="all"|| x.decision===key).length;
    const c=button("", "count "+key,()=>pickFilter(key));
    c.append(el("span","indicator"),el("span","label",t(key)),el("b","",n));
    c.setAttribute("aria-pressed",String(filter===key));
    counts.append(c);
  }
  const visible=subset.filter(x=>filter==="all" || x.decision===filter);
  if (!visible.some(r=>r.order_id===selected)){
    selected=visible[0]?.order_id||"";
    resetTest();
  }
  byId("subset").textContent=visible.length+" / "+items.length+" "+t("shown");
  const list=byId("cases"), prev=list.scrollTop, offset=list.scrollLeft;
  list.replaceChildren();
  for(const row of visible){
    const b=button("", "row "+row.decision,()=>choose(row.order_id));
    b.setAttribute("aria-pressed",String(row.order_id===selected));
    const top=el("div","rowtop");
    top.append(el("b","mono",row.order_id), el("span","short",t(row.decision)));
    const desc=el("div","shortTitle",reason(row)[0]);
    b.append(top,desc,el("span","itemInfo",t(row.item)+"  ·  "+row.parcel));
    list.append(b);
  }
  list.scrollTop=prev;
  list.scrollLeft=offset;
  const active=list.querySelector('[aria-pressed="true"]');
  if(active){
    const box=list.getBoundingClientRect(), within=active.getBoundingClientRect();
    if(within.top<box.top||within.bottom>box.bottom) list.scrollTop+=within.top-box.top-4;
    if(within.left<box.left||within.right>box.right) list.scrollLeft+=within.left-box.left-4;
  }
  byId("download").disabled=!items.length||working||uncertain;
  const w=byId("workspace");
  w.replaceChildren();
  if(!visible.length){
    const empty=el("div","empty");
    empty.append(el("p","",t("none")),button(t("clear"),"primary",()=>{
      search=byId("search").value="";pickFilter("all");
    }));
    w.append(empty);
    return;
  }
  const x=chosen();
  w.append(summary(x));
  const split=el("div","split");
  split.append(historyPanel(x),decisionPanel(x));
  w.append(split);
  const reviewlog=el("div","reviewlog");
  reviewlog.append(el("h3","",t("reviewlog")));
  if(!x.reviews.length)reviewlog.append(el("span","sub",t("noHistory")));
  for(const r of x.reviews.slice().reverse()){
    const current=r.revision===x.revision&&r.policy===x.policy;
    const line=el("div","reviewItem");
    line.append(el("b","",t(r.action)),el("span","",vline(r)),
      el("span","",t(current?"current":"prior")),el("time","",r.created.slice(0,16).replace("T"," ")+" UTC"));
    reviewlog.append(line);
  }
  w.append(reviewlog);
}

function summary(x){
  const summary=el("section","summary "+x.decision);
  const row=el("div","orderLine");
  row.append(el("div","pill",t(x.decision)),el("strong","mono",x.order_id),
    el("span","sub",vline(x)));
  summary.append(row,el("h2","",reason(x)[0]),
    el("p","product",t(x.item)+"  × "+x.qty+"   /   "+x.sku+"   /   "+x.parcel));
  return summary;
}
function historyPanel(x){
  const panel=el("section","timeline");
  const title=el("div","linehead");
  title.append(el("h3","",t("timeline")),el("span","sub","UTC"));
  const events=el("ol","journey");
  const dates=new Set(x.events.map(e=>e.at.slice(0,10)));
  const seconds=x.events.some(e=>!e.at.endsWith(":00Z"));
  if(seconds)events.classList.add("seconds");
  for (const e of [...x.events].reverse()){
    const ref=e.source+"/"+e.event_id;
    const tagged=x.evidence.includes(ref);
    const li=el("li",tagged?"tagged":"");
    const time=el("time","mono",e.at.slice(11,seconds?19:16));
    time.dateTime=e.at;
    time.title=e.at;
    const info=el("div","ev");
    if(dates.size>1)info.append(el("span","sub",e.at.slice(0,10)));
    info.append(el("strong","",t(e.kind)),el("span","source",t(e.source)+"  /  "+e.event_id));
    li.append(time,el("span","point"),info);
    events.append(li);
  }
  panel.append(title,events);
  const box=el("div","guide");
  box.append(el("span","point"),el("span","",t("references")));
  panel.append(box);
  return panel;
}
function decisionPanel(x){
  const panel=el("section","decisionSide");
  const title=el("div","linehead");
  title.append(el("h3","",t("basis")),el("span","sub",x.policy));
  panel.append(title,el("p","body",reason(x)[1]));
  const next=el("div","next");
  next.append(el("strong","",t("next")+"  /  "+t(x.owner)),el("p","",reason(x)[2]));
  panel.append(next);
  if(x.draft)panel.append(el("h3","",t("response")),el("blockquote","",x.draft[lang==="pl"?1:0]));
  const actions=el("div","buttons");
  if (x.current) actions.append(el("span","recorded","✓ "+t(x.current.action)));
  else if(x.decision!=="closed"){
    const review=x.decision==="review";
    const b=button(t(review?"check":"escalate"),"primary",()=>change(x,"review",{action:review?"reviewed":"escalated"}));
    b.disabled=working||uncertain;
    actions.append(b);
  }
  if (x.next){
    const b=button("+  "+t(x.next),"nextScan",()=>change(x,"advance",{}));
    b.title=t("advance");
    b.disabled=working||uncertain;actions.append(b);
  }
  if(actions.childNodes.length){
    panel.append(actions,el("p","sub local",t("local")));
  }
  const lab=el("details","lab");
  lab.open=showTest;
  lab.append(el("summary","",t("sample")));
  lab.addEventListener("toggle",()=>{if(lab.isConnected)showTest=lab.open;});
  const bar=el("div","testbar"), dd=el("select","");
  dd.setAttribute("aria-label",t("ask"));
  for (const [k,v] of [["collected","collectionClaim"],["in_transit","transitClaim"],["delivered","deliveryClaim"]]){
    const op=el("option","",t(v));op.value=k;dd.append(op);
  }
  dd.value=claim||x.allowed[0]||"collected";
  dd.addEventListener("change",()=>{claim=dd.value;tested="";message.textContent="";});
  const message=el("p","verdict",tested?t(tested):"");
  message.setAttribute("role","status");
  const b=button(t("try"),"quiet",async()=>{
    b.disabled=true;
    const request=dd.value;
    try{
      const data=await transport.api("/api/check",{...context(x),template:request,evidence:x.evidence});
      if(!b.isConnected||request!==dd.value)return;
      tested=data.verdict==="review"?"supports":"reject";
      message.textContent=t(tested);
    }catch(error){if(b.isConnected)await reload(error.message==="409"?"collision":"failure");}
    finally{b.disabled=uncertain;}
  });
  b.disabled=working||uncertain;
  bar.append(dd,b);
  lab.append(el("p","sub",t("ask")),bar,message);
  panel.append(lab);
  return panel;
}
async function reload(status=""){
  if(working)return;
  working=true;
  render();
  try{
    const reply=await transport.api("/api/cases");
    items=reply.cases;uncertain=false;resetTest();banner(status);
  } catch {uncertain=true;banner(items.length?"failure":"fallback");}
  finally{working=false;render();}
}
async function change(x,route,payload){
  if(working||uncertain)return;
  working=true;render();
  try{
    const row=await transport.api("/api/"+route,{...context(x),...payload});
    items=items.map(old=>old.order_id===row.order_id?row:old);
    if(selected===row.order_id){
      if(filter!=="all" && filter!==row.decision)filter="all";
      if(!details(row).toLowerCase().includes(search.toLowerCase()))search=byId("search").value="";
    }
    resetTest();
    banner(route==="review"?"saved":"changed");
  } catch(error){
    if(error.message==="409"){working=false;await reload("collision");return;}
    uncertain=true;banner("failure");
  } finally {
    working=false;
    render();
    if(selected===x.order_id)byId("workspace").focus({preventScroll:true});
  }
}
function csv(){
  const columns=["order_id","parcel","sku","qty","revision","policy","decision","reason","owner","evidence","latest_review"];
  const rows=items.map(x=>columns.map(c=> c==="evidence"?x.evidence.join("|"):
    c==="latest_review"?x.current?.action||"":x[c]).join(","));
  const a=el("a","");
  const uri=URL.createObjectURL(new Blob([[columns.join(","),...rows,""].join("\n")],{type:"text/csv;charset=utf-8"}));
  a.href=uri;a.download="casebook.csv";a.click();
  setTimeout(()=>URL.revokeObjectURL(uri),1000);
}
for (const key of ["en","pl"]) byId(key).addEventListener("click",()=>{lang=key;banner("");render();});
byId("search").addEventListener("input",e=>{search=e.target.value.trim();resetTest();render();});
byId("refresh").addEventListener("click",()=>{if(working)return;transport.reset();filter="all";search=byId("search").value="";reload("loaded");});
byId("download").addEventListener("click",csv);
reload();
