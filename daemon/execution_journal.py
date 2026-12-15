"""Bounded, durable at-most-once attempt journal (no commands or credentials)."""
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

LIMIT = 256
REPORT_GRACE = 86400
REPORT_KEYS = {'scope','event_id','channel','ack_state','ack_result'}
MAX_BYTES = 262144
UUID = re.compile(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}')
STATES = {'attempting', 'http_success', 'http_error', 'unknown', 'expired', 'config_changed'}
KEYS = {'delivery_id','controller_uuid','donation_uuid','action_id','command','started_at','expires_at','finished_at','state','http_status'}

def valid_record(r):
    if not isinstance(r, dict) or set(r) != KEYS:
        return False
    if any(not isinstance(r[k],str) or not UUID.fullmatch(r[k]) for k in ('delivery_id','controller_uuid','donation_uuid')):
        return False
    if not isinstance(r['action_id'],str) or not re.fullmatch(r'[a-f0-9]{32}',r['action_id']):
        return False
    c=r['command']
    if not isinstance(c,str) or not c or len(c.encode('utf-8'))>100 or re.search(r'[\x00-\x1f\x7f]',c):
        return False
    if any(type(r[k]) is not int for k in ('started_at','expires_at')) or not 0 <= r['started_at'] < r['expires_at'] <= r['started_at']+35:
        return False
    if r['state'] not in STATES:
        return False
    if r['state']=='attempting':
        return r['finished_at'] is None and r['http_status'] is None
    if type(r['finished_at']) is not int or r['finished_at'] < r['started_at']:
        return False
    status=r['http_status']
    if r['state']=='http_success':
        return type(status) is int and 200<=status<=299
    if r['state']=='http_error':
        return type(status) is int and 300<=status<=599
    return status is None

def scope_for(identity):
    # Same credential-bound scope as ReplayLedger, never store the token.
    return hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()

def valid_report(record,report):
    if not isinstance(report,dict) or set(report)!=REPORT_KEYS:
        return False
    if not isinstance(report['scope'],str) or not re.fullmatch(r'[a-f0-9]{64}',report['scope']):
        return False
    if not isinstance(report['event_id'],str) or not UUID.fullmatch(report['event_id']):
        return False
    channel=report['channel']
    if not isinstance(channel,str) or not re.fullmatch(re.escape('private-fpp.controller.'+record['controller_uuid']+'.')+r'[a-f0-9]{32}\.[a-f0-9]{64}',channel):
        return False
    if report['ack_state'] is None:
        return report['ack_result'] is None
    return (report['ack_state'] in ('attempting',record['state']) and report['ack_result'] in ('accepted','rejected'))

def report_body(record,report):
    return {'event_id':report['event_id'],'delivery_id':record['delivery_id'],'channel':report['channel'],
            **{k:record[k] for k in ('action_id','command','started_at','finished_at','state','http_status')}}

def secure_file(file):
    s=os.fstat(file.fileno())
    if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode)!=0o600 or s.st_uid!=os.geteuid():
        raise ValueError('unsafe execution journal file')

