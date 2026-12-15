// Build the positional FPP argument array without mutating the editor draft.
function prepareActionConfig(actions,catalog,enabled,demos,execute=false) {
    return {schema_version:1,enabled:enabled,demo_enabled:demos,execute_enabled:execute,actions:actions.map(a=>{
        const fields=catalog[a.command]?.args;
        if(!fields) throw Error('Choose a supported FPP command.');
        if(a.max_minor!==null&&a.max_minor<a.min_minor) throw Error('Maximum amount must be at least the minimum amount.');
        const args=a.args.slice();
        // Leave trailing optional fields absent. Interior optional gaps may use an explicit documented default.
        while(args.length&&args[args.length-1]===''&&fields[args.length-1]?.optional) args.pop();
        for(let i=0;i<args.length;i++){
            if(args[i]===''&&fields[i]?.optional){
                if(fields[i].default===undefined) throw Error('Fill earlier optional command arguments before later arguments.');
                args[i]=fields[i].default;
            }
        }
        // A required blank string (e.g. Effect Start model) is still positional.
        for(let i=args.length;i<fields.length;i++){
            if(!fields[i].optional) {
                if(!fields[i].allowBlanks) throw Error('Fill all required command arguments.');
                while(args.length<i) {
                    const def=fields[args.length].default;
                    if(def===undefined) throw Error('Fill earlier command arguments.');
                    args.push(def);
                }
                args.push('');
            }
        }
        return {...a,args};
    })};
}
if(typeof module==='object' && module.exports) module.exports=prepareActionConfig;
