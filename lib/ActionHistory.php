<?php
namespace FppDonate;

/** Read-only bounded view of the daemon's atomic attempt journal. */
final class ActionHistory {
    public static function read(string $directory): array {
        $path=$directory.'/action-executions.json';
        clearstatcache(true,$path);
        if (!file_exists($path)&&!is_link($path)) return [];
        if (is_link($path)||!is_file($path)||(fileperms($path)&0777)!==0600||filesize($path)>262144)
            throw new \RuntimeException('Invalid execution journal file.');
        $raw=file_get_contents($path,false,null,0,262145);
        if (!is_string($raw)||strlen($raw)>262144) throw new \RuntimeException('Invalid execution journal size.');
        $data=json_decode($raw,true,32,JSON_THROW_ON_ERROR);
        if (!is_array($data)||count($data)!==(array_key_exists('reports',$data)?4:3)||array_diff(array_keys($data),['version','high_water','entries','reports'])||($data['version']??null)!==1||!is_int($data['high_water']??null)||$data['high_water']<0||
            !is_array($data['entries']??null)||!array_is_list($data['entries'])||count($data['entries'])>256)
            throw new \RuntimeException('Invalid execution journal.');
        $keys=['delivery_id','controller_uuid','donation_uuid','action_id','command','started_at','expires_at','finished_at','state','http_status'];
        $ids=[];$donations=[];
        foreach ($data['entries'] as $r) {
            if (!is_array($r)||count($r)!==count($keys)||array_diff($keys,array_keys($r))) throw new \RuntimeException('Invalid journal record.');
            foreach (['delivery_id','controller_uuid','donation_uuid'] as $key) {
                if (!is_string($r[$key])||!preg_match('/\A[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\z/',$r[$key])) throw new \RuntimeException('Invalid journal identifier.');
            }
            $donation=$r['controller_uuid'].':'.$r['donation_uuid'];
            if (isset($ids[$r['delivery_id']])||isset($donations[$donation])) throw new \RuntimeException('Duplicate journal record.');
            $ids[$r['delivery_id']]=true;$donations[$donation]=true;
            if (!is_string($r['action_id'])||!preg_match('/\A[a-f0-9]{32}\z/',$r['action_id'])||!is_string($r['command'])||
                $r['command']===''||strlen($r['command'])>100||preg_match('/[\x00-\x1f\x7f]/',$r['command'])||
                !is_int($r['started_at'])||!is_int($r['expires_at'])||$r['started_at']<0||$r['expires_at']<=$r['started_at']||$r['expires_at']-$r['started_at']>35||
                !in_array($r['state'],['attempting','http_success','http_error','unknown','expired','config_changed'],true))
                throw new \RuntimeException('Invalid journal fields.');
            if ($r['state']==='attempting') {
                if ($r['finished_at']!==null||$r['http_status']!==null) throw new \RuntimeException('Invalid reserved attempt.');
                continue;
            }
            if (!is_int($r['finished_at'])||$r['finished_at']<$r['started_at']) throw new \RuntimeException('Invalid completion time.');
            $status=$r['http_status'];
            $valid=match($r['state']) {
                'http_success'=>is_int($status)&&$status>=200&&$status<=299,
                'http_error'=>is_int($status)&&$status>=300&&$status<=599,
                default=>$status===null,
            };
            if (!$valid) throw new \RuntimeException('Invalid HTTP result.');
        }
        // Backwards-compatible: old DE attempts have no reporting metadata.
        $reports=array_key_exists('reports',$data)?$data['reports']:[];
        if (!is_array($reports)||count($reports)>256) throw new \RuntimeException('Invalid report outbox.');
        $states=[];
        foreach ($data['entries'] as &$r) {
            $id=$r['delivery_id'];
            if (!array_key_exists($id,$reports)) continue;
            $meta=$reports[$id];
            if (!is_array($meta)||count($meta)!==5||array_diff(['scope','event_id','channel','ack_state','ack_result'],array_keys($meta))||
                !is_string($meta['scope'])||!preg_match('/\A[a-f0-9]{64}\z/',$meta['scope'])||
                !is_string($meta['event_id'])||!preg_match('/\A[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\z/',$meta['event_id'])||
                !is_string($meta['channel'])||!preg_match('/\A'.preg_quote('private-fpp.controller.'.$r['controller_uuid'].'.','/').'[a-f0-9]{32}\.[a-f0-9]{64}\z/',$meta['channel'])||
                ($meta['ack_state']===null ? $meta['ack_result']!==null : (!in_array($meta['ack_state'],['attempting',$r['state']],true)||!in_array($meta['ack_result'],['accepted','rejected'],true))))
                throw new \RuntimeException('Invalid report metadata.');
            $states[$id]=true;
            // Never expose the channel, credential fingerprint, or other report metadata.
            $r['report_status']=$meta['ack_state']===$r['state']?$meta['ack_result']:(time()>=$r['expires_at']+86400?'expired':'pending');
        }
        unset($r);
        if (count($states)!==count($reports)) throw new \RuntimeException('Orphaned report metadata.');
        return array_slice(array_reverse($data['entries']),0,20);
    }
}
