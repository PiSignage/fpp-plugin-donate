<?php
require __DIR__.'/../lib/Storage.php';
require __DIR__.'/../lib/ActionForm.php';
use FppDonate\Storage;
use FppDonate\ActionConfig;
use FppDonate\ActionForm;
use FppDonate\ActionRules;
$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(Throwable $e){check(true);return;}check(false);}
$d=sys_get_temp_dir().'/donate-execution-'.bin2hex(random_bytes(8));mkdir($d,0700);$private=$d.'/fpp-plugin-donate-private';mkdir($private,0700);
$p=$private.'/action-executions.json';
try {
    $s=new Storage($d);
    $legacy=$s->actions();
    check(!($legacy['execute_enabled']??false));
    $c=$legacy;$c['execute_enabled']=true;
    check(ActionForm::parse(json_encode($c))===$c);
    $s->saveActions($c,ActionRules::revision($legacy));
    check($s->actions()===$c);
    $c['execute_enabled']=false;
    $s->saveActions($c,ActionRules::revision($s->actions()));
    check($s->actions()===$c);
    $bad=$c;$bad['execute_enabled']='true';rejects(fn()=>ActionForm::parse(json_encode($bad)));
    $bad=$c;$bad['execute_enabled']=1;rejects(fn()=>ActionForm::parse(json_encode($bad)));
    check(!($s->actions()['execute_enabled']??false));
    check($s->actionHistory()===[]);
    $r=['delivery_id'=>'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa','controller_uuid'=>'bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb','donation_uuid'=>'cccccccc-cccc-4ccc-cccc-cccccccccccc',
        'action_id'=>str_repeat('a',32),'command'=>'Start Playlist','started_at'=>100,'expires_at'=>130,'finished_at'=>101,'state'=>'http_success','http_status'=>200];
    $journal=['version'=>1,'high_water'=>101,'entries'=>[$r]];
    file_put_contents($p,json_encode($journal));chmod($p,0600);
    check($s->actionHistory()===[$r]);
    $pending=$r;$pending['finished_at']=null;$pending['state']='attempting';$pending['http_status']=null;
    $journal['entries']=[$pending];file_put_contents($p,json_encode($journal));
    check($s->actionHistory()[0]['state']==='attempting');
    $unknown=$r;$unknown['state']='unknown';$unknown['http_status']=null;
    $journal['entries']=[$unknown];file_put_contents($p,json_encode($journal));
    check($s->actionHistory()[0]['state']==='unknown');
    $journal['entries']=[$r,$r];file_put_contents($p,json_encode($journal));rejects(fn()=>$s->actionHistory());
    $bad=$r;$bad['http_status']=404;$journal['entries']=[$bad];file_put_contents($p,json_encode($journal));rejects(fn()=>$s->actionHistory());
    $journal['entries']=[$r];file_put_contents($p,json_encode($journal));chmod($p,0644);rejects(fn()=>$s->actionHistory());chmod($p,0600);
    file_put_contents($p,'{');rejects(fn()=>$s->actionHistory());
    file_put_contents($p,str_repeat('x',262145));rejects(fn()=>$s->actionHistory());
    unlink($p);symlink('/dev/null',$p);rejects(fn()=>$s->actionHistory());unlink($p);
    $entries=[];
    for($i=1;$i<=25;$i++){
        $row=$r;$suffix=str_pad((string)$i,12,'0',STR_PAD_LEFT);
        $row['delivery_id']='aaaaaaaa-aaaa-4aaa-aaaa-'.$suffix;
        $row['donation_uuid']='cccccccc-cccc-4ccc-cccc-'.$suffix;
        $entries[]=$row;
    }
    $journal['entries']=$entries;file_put_contents($p,json_encode($journal));chmod($p,0600);
    $history=$s->actionHistory();check(count($history)===20);check($history[0]===$entries[24]);check($history[19]===$entries[5]);
} finally {foreach(glob($private.'/*') as $f)unlink($f);rmdir($private);rmdir($d);}
echo "$n action execution settings and history checks passed.\n";
