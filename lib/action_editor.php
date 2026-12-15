<?php
// Included only in the existing FPP Donate administration page.
use FppDonate\ActionRules;
?>
<div class="card mb-3">
<div class="card-header">Donation Actions</div>
<div class="card-body">
<p class="text-muted">Configure local FPP commands by donation amount. One matching action is selected. Execution is optional and only new, verified demo donations can run commands.</p>
<?php if ($donateActions===null || $donateCatalog===null || !$donateCsrf): ?>
<div class="alert alert-warning">Action configuration is unavailable. Check private storage and permissions. Existing connection settings are unaffected.</div>
<?php else: ?>
<?php if ($donatePreviewed): ?>
<div class="alert alert-info" role="status">
<strong>Preview:</strong>
<?php if ($donatePreview): ?>
<?= $donateEscape($donatePreview['name']) ?> —
<?= $donateEscape($donatePreview['command']) ?> (priority <?= (int)$donatePreview['priority'] ?>).
Arguments: <code><?= $donateEscape(json_encode($donatePreview['args'],JSON_UNESCAPED_SLASHES)) ?></code>
<?php else: ?>
No matching action. Check the action toggles, currency and amount range.
<?php endif; ?>
No command was sent and changes have not been saved.
</div>
<?php endif; ?>
<form id="donateActionForm" method="post">
<input type="hidden" name="donate_csrf" value="<?= $donateEscape($donateCsrf) ?>">
<input type="hidden" name="actions_revision" value="<?= $donateEscape($donateRevision??ActionRules::revision($donateActions)) ?>">
<input type="hidden" name="actions_json" id="donateActionsJson">
<div class="form-check mb-2"><input type="checkbox" id="donateActionsEnabled" class="form-check-input"><label for="donateActionsEnabled" class="form-check-label">Enable donation action matching</label></div>
<div class="form-check mb-3"><input type="checkbox" id="donateActionsDemo" class="form-check-input"><label for="donateActionsDemo" class="form-check-label">Allow demo donations to match actions</label></div>
<div class="form-check mb-3"><input type="checkbox" id="donateActionsExecute" class="form-check-input"><label for="donateActionsExecute" class="form-check-label">Execute matched commands on this FPP controller</label><div class="small text-muted">Off = dry run. On = a qualifying demo donation can perform a real FPP action. Review presets and playlist settings before enabling.</div></div>
<p class="small text-muted">Amounts use currency minor units (GBP: 100 = £1.00). Ranges include both endpoints. Leave maximum blank for no limit. Higher priority wins; equal priorities use the first listed action.</p>
<div id="donateActionNotice" class="small text-muted mb-2" role="status"></div>
<div id="donateActionError" class="alert alert-danger" role="alert" hidden></div>
<div id="donateActionRows"></div>
<button id="donateAddAction" class="btn btn-outline-primary mb-3" type="button">Add Action</button>
<div class="border rounded p-3 mb-3">
<h5>Preview Match</h5>
<p class="small text-muted">Uses the current draft, including unsaved changes. A preview does not perform an FPP command.</p>
<div class="row">
<div class="col-md-5 mb-2"><label for="donatePreviewAmount">Amount (minor units)</label><input class="form-control" type="text" inputmode="numeric" maxlength="10" name="preview_amount" id="donatePreviewAmount" value="<?= $donateEscape($donatePreviewed?$_POST['preview_amount']:'100') ?>"></div>
<div class="col-md-4 mb-2"><label for="donatePreviewCurrency">Currency</label><input class="form-control" maxlength="3" id="donatePreviewCurrency" name="preview_currency" value="<?= $donateEscape($donatePreviewed?$_POST['preview_currency']:'GBP') ?>"></div>
<div class="col-md-3 mb-2"><div class="form-check mt-3"><input type="checkbox" class="form-check-input" id="donatePreviewDemo" name="preview_demo" value="1" <?= (!$donatePreviewed||isset($_POST['preview_demo']))?'checked':'' ?>><label for="donatePreviewDemo" class="form-check-label">Demo donation</label></div></div>
</div>
<button name="donate_action" value="preview_actions" class="btn btn-outline-secondary" type="submit">Preview Match</button>
</div>
<button name="donate_action" value="save_actions" class="btn btn-primary" type="submit">Save Actions</button>
</form>
<noscript><p class="alert alert-warning">JavaScript is required to edit actions.</p></noscript>
<script>
(()=>{
const initial=<?= json_encode($donateDraft??$donateActions,JSON_THROW_ON_ERROR|JSON_HEX_TAG|JSON_HEX_AMP|JSON_HEX_APOS|JSON_HEX_QUOT) ?>;
const catalog=<?= json_encode($donateCatalog,JSON_THROW_ON_ERROR|JSON_HEX_TAG|JSON_HEX_AMP|JSON_HEX_APOS|JSON_HEX_QUOT) ?>;
<?php require __DIR__.'/action_payload.js'; ?>
<?php require __DIR__.'/action_editor.js'; ?>
})();
</script>
<?php endif; ?>
</div></div>
