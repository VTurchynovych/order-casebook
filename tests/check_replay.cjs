"use strict";
// Unit-test our local replay adapter in isolation. No browser, network or filesystem writes.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.join(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");
const html = read("demo.html");
const sections = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
assert.equal(sections.length, 3);
const ctx = vm.createContext(Object.create(null), {codeGeneration: {strings:false,wasm:false}});
const run = source=>vm.runInContext(source,ctx,{timeout:2000});
run(sections[0]);
run(sections[1]);
const transport = run("transport");
const words = run("words");
assert.equal(transport.local, true);
const source = read("web/locale.js");
assert.ok(source.includes("const words"));
assert.deepEqual(Object.keys(words.en).sort(),Object.keys(words.pl).sort());
assert.deepEqual(Object.keys(words.en.reason).sort(),Object.keys(words.pl.reason).sort());

async function validate(){
  const initial = (await transport.api("/api/cases")).cases;
  let frames=0, checks=0, reviews=0;
  assert.equal(initial.length, 12);
  for (let item of initial){
    for(let i=0;i<12;i++){
      frames++;
      const token={order:item.order_id,revision:item.revision,policy:item.policy};
      for (const language of [words.en,words.pl]){
        assert.equal(language.reason[item.reason].length,3);
        for (const field of [item.owner,item.item,item.decision,...item.events.flatMap(e=>[e.source,e.kind])])
          assert.ok(language[field],field);
      }
      for (const template of ["collected","in_transit","delivered"]){
        const args={...token,template,evidence:item.evidence};
        const expected=item.decision==="review"&&item.allowed.includes(template)?"review":"reject";
        assert.equal((await transport.api("/api/check",args)).verdict,expected);
        const wrong={...args,evidence:["store/OTHER"]};
        assert.equal((await transport.api("/api/check",wrong)).verdict,"reject");
        checks+=2;
      }
      if(item.decision!=="closed"){
        const action=item.decision==="review"?"reviewed":"escalated";
        const len=item.reviews.length;
        await transport.api("/api/review",{...token,action});
        const again=await transport.api("/api/review",{...token,action});
        assert.equal(again.reviews.length,len+1);
        assert.equal(again.current.action,action);
        reviews++;
      } else {
        await assert.rejects(transport.api("/api/review",{...token,action:"reviewed"}),/400/);
      }
      if(!item.next){
        await assert.rejects(transport.api("/api/advance",token),/400/);
        break;
      }
      const next=await transport.api("/api/advance",token);
      assert.equal(next.events.at(-1).kind,item.next);
      assert.equal(next.current,null);
      await assert.rejects(transport.api("/api/advance",token),/409/);
      item=next;
    }
  }
  assert.equal(frames,34);
  transport.reset();
  const fresh=(await transport.api("/api/cases")).cases;
  assert.ok(fresh.every(x=>x.current===null && x.reviews.length===0));
  assert.equal(fresh[0].reason,"unconfirmed");
  console.log({frames,checks,reviews,reset:true});
}
validate().catch(error=>{console.error(error);process.exitCode=1;});
