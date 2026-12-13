<?php
require_once 'common.php';
require_once __DIR__.'/lib/Storage.php';
use FppDonate\Storage;
$donateError = $donateSaved = '';
$donateConfig = null;
$donatePaired = false;
$donateCsrf = '';
try {
    $donateStore = new Storage($settings['configDirectory']);
    $donateCsrf = $donateStore->csrf();
    if (($_SERVER['REQUEST_METHOD']??'GET')==='POST') {
        if (!is_string($_POST['donate_csrf']??null)||!hash_equals($donateCsrf,$_POST['donate_csrf'])) throw new \InvalidArgumentException('Invalid request. Reload the page.');
        $environment=$_POST['environment']??null;
        if (!in_array($environment,['hosted','custom'],true)) throw new \InvalidArgumentException('Select a server environment.');
        $url=$environment==='hosted'?Storage::HOSTED:($_POST['server_url']??null);
        if (!is_string($url)) throw new \InvalidArgumentException('Invalid server URL.');
        $donateStore->save(isset($_POST['enabled']),$url);
        $donateSaved='Settings saved.';
    }
} catch (\InvalidArgumentException $e) {$donateError=$e->getMessage();} catch (\Throwable $e) {$donateError='Storage unavailable. Check installation and permissions.';}
try {if (isset($donateStore)) {$donateConfig=$donateStore->config(); $donatePaired=$donateStore->credentials()!==null;}} catch (\Throwable $e) {$donateConfig=null; $donateError='Storage unavailable. Check installation and permissions.';}
$donateEscape=static fn($v)=>htmlspecialchars($v,ENT_QUOTES,'UTF-8');
?>
<div class="container-fluid">
<div class="d-flex justify-content-between align-items-center mb-3"><h2>FPP Donate <small class="text-muted">0.2.0</small></h2><a class="btn btn-outline-secondary" href="https://github.com/PiSignage/fpp-plugin-donate" target="_blank" rel="noopener noreferrer">GitHub Repository</a></div>
<?php if ($donateError): ?><div class="alert alert-danger"><?= $donateEscape($donateError) ?></div><?php endif; ?>
<?php if ($donateSaved): ?><div class="alert alert-success"><?= $donateEscape($donateSaved) ?></div><?php endif; ?>
<div class="card mb-3"><div class="card-header">Connection Status</div><div class="card-body"><p><strong>Plugin:</strong> <?= !$donateConfig?'Unavailable':($donateConfig['enabled']?'Enabled':'Disabled') ?></p><p><strong>Controller:</strong> <?= $donatePaired?'Credentials stored (not verified)':'Not paired' ?></p><p class="mb-0"><strong>Connection:</strong> Disconnected (service not installed)</p></div></div>
<?php if ($donateConfig && $donateCsrf): ?>
<form method="post"><input type="hidden" name="donate_csrf" value="<?= $donateEscape($donateCsrf) ?>">
<div class="card mb-3"><div class="card-header">General Settings</div><div class="card-body">
<div class="form-check mb-3"><input class="form-check-input" type="checkbox" name="enabled" id="donateEnabled" <?= $donateConfig['enabled']?'checked':'' ?>><label class="form-check-label" for="donateEnabled">Enable FPP Donate</label></div>
<div class="form-group mb-3"><label for="donateEnvironment">Server environment</label><select class="form-control" id="donateEnvironment" name="environment"><option value="hosted" <?= $donateConfig['server_url']===Storage::HOSTED?'selected':'' ?>>Hosted platform (recommended)</option><option value="custom" <?= $donateConfig['server_url']!==Storage::HOSTED?'selected':'' ?>>Custom development server</option></select></div>
<div class="form-group mb-3"><label for="donateServer">Server URL</label><input class="form-control" type="url" id="donateServer" name="server_url" value="<?= $donateEscape($donateConfig['server_url']) ?>"><small class="form-text text-muted">HTTPS required. Custom servers must have a trusted certificate.</small></div>
<button class="btn btn-primary" type="submit">Save Settings</button></div></div></form>
<script>(()=>{const e=document.getElementById('donateEnvironment'),u=document.getElementById('donateServer');let custom=e.value==='custom'?u.value:'https://donate.test';function sync(){u.readOnly=e.value==='hosted';u.value=u.readOnly?'https://donate.fpp-zettle.co.uk':custom;}u.addEventListener('input',()=>{if(e.value==='custom')custom=u.value;});e.addEventListener('change',sync);sync();})();</script>
<?php endif; ?>
<div class="card mb-3"><div class="card-header">Controller Pairing</div><div class="card-body"><p>Pairing will be available in the next stage.</p><input class="form-control mb-2" placeholder="Eight-digit pairing code" disabled><button class="btn btn-primary" disabled>Pair Controller</button></div></div></div>
