<?php
require_once 'common.php';
require_once __DIR__.'/lib/Storage.php';
use FppDonate\Storage;
require_once __DIR__.'/lib/Api.php';
use FppDonate\Api;
require_once __DIR__.'/lib/ActionForm.php';
use FppDonate\ActionForm;
use FppDonate\ActionRules;
$donateVerified = null;
$donateError = $donateSaved = '';
$donateConfig = null;
$donatePaired = false;
$donateCorrupt = false;
$donateCsrf = '';
$donateActions = $donateCatalog = $donateDraft = $donatePreview = null;
$donatePreviewed = false;
$donateHistory = null;
$donateRevision = null;
try {
    $donateStore = new Storage($settings['configDirectory']);
    $donateCsrf = $donateStore->csrf();
    if (($_SERVER['REQUEST_METHOD']??'GET')==='POST') {
        if (!is_string($_POST['donate_csrf']??null)||!hash_equals($donateCsrf,$_POST['donate_csrf'])) throw new \InvalidArgumentException('Invalid request. Reload the page.');
        $action=$_POST['donate_action']??'save';
        if ($action==='unpair') {
            if (($_POST['confirm_unpair']??null)!=='1') throw new \InvalidArgumentException('Confirm removal of local credentials.');
            try {$donateStore->removeCredentials();} catch (\Throwable $e) {throw new \InvalidArgumentException('Unable to remove local credentials. Check storage permissions and path.');}
            $donateSaved='Local credentials removed. Revoke the old credentials in Laravel before pairing again.';
        } elseif ($action==='pair') {
            if ($donateStore->credentials()!==null) throw new \InvalidArgumentException('Credentials already stored.');
            $code=$_POST['pairing_code']??null;
            if (!is_string($code)) throw new \InvalidArgumentException('Enter an eight-digit pairing code.');
            $server=$donateStore->config()['server_url'];
            $result=(new Api($server))->pair($code);
            try {$donateStore->storeCredentials($server,$result['controller_uuid'],$result['token']);} catch (\Throwable $e) {throw new \InvalidArgumentException('Pairing may have succeeded remotely but local storage failed. Check Laravel and revoke credentials before retrying.');}
            $donateSaved='Controller paired. Use Test Connection to verify authentication.';
        } elseif ($action==='verify') {
            $credential=$donateStore->credentials();
            if (!$credential) throw new \InvalidArgumentException('Pair the controller first.');
            $donateVerified=(new Api($donateStore->config()['server_url']))->verify($credential);
            $donateSaved='Controller authentication verified.';
        } elseif ($action==='save_actions' || $action==='preview_actions') {
            $draft=ActionForm::parse($_POST['actions_json']??null);
            $revision=ActionForm::revision($_POST['actions_revision']??null);
            if ($action==='save_actions') {
                $donateStore->saveActions($draft,$revision);
                $donateSaved=($draft['execute_enabled']??false)?'Donation actions saved. Command execution enabled for qualifying new demo donations.':'Donation actions saved. Command execution off (dry run).';
            } else {
                $donatePreview=ActionForm::preview($draft,$_POST);
                $donateDraft=$draft;
                $donateRevision=$revision;
                $donatePreviewed=true;
            }
        } elseif ($action==='save') {
        $environment=$_POST['environment']??null;
        if (!in_array($environment,['hosted','custom'],true)) throw new \InvalidArgumentException('Select a server environment.');
        $url=$environment==='hosted'?Storage::HOSTED:($_POST['server_url']??null);
        if (!is_string($url)) throw new \InvalidArgumentException('Invalid server URL.');
        $donateStore->save(isset($_POST['enabled']),$url);
        $donateSaved='Settings saved.';
        } else throw new \InvalidArgumentException('Invalid action.');
    }
} catch (\FppDonate\ApiException|\InvalidArgumentException $e) {$donateError=$e->getMessage();} catch (\Throwable $e) {$donateError='Storage unavailable. Check installation and permissions.';}
try {if (isset($donateStore)) {$donateConfig=$donateStore->config();}} catch (\Throwable $e) {$donateConfig=null; $donateError='Storage unavailable. Check installation and permissions.';}
if (isset($donateStore)) {
    try {$donateActions=$donateStore->actions(); $donateCatalog=ActionRules::catalog();} catch (\Throwable $e) {}
    try {$donateHistory=$donateStore->actionHistory();} catch (\Throwable $e) {}
    try {$donatePaired=$donateStore->credentials()!==null;} catch (\Throwable $e) {$donateCorrupt=true;}
}

