<?php
require_once 'common.php';
$donatePath = rtrim($settings['configDirectory'], '/') . '/plugin.fpp-plugin-donate.json';
$donateConfig = is_readable($donatePath) ? json_decode((string) file_get_contents($donatePath), true) : null;
$donateReady = is_array($donateConfig) && ($donateConfig['schema_version'] ?? null) === 1 && is_string($donateConfig['server_url'] ?? null);
?>
<div class="container-fluid">
    <div class="d-flex justify-content-between align-items-center mb-3">
        <h2>FPP Donate</h2>
        <a class="btn btn-outline-secondary" href="https://github.com/PiSignage/fpp-plugin-donate" target="_blank" rel="noopener noreferrer">GitHub Repository</a>
    </div>
    <div class="card mb-3">
        <div class="card-header">Installation Status</div>
        <div class="card-body">
            <p><strong>Version:</strong> 0.1.0</p>
            <p><strong>Configuration:</strong> <?= $donateReady ? 'Available' : 'Missing, unreadable or invalid' ?></p>
            <p><strong>Server:</strong> <?= htmlspecialchars($donateReady ? $donateConfig['server_url'] : 'Not configured', ENT_QUOTES, 'UTF-8') ?></p>
            <p><strong>Pairing:</strong> Not implemented yet</p>
            <p><strong>Background service:</strong> Not installed</p>
        </div>
    </div>
    <div class="alert alert-info">Plugin foundation installed. Configuration editing and controller pairing will be added in the next development stages.</div>
</div>
