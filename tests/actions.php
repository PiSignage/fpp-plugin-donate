<?php
require __DIR__.'/../lib/Storage.php';
use FppDonate\Storage;
use FppDonate\ActionConfig;
$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(Throwable $e){check(true);return;}check(false);}
$d=sys_get_temp_dir().'/donate-actions-'.bin2hex(random_bytes(8));mkdir($d,0700);$private=$d.'/fpp-plugin-donate-private';mkdir($private,0700);
$p=$private.'/actions.json';
try {
$s=new Storage($d);$c=$s->actions();check($c===ActionConfig::defaults());check(!$c['enabled']);check(!$c['demo_enabled']);check(!file_exists($p));
$a=['id'=>str_repeat('a',32),'name'=>'Thank you','enabled'=>true,'currency'=>'GBP','min_minor'=>100,'max_minor'=>499,'command'=>'Start Playlist','args'=>['Thank You',''],'priority'=>10];
$c['actions']=[$a];$s->saveActions($c);check($s->actions()===$c);check((fileperms($p)&0777)===0600);check((new Storage($d))->actions()===$c);
foreach (['schema_version'=>2,'enabled'=>1,'demo_enabled'=>'false','actions'=>['bad']] as $k=>$v) {$bad=$c;$bad[$k]=$v;rejects(fn()=>$s->saveActions($bad));}
foreach (['id'=>'bad','name'=>' ','enabled'=>1,'currency'=>'gbp','min_minor'=>0,'max_minor'=>99,'command'=>"bad\ncommand",'args'=>[1],'priority'=>-1] as $k=>$v) {$bad=$c;$bad['actions'][0][$k]=$v;rejects(fn()=>$s->saveActions($bad));}
$bad=$c;$bad['actions'][]=$a;rejects(fn()=>$s->saveActions($bad));$bad=$c;$bad['extra']=true;rejects(fn()=>$s->saveActions($bad));check($s->actions()===$c);
$c['actions'][0]['max_minor']=null;$s->saveActions($c);check($s->actions()===$c);
chmod($p,0644);rejects(fn()=>$s->actions());chmod($p,0600);file_put_contents($p,'bad');rejects(fn()=>$s->actions());$s->saveActions($c);check($s->actions()===$c);
unlink($p);symlink('/dev/null',$p);rejects(fn()=>$s->actions());rejects(fn()=>$s->saveActions($c));check(is_link($p));unlink($p);check($s->actions()===ActionConfig::defaults());
echo "$n action configuration checks passed.\n";
} finally {foreach(glob($private.'/*') as $f)unlink($f);rmdir($private);rmdir($d);}
