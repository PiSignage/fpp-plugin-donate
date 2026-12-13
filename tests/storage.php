<?php
require __DIR__.'/../lib/Storage.php';
use FppDonate\Storage;
$d=sys_get_temp_dir().'/donate-test-'.bin2hex(random_bytes(8));mkdir($d,0700);mkdir($d.'/fpp-plugin-donate-private',0700);
$p=$d.'/plugin.fpp-plugin-donate.json';copy(__DIR__.'/../config/fpp-plugin-donate.json.example',$p);chmod($p,0600);
$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(Throwable $e){check(true);return;}check(false);}
try{$s=new Storage($d);check(!$s->config()['enabled']);check($s->credentials()===null);$s->save(true,'https://donate.test/');check($s->config()['enabled']);check($s->config()['server_url']==='https://donate.test');check((fileperms($p)&0777)===0600);
foreach(['http://donate.test','https://user@donate.test','https://donate.test/path','https://donate.test?q=1','https://donate.test#x'] as $u)rejects(fn()=>$s->save(false,$u));
check($s->config()['enabled']);$csrf=$s->csrf();check(strlen($csrf)===64);check($csrf===$s->csrf());$uuid='12345678-1234-1234-1234-123456789abc';$token=str_repeat('a',64);rejects(fn()=>$s->storeCredentials('https://other.test',$uuid,$token));rejects(fn()=>$s->storeCredentials('https://donate.test',$uuid,'bad'));$s->storeCredentials('https://donate.test',$uuid,$token);check($s->credentials()['token']===$token);check((fileperms($d.'/fpp-plugin-donate-private/credentials.json')&0777)===0600);check(!str_contains(file_get_contents($p),$token));rejects(fn()=>$s->save(false,Storage::HOSTED));rejects(fn()=>$s->storeCredentials('https://donate.test',$uuid,$token));$s->save(false,'https://donate.test');check(!$s->config()['enabled']);check($s->credentials()['token']===$token);echo "$n storage checks passed.\n";
}finally{foreach(glob($d.'/fpp-plugin-donate-private/*') as $f)unlink($f);rmdir($d.'/fpp-plugin-donate-private');unlink($p);rmdir($d);}
