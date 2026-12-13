<?php
require __DIR__.'/../lib/Storage.php';require __DIR__.'/../lib/Api.php';
use FppDonate\Api;use FppDonate\Storage;
$n=0;function check($v){global $n;if(!$v)throw new RuntimeException('Failed check '.($n+1));$n++;}function reject($f){try{$f();}catch(Throwable $e){check(true);return;}check(false);}
$uuid='12345678-1234-1234-1234-123456789abc';$token=str_repeat('a',64);$server=Storage::HOSTED;$cred=['server_url'=>$server,'controller_uuid'=>$uuid,'token'=>$token];
$a=new Api($server,function($m,$u,$b,$t)use($server,$uuid,$token){check($m==='POST');check($u===$server.'/api/fpp/pair');check($b===['code'=>'12345678']);check($t===null);return [200,['controller_uuid'=>$uuid,'token'=>$token,'token_type'=>'Bearer']];});check($a->pair('12345678')===['controller_uuid'=>$uuid,'token'=>$token]);reject(fn()=>$a->pair('123'));
foreach([401,403,422,429,302,500] as $status)reject(fn()=>(new Api($server,fn()=>[$status,null]))->pair('12345678'));
foreach([null,[],['controller_uuid'=>$uuid,'token'=>'bad','token_type'=>'Bearer']] as $data)reject(fn()=>(new Api($server,fn()=>[200,$data]))->pair('12345678'));
$a=new Api($server,function($m,$u,$b,$t)use($server,$uuid,$token){check($m==='GET');check($u===$server.'/api/fpp/controller');check($b===null);check($t===$token);return [200,['controller_uuid'=>$uuid,'name'=>'Test','is_active'=>true]];});check($a->verify($cred)===['name'=>'Test','controller_uuid'=>$uuid]);reject(fn()=>$a->verify(array_replace($cred,['server_url'=>'https://other.test'])));reject(fn()=>$a->verify(array_replace($cred,['token'=>'bad'])));
foreach([['controller_uuid'=>'wrong','name'=>'Test','is_active'=>true],['controller_uuid'=>$uuid,'name'=>'Test','is_active'=>false],null] as $data)reject(fn()=>(new Api($server,fn()=>[200,$data]))->verify($cred));reject(fn()=>(new Api($server,fn()=>[401,null]))->verify($cred));echo "$n API checks passed.\n";
