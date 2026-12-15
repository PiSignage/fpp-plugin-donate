<?php
require __DIR__.'/../lib/Storage.php';
use FppDonate\Storage;

$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(Throwable $e){check(true);return;}check(false);}
$d=sys_get_temp_dir().'/donate-reporting-'.bin2hex(random_bytes(8));mkdir($d,0700);$private=$d.'/fpp-plugin-donate-private';mkdir($private,0700);
$p=$private.'/action-executions.json';
try {
    $s=new Storage($d);
    $now=time();
    $r=['delivery_id'=>'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa','controller_uuid'=>'bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb','donation_uuid'=>'cccccccc-cccc-4ccc-cccc-cccccccccccc',
        'action_id'=>str_repeat('a',32),'command'=>'Start Playlist','started_at'=>$now-5,'expires_at'=>$now+25,'finished_at'=>$now-4,'state'=>'http_success','http_status'=>200];
    $id=$r['delivery_id'];
    $meta=['scope'=>str_repeat('d',64),'event_id'=>'eeeeeeee-eeee-4eee-eeee-eeeeeeeeeeee',
        'channel'=>'private-fpp.controller.'.$r['controller_uuid'].'.'.str_repeat('f',32).'.'.str_repeat('a',64),
        'ack_state'=>null,'ack_result'=>null];
    $journal=['version'=>1,'high_water'=>$now,'entries'=>[$r]];
    $write=static function(array $data) use($p): void {file_put_contents($p,json_encode($data));chmod($p,0600);};
    $write($journal);
    check($s->actionHistory()===[$r]);
    $journal['reports']=[$id=>$meta];$write($journal);
    $history=$s->actionHistory();
    check($history[0]['report_status']==='pending');
    check(!array_key_exists('channel',$history[0])&&!array_key_exists('scope',$history[0]));
    check(!str_contains(json_encode($history),$meta['channel']));
    $journal['reports'][$id]['ack_state']='attempting';$journal['reports'][$id]['ack_result']='accepted';$write($journal);
    check($s->actionHistory()[0]['report_status']==='pending');
    $journal['reports'][$id]['ack_state']='http_success';$write($journal);
    check($s->actionHistory()[0]['report_status']==='accepted');
    $journal['reports'][$id]['ack_result']='rejected';$write($journal);
    check($s->actionHistory()[0]['report_status']==='rejected');
    $journal['reports'][$id]=$meta;
    $journal['entries'][0]['started_at']=$now-86460;$journal['entries'][0]['finished_at']=$now-86459;$journal['entries'][0]['expires_at']=$now-86430;$write($journal);
    check($s->actionHistory()[0]['report_status']==='expired');
    $bad=$journal;$bad['reports'][$id]['scope']='bad';$write($bad);rejects(fn()=>$s->actionHistory());
    $bad=$journal;$bad['reports']['not-delivery']=$meta;$write($bad);rejects(fn()=>$s->actionHistory());
    $bad=$journal;$bad['reports'][$id]['ack_state']='http_error';$bad['reports'][$id]['ack_result']='accepted';$write($bad);rejects(fn()=>$s->actionHistory());
    $bad=$journal;$bad['reports']=null;$write($bad);rejects(fn()=>$s->actionHistory());
} finally {foreach(glob($private.'/*') as $f)unlink($f);rmdir($private);rmdir($d);}
echo "$n execution reporting history checks passed.\n";
