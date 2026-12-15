<div class="card mb-3" id="donateExecutionHistory">
<div class="card-header">Recent Action Attempts</div>
<div class="card-body">
<p class="small text-muted">Last 20 recorded attempts on this controller (UTC). HTTP success confirms the API responded successfully, not that the playlist finished. Command attempts are never retried. Only result reporting is retried.</p>
<?php if ($donateHistory===null): ?>
<div class="alert alert-warning mb-0">Action history is unavailable. Check private storage and permissions. A damaged journal prevents new command attempts.</div>
<?php elseif (!$donateHistory): ?>
<p class="mb-0 text-muted">No command attempts recorded yet.</p>
<?php else: ?>
<div class="table-responsive"><table class="table table-sm mb-0">
<thead><tr><th>Attempted (UTC)</th><th>Command</th><th>Result</th><th>Laravel report</th><th>Delivery ID</th></tr></thead>
<tbody>
<?php foreach ($donateHistory as $attempt):
    $labels=['attempting'=>['warning','Attempt started — result not recorded'],'http_success'=>['success','HTTP success'],'http_error'=>['danger','HTTP error'],'unknown'=>['warning','Outcome unknown — not retried'],'expired'=>['secondary','Expired — not sent'],'config_changed'=>['secondary','Settings changed — not sent']];
    [$color,$label]=$labels[$attempt['state']];
    $reportLabels=['accepted'=>['success','Reported'],'rejected'=>['danger','Rejected'],'expired'=>['secondary','Report expired'],'pending'=>['warning','Pending']];
    [$reportColor,$reportLabel]=$reportLabels[$attempt['report_status']??'']??['secondary','Not tracked (older attempt)'];
?>
<tr><td class="text-nowrap"><?= $donateEscape(gmdate('Y-m-d H:i:s',$attempt['started_at'])) ?></td>
<td><?= $donateEscape($attempt['command']) ?></td>
<td><span class="badge bg-<?= $color ?>"><?= $donateEscape($label) ?><?= $attempt['http_status']===null?'':' ('.(int)$attempt['http_status'].')' ?></span></td>
<td><span class="badge bg-<?= $reportColor ?>"><?= $donateEscape($reportLabel) ?></span></td>
<td><code><?= $donateEscape($attempt['delivery_id']) ?></code></td></tr>
<?php endforeach; ?>
</tbody></table></div>
<?php endif; ?>
<small class="text-muted">Refreshes with connection status.</small>
</div></div>
