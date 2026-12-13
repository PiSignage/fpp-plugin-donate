<?php
require __DIR__.'/../lib/Storage.php';
use FppDonate\Storage;
$d=sys_get_temp_dir().'/donate-recovery-'.bin2hex(random_bytes(8));
mkdir($d,0700); $private=$d.'/fpp-plugin-donate-private';mkdir($private,0700);
$config=$d.'/plugin.fpp-plugin-donate.json';copy(__DIR__.'/../config/fpp-plugin-donate.json.example',$config);chmod($config,0600);
$p=$private.'/credentials.json';$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(Throwable $e){check(true);return;}check(false);}
try {
$s=new Storage($d);$uuid='12345678-1234-1234-1234-123456789abc';$token=str_repeat('a',64);
$s->save(true,Storage::HOSTED);$csrf=$s->csrf();$before=file_get_contents($config);
$s->removeCredentials();check($s->credentials()===null);
$s->storeCredentials(Storage::HOSTED,$uuid,$token);$s->removeCredentials();check(!file_exists($p));check($s->credentials()===null);check(file_get_contents($config)===$before);check($s->csrf()===$csrf);
$s->save(true,'https://donate.test');check($s->config()['server_url']==='https://donate.test');$s->storeCredentials('https://donate.test',$uuid,$token);check($s->credentials()['token']===$token);
file_put_contents($p,'{invalid');rejects(fn()=>$s->credentials());rejects(fn()=>$s->save(false,Storage::HOSTED));$s->removeCredentials();check($s->credentials()===null);check($s->config()['enabled']);
file_put_contents($p,'{}');chmod($p,0644);rejects(fn()=>$s->credentials());$s->removeCredentials();check(!file_exists($p));
symlink($config,$p);rejects(fn()=>$s->removeCredentials());check(is_link($p));check(is_file($config));unlink($p);
mkdir($p);rejects(fn()=>$s->removeCredentials());check(is_dir($p));rmdir($p);
$s->storeCredentials('https://donate.test',$uuid,str_repeat('b',64));check($s->credentials()['token']===str_repeat('b',64));check((fileperms($p)&0777)===0600);
echo "$n recovery checks passed.\n";
} finally {foreach(glob($private.'/*') as $f){if(is_dir($f)&&!is_link($f))rmdir($f);else unlink($f);}rmdir($private);unlink($config);rmdir($d);}
