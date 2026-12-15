// Optional developer-side JavaScript test; no dependencies beyond Node.js.
const assert=require('node:assert/strict');
const prepare=require('../lib/action_payload.js');
const catalog=require('../lib/action_commands.json');
const base={id:'a'.repeat(32),name:'Thank you',enabled:true,currency:'GBP',min_minor:100,max_minor:499,command:'Start Playlist',args:['Thank You'],priority:0};
let checks=0;
function check(changes,expected) {
    const a={...base,...changes}, snapshot=JSON.stringify(a);
    assert.deepEqual(prepare([a],catalog,true,true).actions[0].args,expected);
    assert.equal(JSON.stringify(a),snapshot);
    checks++;
}
check({},['Thank You']);
check({args:['Thank You','','','true']},['Thank You','false','false','true']);
check({args:['Thank You','','']},['Thank You']);
check({command:'Effect Start',args:['effect','1','true','false']},['effect','1','true','false','false','']);
check({command:'Effect Start',args:['effect','1','true','false','','Model']},['effect','1','true','false','false','Model']);
check({command:'Play Media',args:['clip.mp4','1','0','1']},['clip.mp4','1','0','1']);
check({command:'Play Media',args:['clip.mp4','1','0','1','HDMI','true']},['clip.mp4','1','0','1','HDMI','true']);
check({command:'SLED - Trigger Donation',args:[]},[]);
for(const changes of [
    {command:'Reboot',args:['true']},
    {command:'Play Media',args:['clip.mp4','1','0','1','','true']},
    {max_minor:99},
    {args:[]}
]){
    assert.throws(()=>prepare([{...base,...changes}],catalog,true,true));checks++;
}
const c=prepare([base],catalog,false,false);
assert.equal(c.enabled,false);assert.equal(c.demo_enabled,false);assert.equal(c.execute_enabled,false);checks++;
assert.equal(prepare([base],catalog,true,true,true).execute_enabled,true);checks++;
console.log(checks+' action payload checks passed.');