class ExecutionJournal:
    def __init__(self,directory):
        self.directory=Path(directory)

    def _access(self,operation):
        directory=self.directory
        dfd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            s=os.fstat(dfd)
            if stat.S_IMODE(s.st_mode)!=0o700 or s.st_uid!=os.geteuid():
                raise ValueError('unsafe execution journal directory')
            with os.fdopen(os.open('execution.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=dfd),'rb+') as lock:
                secure_file(lock)
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                try:
                    fd=os.open('action-executions.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dfd)
                except FileNotFoundError:
                    data={'version':1,'high_water':0,'entries':[]}
                else:
                    with os.fdopen(fd,'rb') as file:
                        secure_file(file)
                        raw=file.read(MAX_BYTES+1)
                    if len(raw)>MAX_BYTES:
                        raise ValueError('oversized execution journal')
                    data=json.loads(raw)
                if (not isinstance(data,dict) or set(data) not in ({'version','high_water','entries'},{'version','high_water','entries','reports'}) or type(data['version']) is not int or data['version']!=1
                    or type(data['high_water']) is not int or data['high_water']<0 or not isinstance(data['entries'],list)
                    or len(data['entries'])>LIMIT or any(not valid_record(r) for r in data['entries'])
                    or len({r['delivery_id'] for r in data['entries']})!=len(data['entries'])
                    or len({(r['controller_uuid'],r['donation_uuid']) for r in data['entries']})!=len(data['entries'])):
                    raise ValueError('invalid execution journal')
                reports=data.get('reports',{})
                entries={r['delivery_id']:r for r in data['entries']}
                if not isinstance(reports,dict) or len(reports)>LIMIT or any(k not in entries or not valid_report(entries[k],v) for k,v in reports.items()):
                    raise ValueError('invalid execution report outbox')
                result,changed=operation(data)
                if changed:
                    raw=json.dumps(data,separators=(',',':'),ensure_ascii=True).encode()
                    if len(raw)>MAX_BYTES:
                        raise ValueError('oversized execution journal')
                    fd,name=tempfile.mkstemp(prefix='.execution-',dir=directory)
                    try:
                        with os.fdopen(fd,'wb') as file:
                            file.write(raw);file.flush();os.fsync(file.fileno())
                        os.replace(name,directory/'action-executions.json')
                        os.fsync(dfd)
                    finally:
                        if os.path.exists(name): os.unlink(name)
                return result
        finally:
            os.close(dfd)

    def reserve(self,event,action,now,report=None):
        record={k:event[k] for k in ('delivery_id','controller_uuid','donation_uuid','expires_at')}
        record.update(action_id=action['id'],command=action['command'],started_at=now,finished_at=None,state='attempting',http_status=None)
        if not valid_record(record) or (report is not None and not valid_report(record,report)):
            raise ValueError('invalid execution reservation')
        def operation(data):
            if now<data['high_water']:
                raise ValueError('clock rollback')
            entries=data['entries']
            if any(r['delivery_id']==record['delivery_id'] or (r['controller_uuid'],r['donation_uuid'])==(record['controller_uuid'],record['donation_uuid']) for r in entries):
                return False,False
            reports=data.get('reports',{})
            if len(entries)>=LIMIT:
                # Keep valid deliveries and unsent reports for the current pairing.
                def evictable(r):
                    if now<r['expires_at']:
                        return False
                    meta=reports.get(r['delivery_id'])
                    return (meta is None or meta['ack_state']==r['state'] or now>=r['expires_at']+REPORT_GRACE
                            or (report is not None and meta['scope']!=report['scope']))
                index=next((i for i,r in enumerate(entries) if evictable(r)),None)
                if index is None:
                    raise ValueError('execution journal full; pending reports retained')
                removed=entries.pop(index)
                reports.pop(removed['delivery_id'],None)
            entries.append(record)
            if report is not None:
                data.setdefault('reports',{})[record['delivery_id']]=dict(report)
            data['high_water']=now
            return True,True
        return self._access(operation)

    def finish(self,delivery_id,state,http_status,now):
        def operation(data):
            for r in data['entries']:
                if r['delivery_id']==delivery_id:
                    if r['state']!='attempting':
                        raise ValueError('execution already finished')
                    r.update(state=state,http_status=http_status,finished_at=max(now,r['started_at']))
                    if state=='attempting' or not valid_record(r):
                        raise ValueError('invalid execution result')
                    data['high_water']=max(now,data['high_water'])
                    return None,True
            raise ValueError('execution reservation unavailable')
        self._access(operation)


    def pending_reports(self,scope,now,limit=16):
        """Return snapshots for this credential only. Never execute a command."""
        def operation(data):
            reports=data.get('reports',{})
            pending=[]
            for r in data['entries']:
                meta=reports.get(r['delivery_id'])
                if (meta is not None and meta['scope']==scope and meta['ack_state']!=r['state']
                        and now<r['expires_at']+REPORT_GRACE):
                    pending.append(report_body(r,meta))
                    if len(pending)>=limit:
                        break
            return pending,False
        return self._access(operation)

    def acknowledge_report(self,scope,delivery_id,state,accepted):
        """Acknowledge exactly the submitted snapshot; preserve any newer result."""
        def operation(data):
            meta=data.get('reports',{}).get(delivery_id)
            r=next((r for r in data['entries'] if r['delivery_id']==delivery_id),None)
            if meta is None or r is None or meta['scope']!=scope or r['state']!=state:
                return False,False
            if meta['ack_state']==state:
                return True,False
            meta.update(ack_state=state,ack_result='accepted' if accepted else 'rejected')
            return True,True
        return self._access(operation)