$donateService = 'Unavailable or stopped';
$donateDetails = [];
try {
    $statusPath='/run/fpp-donate/status.json';
    if (!is_link($statusPath) && is_file($statusPath) && filesize($statusPath)<=1024) {
        $status=json_decode((string)file_get_contents($statusPath),true);
        $labels=['connecting'=>'Connecting to Reverb','subscribed'=>'WebSocket subscribed','starting'=>'Starting','disabled'=>'Idle — plugin disabled','unpaired'=>'Idle — not paired','storage_error'=>'Storage error','verified'=>'API authentication verified','rejected'=>'Authentication rejected','unavailable'=>'Server unavailable — retrying','invalid_response'=>'Invalid server response','stopped'=>'Stopped'];
        if (is_array($status) && is_int($status['updated_at']??null) && abs(time()-$status['updated_at'])<=30 && is_string($status['state']??null)) { $donateService=$labels[$status['state']]??'Unknown'; $donateDetails=$status; }
    }
} catch (\Throwable $e) {}
$donateEscape=static fn($v)=>htmlspecialchars($v,ENT_QUOTES,'UTF-8');
?>
<div class="container-fluid">
<div class="d-flex justify-content-between align-items-center mb-3"><h2>FPP Donate <small class="text-muted">0.13.0</small></h2><a class="btn btn-outline-secondary" href="https://github.com/PiSignage/fpp-plugin-donate" target="_blank" rel="noopener noreferrer">GitHub Repository</a></div>
<?php if ($donateError): ?><div class="alert alert-danger"><?= $donateEscape($donateError) ?></div><?php endif; ?>
<?php if ($donateSaved): ?><div class="alert alert-success"><?= $donateEscape($donateSaved) ?></div><?php endif; ?>
<div id="donateLiveStatus" class="card mb-3"><div class="card-header">Connection Status</div><div class="card-body"><p><strong>Plugin:</strong> <?= !$donateConfig?'Unavailable':($donateConfig['enabled']?'Enabled':'Disabled') ?></p><p><strong>Controller:</strong> <?= $donateCorrupt?'Credential recovery required':($donatePaired?($donateVerified?'Paired — verified in this request':'Credentials stored (not verified in this request)'):'Not paired') ?></p><p class="mb-0"><strong>Connection:</strong> <?= $donateEscape($donateService) ?> </p><p><strong>Connection uptime:</strong> <?= is_int($donateDetails['connected_at']??null)?gmdate('H:i:s',max(0,time()-$donateDetails['connected_at'])):'—' ?></p><p><strong>Last authentication:</strong> <?= is_int($donateDetails['last_authentication']??null)?max(0,time()-$donateDetails['last_authentication']).' seconds ago':'—' ?></p><p><strong>Automatic retries:</strong> <?= is_int($donateDetails['reconnections']??null)?$donateDetails['reconnections']:'—' ?></p><p><strong>Last synthetic test:</strong> <?= is_int($donateDetails['last_test_event']??null)?max(0,time()-$donateDetails['last_test_event']).' seconds ago':'—' ?></p><small class="text-muted">Updates every 5 seconds</small></div></div>
<script>(()=>{async function refresh(){try{const r=await fetch(location.href,{method:'GET',cache:'no-store',credentials:'same-origin',redirect:'error',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();const d=new DOMParser().parseFromString(await r.text(),'text/html');const n=d.getElementById('donateLiveStatus');if(!n)throw Error();document.getElementById('donateLiveStatus').replaceChildren(...n.childNodes);const history=d.getElementById('donateExecutionHistory'), local=document.getElementById('donateExecutionHistory');if(history&&local)local.replaceChildren(...history.childNodes);}catch(e){const el=document.getElementById('donateLiveStatus');el.textContent='Live status unavailable — retrying';}finally{setTimeout(refresh,5000);}}setTimeout(refresh,5000);})();</script>
<?php if ($donateConfig && $donateCsrf && !$donateCorrupt): ?>
<form method="post"><input type="hidden" name="donate_csrf" value="<?= $donateEscape($donateCsrf) ?>">
<div class="card mb-3"><div class="card-header">General Settings</div><div class="card-body">
<div class="form-check mb-3"><input class="form-check-input" type="checkbox" name="enabled" id="donateEnabled" <?= $donateConfig['enabled']?'checked':'' ?>><label class="form-check-label" for="donateEnabled">Enable FPP Donate</label></div>
<div class="form-group mb-3"><label for="donateEnvironment">Server environment</label><select class="form-control" id="donateEnvironment" name="environment"><option value="hosted" <?= $donateConfig['server_url']===Storage::HOSTED?'selected':'' ?>>Hosted platform (recommended)</option><option value="custom" <?= $donateConfig['server_url']!==Storage::HOSTED?'selected':'' ?>>Custom development server</option></select></div>
<div class="form-group mb-3"><label for="donateServer">Server URL</label><input class="form-control" type="url" id="donateServer" name="server_url" value="<?= $donateEscape($donateConfig['server_url']) ?>"><small class="form-text text-muted">HTTPS required. Custom servers must have a trusted certificate.</small></div>
<button class="btn btn-primary" type="submit">Save Settings</button></div></div></form>
<script>(()=>{const e=document.getElementById('donateEnvironment'),u=document.getElementById('donateServer');let custom=e.value==='custom'?u.value:'https://donate.test';function sync(){u.readOnly=e.value==='hosted';u.value=u.readOnly?'https://donate.fpp-zettle.co.uk':custom;}u.addEventListener('input',()=>{if(e.value==='custom')custom=u.value;});e.addEventListener('change',sync);sync();})();</script>
<?php endif; ?>
<div class="card mb-3"><div class="card-header">Controller Pairing</div><div class="card-body">
<?php if ($donateCsrf && ($donateConfig || $donateCorrupt)): ?>
<form method="post"><input type="hidden" name="donate_csrf" value="<?= $donateEscape($donateCsrf) ?>">
<?php if ($donateCorrupt): ?>
<div class="alert alert-warning">Stored credentials are invalid or unreadable. Recover by removing local credentials below. General settings are preserved.</div>
<?php elseif ($donatePaired): ?>
<p>Credentials stored. Background authentication runs when the plugin is enabled.</p>
<?php if ($donateVerified): ?><p><strong>Controller:</strong> <?= $donateEscape($donateVerified['name']) ?><br><strong>UUID:</strong> <?= $donateEscape($donateVerified['controller_uuid']) ?></p><?php endif; ?>
<button class="btn btn-primary" name="donate_action" value="verify">Test Connection</button>
<?php else: ?>
<p>Generate a pairing code in Laravel, then enter it below. Enable FPP administrative authentication and verify private storage is not web-accessible before pairing.</p>
<label for="donateCode">Pairing code</label><input id="donateCode" name="pairing_code" class="form-control mb-2" inputmode="numeric" pattern="[0-9]{8}" maxlength="8" autocomplete="off" required>
<button class="btn btn-primary" name="donate_action" value="pair">Pair Controller</button>
<?php endif; ?></form>
<?php if ($donatePaired || $donateCorrupt): ?>
<form method="post" class="mt-3 border rounded p-3">
<input type="hidden" name="donate_csrf" value="<?= $donateEscape($donateCsrf) ?>">
<p>Removing local credentials does not revoke them on Laravel. Revoke the old credentials in the web administration interface before pairing again.</p>
<div class="form-check mb-2"><input type="checkbox" class="form-check-input" id="donateConfirmUnpair" name="confirm_unpair" value="1" required><label class="form-check-label" for="donateConfirmUnpair">I confirm removal of local credentials.</label></div>
<button type="submit" class="btn btn-outline-danger" name="donate_action" value="unpair"><?= $donateCorrupt?'Remove invalid credentials':'Unpair Controller' ?></button>
</form>
<?php endif; ?>
<?php endif; ?></div></div>
<?php require __DIR__.'/lib/action_editor.php'; ?>
<?php require __DIR__.'/lib/action_history.php'; ?>
</div>
