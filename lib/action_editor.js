const byId=id=>document.getElementById(id);
const form=byId('donateActionForm'), rows=byId('donateActionRows'), error=byId('donateActionError');
const enabled=byId('donateActionsEnabled'), demos=byId('donateActionsDemo'), execute=byId('donateActionsExecute');
let actions=initial.actions, available=null;
const optionCache=new Map();
let domId=0;
function el(tag,cls,text) {
    const node=document.createElement(tag);
    if(cls) node.className=cls;
    if(text!==undefined) node.textContent=text;
    return node;
}
function option(select,value,label) {
    const node=el('option','',label); node.value=value; select.append(node);
}
function control(parent,label,input,width='col-md-4') {
    const box=el('div',width+' mb-2'), cap=el('label','',label);
    input.id='donateRuleField'+(++domId); cap.htmlFor=input.id;
    box.append(cap,input); parent.append(box); return input;
}
function input(value,onInput,type='text',attrs={}) {
    const node=el('input','form-control'); node.type=type;
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    node.value=value??'';
    node.addEventListener('input',()=>onInput(type==='number'?(node.value===''?null:node.valueAsNumber):node.value));
    return node;
}
function checkbox(parent,label,checked,onChange) {
    const box=el('div','form-check mb-2'), node=el('input','form-check-input'), cap=el('label','form-check-label',label);
    node.type='checkbox'; node.checked=checked; node.id='donateRuleField'+(++domId); cap.htmlFor=node.id;
    node.addEventListener('change',()=>onChange(node.checked));
    box.append(node,cap); parent.append(box);
}
function button(label,cls,handler) {
    const b=el('button','btn btn-sm '+cls,label); b.type='button'; b.onclick=handler; return b;
}
function showError(message) {error.hidden=!message; error.textContent=message;}
async function localJson(path) {
    const r=await fetch('/'+path,{credentials:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(5000)});
    if(!r.ok) throw Error('FPP API unavailable');
    const raw=await r.text();
    if(raw.length>1000000) throw Error('FPP response too large');
    return JSON.parse(raw);
}
function fillChoices(input,field,container) {
    // Only paths embedded in the reviewed command catalog can be fetched.
    if(!field.contentListUrl) return;
    const path=field.contentListUrl;
    const list=el('datalist'); list.id='donateRuleOptions'+(++domId); input.setAttribute('list',list.id);
    container.append(list);
    if(!optionCache.has(path)) optionCache.set(path,localJson(path).then(data=>{
        if(!Array.isArray(data)) return [];
        return data.map(x=>typeof x==='string'?x:(x&&typeof x.name==='string'?x.name:(x&&typeof x.value==='string'?x.value:null)))
            .filter(x=>typeof x==='string'&&x.length<=256).slice(0,2000);
    }).catch(()=>[]));
    optionCache.get(path).then(values=>{for(const value of values) option(list,value,value);});
}
function renderArgs(action,row) {
    const fields=catalog[action.command]?.args;
    if(!fields) {
        row.append(el('p','text-danger','Unsupported stored command. Choose a supported command before saving.'));
        return;
    }
    if(catalog[action.command].description) row.append(el('p','small text-muted',catalog[action.command].description));
    const grid=el('div','row'); row.append(grid);
    fields.forEach((field,i)=>{
        const title=field.description+(field.optional?' (optional)':'');
        const value=action.args[i]??'';
        const update=v=>{while(action.args.length<=i)action.args.push(''); action.args[i]=String(v??'');};
        let node;
        if(field.type==='bool') {
            node=el('select','form-control');
            option(node,'',field.optional?'Use FPP default':'Select…');
            option(node,'true','Yes'); option(node,'false','No');
            node.value=value; node.required=!field.optional;
            node.addEventListener('change',()=>update(node.value));
        } else {
            // Store strings even for numeric command arguments (FPP positional arguments).
            node=input(value,update,field.type==='int'?'number':'text',
                field.type==='int'?{min:field.min??-2147483648,max:field.max??2147483647,step:1}:{maxlength:256});
            node.required=!field.optional&&!field.allowBlanks;
            if(field.contentListUrl) fillChoices(node,field,row);
        }
        if(field.default!==undefined) node.title='FPP default: '+field.default;
        control(grid,title,node);
    });
}
function render() {
    rows.replaceChildren();
    if(!actions.length) rows.append(el('p','text-muted','No actions configured.'));
    actions.forEach((a,index)=>{
        const card=el('div','border rounded p-3 mb-3'), head=el('div','d-flex justify-content-between align-items-center flex-wrap mb-2');
        const heading=el('strong','','Action '+(index+1)), buttons=el('div','d-flex gap-2');
        if(index>0) buttons.append(button('Move up','btn-outline-secondary',()=>{[actions[index-1],actions[index]]=[a,actions[index-1]];render();}));
        if(index<actions.length-1) buttons.append(button('Move down','btn-outline-secondary',()=>{[actions[index],actions[index+1]]=[actions[index+1],a];render();}));
        buttons.append(button('Remove','btn-outline-danger',()=>{if(confirm('Remove this action from the draft?')){actions.splice(index,1);render();}}));
        head.append(heading,buttons); card.append(head);
        checkbox(card,'Enabled',a.enabled,v=>a.enabled=v);
        const grid=el('div','row'); card.append(grid);
        control(grid,'Action name',input(a.name,v=>a.name=v,'text',{required:'',maxlength:100}), 'col-md-8');
        control(grid,'Priority',input(a.priority,v=>a.priority=v,'number',{required:'',min:0,max:10000,step:1}));
        const cur=input(a.currency,v=>a.currency=v.toUpperCase(),'text',{required:'',maxlength:3,pattern:'[A-Z]{3}'});
        cur.addEventListener('input',()=>cur.value=cur.value.toUpperCase());
        control(grid,'Currency',cur);
        control(grid,'Minimum amount',input(a.min_minor,v=>a.min_minor=v,'number',{required:'',min:1,max:4294967295,step:1}));
        control(grid,'Maximum amount (optional)',input(a.max_minor,v=>a.max_minor=v,'number',{min:1,max:4294967295,step:1}));
        const select=el('select','form-control'); select.required=true;
        if(!Object.hasOwn(catalog,a.command)) option(select,a.command,a.command+' (unsupported)');
        for(const cmd of Object.keys(catalog).sort()) {
            option(select,cmd,cmd+(available&&!available.has(cmd)?' (not reported by FPP)':''));
        }
        select.value=a.command;
        const argsRow=el('div','mt-2');
        select.addEventListener('change',()=>{a.command=select.value;a.args=[];argsRow.replaceChildren();renderArgs(a,argsRow);});
        control(grid,'FPP command',select,'col-12'); card.append(argsRow); renderArgs(a,argsRow);
        rows.append(card);
    });
    byId('donateAddAction').disabled=actions.length>=100;
}
enabled.checked=initial.enabled; demos.checked=initial.demo_enabled; execute.checked=initial.execute_enabled===true;
byId('donateAddAction').onclick=()=>{
    if(actions.length>=100) return;
    const bytes=crypto.getRandomValues(new Uint8Array(16));
    const id=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');
    actions.push({id,name:'',enabled:true,currency:'GBP',min_minor:100,max_minor:null,command:'Start Playlist',args:[],priority:0});
    render();
};
form.addEventListener('submit',e=>{
    showError('');
    try {
        const config=prepareActionConfig(actions,catalog,enabled.checked,demos.checked,execute.checked);
        if(e.submitter?.value==='preview_actions') {
            const amount=byId('donatePreviewAmount'),currency=byId('donatePreviewCurrency');
            if(!/^[1-9][0-9]{0,9}$/.test(amount.value)||Number(amount.value)>4294967295||!/^[A-Z]{3}$/.test(currency.value)) throw Error('Enter a valid preview amount and three-letter uppercase currency.');
        }
        const json=JSON.stringify(config);
        if(new TextEncoder().encode(json).length>65536) throw Error('Action configuration is too large.');
        byId('donateActionsJson').value=json;
    } catch(err){e.preventDefault();showError(err.message);}
});
render();
localJson('api/commands').then(data=>{
    if(!Array.isArray(data)) throw Error();
    available=new Set(data.filter(c=>c&&typeof c.name==='string').map(c=>c.name));
    byId('donateActionNotice').textContent='FPP command list checked. Only supported display commands are offered; commands not reported by FPP are marked.';
    // Update labels without replacing fields while an administrator may be typing.
    rows.querySelectorAll('select').forEach(select=>{
        for(const opt of select.options) if(Object.hasOwn(catalog,opt.value)) opt.textContent=opt.value+(available.has(opt.value)?'':' (not reported by FPP)');
    });
}).catch(()=>{byId('donateActionNotice').textContent='FPP command list unavailable; using the reviewed command catalog. Verify commands on your controller before execution is enabled.';});
