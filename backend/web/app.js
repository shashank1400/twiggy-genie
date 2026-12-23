"use strict";
const $=id=>document.getElementById(id);
const el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!==undefined)x.textContent=txt;return x};
const allergens=["peanut","tree_nut","dairy","egg","gluten","shellfish","soy"];
const cities=["Bengaluru","Mumbai","Delhi","Hyderabad","Chennai","Pune"];
const diets={veg:"Vegetarian",jain:"Jain",eggetarian:"Eggetarian",nonveg:"Non-vegetarian"};
const money=v=>"₹"+Number(v||0).toLocaleString("en-IN");
let token=sessionStorage.getItem("twiggy-token"),profile=null,cart=null,order=null,authMode="demo",busy=false,voice=null;
let trackingController=null, trackingId=null;
const statusSteps=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
function allergyInputs(parent,values=[]){
  parent.replaceChildren();
  for(const a of allergens){const l=el("label");const x=el("input");x.type="checkbox";x.value=a;x.checked=values.includes(a);l.append(x,document.createTextNode(a.replace("_"," ")));parent.append(l);}
}
allergyInputs($("auth-allergens"));
function selected(parent){return [...parent.querySelectorAll("input:checked")].map(x=>x.value)}
async function api(path,options={}){
  const headers={"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{}),...options.headers};
  const res=await fetch(path,{...options,headers});
  if(!res.ok){let data;try{data=await res.json()}catch{};if(res.status===401&&token){signOut();}throw Error(typeof data?.detail==="string"?data.detail:"Request could not be completed. Check your details.");}
  return res.json();
}
function setAuth(m){
  authMode=m;
  document.querySelectorAll("[data-auth]").forEach(b=>b.classList.toggle("active",b.dataset.auth===m));
  $("credentials").hidden=m==="demo";$("auth-preferences").hidden=m==="login";
  $("email").required=m!=="demo";$("password").required=m!=="demo";
  $("auth-submit").textContent=m==="demo"?"Start demo":m==="login"?"Sign in":"Create account";$("auth-error").textContent="";
}
document.querySelectorAll("[data-auth]").forEach(b=>b.addEventListener("click",()=>setAuth(b.dataset.auth)));
$("auth-dialog").addEventListener("cancel",e=>{if(!token)e.preventDefault()});
$("auth-form").addEventListener("submit",async e=>{
  e.preventDefault();$("auth-error").textContent="";$("auth-submit").disabled=true;
  try{
    const p={city:$("city").value,diet:$("diet").value,allergens:selected($("auth-allergens")),budget:Number($("auth-budget").value),address:$("address").value,lat:$("lat").value?Number($("lat").value):null,lng:$("lng").value?Number($("lng").value):null};
    const creds={email:$("email").value.trim(),password:$("password").value};
    let path=authMode==="demo"?"/api/eval/token":"/api/auth/"+authMode;
    const result=await api(path,{method:"POST",body:JSON.stringify(authMode==="demo"?p:authMode==="signup"?{...creds,profile:p}:creds)});
    token=result.token;sessionStorage.setItem("twiggy-token",token);await loadProfile();await loadCart();$("auth-dialog").close();$("profile-btn").hidden=false;$("logout").hidden=false;$("chat-input").focus();
  }catch(e){$("auth-error").textContent=e.message}finally{$("auth-submit").disabled=false;}
});
function signOut(){sessionStorage.removeItem("twiggy-token");token=null;profile=null;order=null;window.location.reload()}
$("logout").addEventListener("click",async()=>{try{await api("/api/auth/logout",{method:"POST"})}catch{}signOut()});
async function loadProfile(){
  profile=await api("/api/profile");
  const p=$("profile-summary");p.replaceChildren(el("strong",null,profile.city),el("div",null,diets[profile.diet]),el("div",null,"Budget "+money(profile.budget)),el("div",null,profile.allergens.length?"Avoid: "+profile.allergens.join(", ").replaceAll("_"," "):"No listed allergen exclusions"));
  $("budget").textContent=money(profile.budget);
}
function buildProfile(){
  const container=$("profile-fields");container.replaceChildren();
  const field=(label,tag,value,options)=>{const l=el("label",null,label);const x=el(tag);if(options){for(const [v,t] of options){const op=el("option",null,t);op.value=v;x.append(op)}}x.value=value??"";l.append(x);container.append(l);return x};
  const city=field("Delivery city","select",profile.city,cities.map(x=>[x,x]));
  const diet=field("Diet","select",profile.diet,Object.entries(diets));
  const budget=field("Budget (₹)","input",profile.budget);budget.type="number";budget.min=1;budget.max=100000;
  const address=field("Delivery address","input",profile.address);
  const lat=field("Latitude (optional)","input",profile.lat);lat.type="number";lat.step="any";
  const lng=field("Longitude (optional)","input",profile.lng);lng.type="number";lng.step="any";
  const fs=el("fieldset");fs.append(el("legend",null,"Exclude allergens"));const al=el("div","checkboxes");allergyInputs(al,profile.allergens);fs.append(al);container.append(fs);
  return ()=>({city:city.value,diet:diet.value,budget:Number(budget.value),address:address.value,lat:lat.value?Number(lat.value):null,lng:lng.value?Number(lng.value):null,allergens:selected(al)});
}
let readProfile;
$("profile-btn").addEventListener("click",()=>{readProfile=buildProfile();$("profile-error").textContent="";$("profile-dialog").showModal()});
$("close-profile").addEventListener("click",()=>$("profile-dialog").close());
$("profile-form").addEventListener("submit",async e=>{
  e.preventDefault();
  try{await api("/api/profile",{method:"PUT",body:JSON.stringify(readProfile())});await loadProfile();await loadCart();$("approval").hidden=true;$("profile-dialog").close();}catch(e){$("profile-error").textContent=e.message}
});
async function loadCart(){if(token)renderCart(await api("/api/cart"));}
function renderCart(value){
  cart=value;const parent=$("cart-items");parent.replaceChildren();$("count").textContent=value.items.reduce((n,i)=>n+i.quantity,0);$("total").textContent=money(value.total);$("eta").textContent=value.items.length?value.eta_minutes+" min":"—";$("preview-btn").disabled=busy||!value.items.length;$("clear").hidden=!value.items.length;
  if(!value.items.length){const box=el("div","empty");box.append(el("span",null,"🛒"),el("strong",null,"Your cart is empty"),el("small",null,"Ask Genie to find something delicious."));parent.append(box);return;}
  for(const item of value.items){
    const d=item.dish,row=el("div","item"),left=el("div"),right=el("strong",null,money(item.subtotal));
    left.append(el("div","item-name",d.name),el("div","item-detail",d.veg_type==="veg"?"Vegetarian • "+d.eta_minutes+" min":d.veg_type+" • "+d.eta_minutes+" min"),el("div","item-detail","Listed allergens: "+(d.allergens.join(", ").replaceAll("_"," ")||"none")));
    const qty=el("div","quantity"),minus=el("button",null,"−"),plus=el("button",null,"+"),remove=el("button",null,"×");
    minus.type=plus.type=remove.type="button";minus.setAttribute("aria-label","Decrease "+d.name);plus.setAttribute("aria-label","Increase "+d.name);remove.setAttribute("aria-label","Remove "+d.name);
    minus.disabled=busy;plus.disabled=busy;remove.disabled=busy;
    // Cart buttons request actual authenticated operations, not fake local updates.
    minus.onclick=()=>adjust(item,item.quantity-1);plus.onclick=()=>adjust(item,item.quantity+1);remove.onclick=()=>send("Remove "+d.name);
    qty.append(minus,el("span",null,String(item.quantity)),plus,remove);left.append(qty);row.append(left,right);parent.append(row);
  }
}
async function adjust(item,n){if(busy)return;if(n<=0)return send("Remove "+item.dish.name);return send("Set quantity of "+item.dish.name+" to "+n)}
function scroll(){const m=$("messages");m.scrollTop=m.scrollHeight;}
function addUser(text){$("welcome")?.remove();const m=el("div","msg user");m.append(el("div","bubble",text));$("messages").append(m);scroll()}
function addAssistant(){const m=el("div","msg assistant"),body=el("div","content"),bubble=el("div","bubble","Working on it…"),trace=el("details","trace"),summary=el("summary",null,"Tool activity"),list=el("div","trace-list");trace.hidden=true;trace.open=true;trace.append(summary,list);body.append(trace,bubble);m.append(el("div","genie-avatar","✳"),body);$("messages").append(m);scroll();return {bubble,trace,list,summary,active:new Map(),count:0}}
function addNotice(text){const a=addAssistant();a.bubble.textContent=text}
function traceEvent(a,event){a.trace.hidden=false;if(event.type==="tool_start"){const line=el("div","tool-line"),icon=el("span",null,"…"),name=el("span",null,event.tool),ms=el("span","tool-time","");line.append(icon,name,ms);a.list.append(line);a.active.set(event.tool,{icon,ms});a.count++;a.summary.textContent=a.count+" tool call"+(a.count!==1?"s":"");}else{const item=a.active.get(event.tool);if(item){item.icon.textContent=event.ok?"✓":"!";item.icon.className=event.ok?"tool-ok":"tool-error";item.ms.textContent=event.ms+" ms"}}scroll()}
function showTracking(data){order=data;$("tracking").hidden=false;$("tracking-id").textContent=data.id;let stage=statusSteps.indexOf(data.status);$("tracking-steps").replaceChildren();if(data.status==="CANCELLED"){$("tracking-steps").append(el("div","track-step","Cancelled"))}else for(let i=0;i<statusSteps.length;i++){const s=el("div","track-step"+(i<=stage?" done":""));s.append(el("span","track-dot"),el("span",null,statusSteps[i].replaceAll("_"," ")));$("tracking-steps").append(s)}$("cancel-btn").hidden=!["PLACED","ACCEPTED"].includes(data.status)}
async function startTracking(id){
  if(trackingId===id&&trackingController)return;
  if(trackingController)trackingController.abort();
  trackingId=id;const controller=new AbortController();trackingController=controller;let pending="";
  try{
    const r=await fetch("/api/orders/"+id+"/events",{headers:{Authorization:"Bearer "+token},signal:controller.signal});
    if(!r.ok)throw Error("Tracking unavailable");
    const reader=r.body.getReader(),decoder=new TextDecoder();
    while(true){const {done,value}=await reader.read();if(done)break;pending+=decoder.decode(value,{stream:true});let i;
      while((i=pending.indexOf("\n\n"))>=0){
        const block=pending.slice(0,i);pending=pending.slice(i+2);
        if(!block.startsWith("data: "))continue;
        const event=JSON.parse(block.slice(6));if(event.type!=="order_status")continue;
        const changed=order&&order.status!==event.order.status;
        showTracking(event.order);
        if(changed)addNotice("Order update: "+event.order.status.replaceAll("_"," ").toLowerCase()+".");
      }
    }
  }catch(e){/* periodic polling below is the fallback if the stream disconnects. */}
  finally{if(trackingController===controller)trackingController=null;}
}
setInterval(async()=>{if(token&&order&&!trackingController&&!["DELIVERED","CANCELLED"].includes(order.status)){try{const updated=await api("/api/orders/"+order.id);if(updated.status!==order.status)addNotice("Order update: "+updated.status.replaceAll("_"," ").toLowerCase()+".");showTracking(updated)}catch{}}},5000);
$("cancel-btn").onclick=()=>send("Cancel order "+order.id);
function setBusy(isBusy){busy=isBusy;$("send").disabled=isBusy;$("confirm-btn").disabled=isBusy;$("decline-btn").disabled=isBusy;if(cart)renderCart(cart);}
async function send(message){
  const text=message.trim();if(!text||busy)return;if(!token){$("auth-dialog").showModal();return}
  $("chat-input").value="";$("approval").hidden=true;addUser(text);const a=addAssistant();setBusy(true);let buf="",completeText="",finished=false;
  try{
    const res=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:JSON.stringify({message:text})});
    if(res.status===401){signOut();return}if(!res.ok)throw Error("Chat could not connect.");
    const reader=res.body.getReader(),decoder=new TextDecoder();
    while(true){const {done,value}=await reader.read();if(done)break;buf+=decoder.decode(value,{stream:true});let at;
      while((at=buf.indexOf("\n\n"))>=0){const block=buf.slice(0,at);buf=buf.slice(at+2);if(!block.startsWith("data: "))continue;const e=JSON.parse(block.slice(6));
        if(e.type.startsWith("tool_"))traceEvent(a,e);
        else if(e.type==="text"){completeText+=e.delta;a.bubble.textContent=completeText;scroll()}
        else if(e.type==="done"){finished=true;a.bubble.textContent=e.reply;
          if(e.cart)renderCart(e.cart);if(e.order){showTracking(e.order);if(!["DELIVERED","CANCELLED"].includes(e.order.status))startTracking(e.order.id);}
          if(e.requires_confirmation){$("approval").hidden=false;$("approval-copy").textContent=e.outcome==="high_value_confirmation"?"Second confirmation required for this high-value order.":"Review your cart before ordering.";$("confirm-btn").textContent=e.outcome==="high_value_confirmation"?"Yes, confirm again":"Yes, confirm"}
          if(e.planner?.warning)addNotice(e.planner.warning);
          if($("voice-out").checked&&"speechSynthesis"in window){window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(e.reply);u.lang="en-IN";window.speechSynthesis.speak(u)}
          a.trace.open=false;scroll();
        }
      }
    }
    if(!finished)throw Error("The chat connection ended early. Please review the cart before retrying.");
  }catch(e){a.bubble.textContent=e.message}finally{setBusy(false);try{await loadCart()}catch{};$("chat-input").focus();scroll()}
}
$("chat-form").addEventListener("submit",e=>{e.preventDefault();send($("chat-input").value)});
$("chat-input").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send(e.target.value)}});
$("clear").onclick=()=>send("Clear my cart");$("preview-btn").onclick=()=>send("Preview cart");$("confirm-btn").onclick=()=>send("yes");$("decline-btn").onclick=()=>send("no");
document.querySelectorAll("[data-say]").forEach(b=>b.addEventListener("click",()=>send(b.dataset.say)));
$("new-chat").onclick=async()=>{if(busy||!token)return;try{await api("/api/chat/reset",{method:"POST"});window.location.reload()}catch(e){addNotice(e.message)}};
const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
if(!Speech){$("mic").hidden=true}else{$("mic").onclick=()=>{if(busy)return;voice=new Speech();voice.lang="en-IN";voice.interimResults=false;voice.onresult=e=>{$("chat-input").value=e.results[0][0].transcript;$("chat-input").focus()};voice.onerror=()=>addNotice("Voice input is unavailable. Please type your request.");voice.start()}};
(async()=>{try{const s=await api("/api/genie/status");$("mode").textContent=s.mode==="gemini"?"Gemini planner":"Local demo planner"}catch{$("mode").textContent="Disconnected"}
  if(token){try{await loadProfile();await loadCart();$("profile-btn").hidden=false;$("logout").hidden=false;}catch{sessionStorage.removeItem("twiggy-token");token=null;$("auth-dialog").showModal()}}else $("auth-dialog").showModal();
})();
