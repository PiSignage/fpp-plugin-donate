<?php
require __DIR__.'/../lib/Storage.php';
require __DIR__.'/../lib/ActionForm.php';
use FppDonate\Storage;
use FppDonate\ActionRules;
use FppDonate\ActionForm;
use FppDonate\ActionConfig;

$n=0;
function check($ok){global $n;if(!$ok)throw new RuntimeException('Check failed: '.($n+1));$n++;}
function rejects($fn){try{$fn();}catch(InvalidArgumentException $e){check(true);return;}check(false);}
$fixture=json_decode(file_get_contents(__DIR__.'/action_matching.json'),true,32,JSON_THROW_ON_ERROR);
$c=$fixture['config'];
check(ActionForm::parse(json_encode($c))===$c);
foreach ($fixture['cases'] as $case) {
    $config=array_replace($c,$case['changes']);
    check((ActionRules::match($config,$case['amount'],$case['currency'],$case['demo'])['id']??null)===$case['expected']);
}
foreach ([
    ['command'=>'Reboot','args'=>['true']],
    ['command'=>'URL','args'=>['https://example.com']],
    ['args'=>[]],
    ['args'=>['']],
    ['args'=>['Thank You','-1']],
    ['args'=>['Thank You','101']],
    ['args'=>['Thank You','0','0','yes']],
    ['args'=>['Thank You','0','0','true','extra']],
] as $changes) {
    $bad=$c;$bad['actions'][0]=array_replace($bad['actions'][0],$changes);
    rejects(fn()=>ActionForm::parse(json_encode($bad)));
}
foreach ([null,'{','null','[]',str_repeat('x',65537)] as $json) rejects(fn()=>ActionForm::parse($json));
rejects(fn()=>ActionRules::match($c,0,'GBP',true));
rejects(fn()=>ActionRules::match($c,500,'gbp',true));
check(ActionForm::preview($c,['preview_amount'=>'100','preview_currency'=>'GBP','preview_demo'=>'1'])['id']===$c['actions'][0]['id']);
rejects(fn()=>ActionForm::preview($c,['preview_amount'=>'1.00','preview_currency'=>'GBP']));
rejects(fn()=>ActionForm::preview($c,['preview_amount'=>'4294967296','preview_currency'=>'GBP']));
rejects(fn()=>ActionForm::revision(null));
check(ActionForm::revision(ActionRules::revision($c))===ActionRules::revision($c));

$d=sys_get_temp_dir().'/donate-rules-'.bin2hex(random_bytes(8));mkdir($d,0700);$private=$d.'/fpp-plugin-donate-private';mkdir($private,0700);
try {
    $s=new Storage($d);
    $revision=ActionRules::revision($s->actions());
    $s->saveActions($c,$revision);
    check($s->actions()===$c);
    $modified=$c;$modified['enabled']=false;
    rejects(fn()=>$s->saveActions($modified,$revision));
    check($s->actions()===$c);
    $s->saveActions($modified,ActionRules::revision($c));check($s->actions()===$modified);
} finally {foreach(glob($private.'/*') as $f)unlink($f);rmdir($private);rmdir($d);}
echo "$n action matching and editor checks passed.\n";
