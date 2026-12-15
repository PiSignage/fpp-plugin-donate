"""Bounded, durable at-most-once attempt journal (no commands or credentials)."""
import fcntl
import json
import os
import re
import stat
import tempfile
from pathlib import Path

LIMIT = 256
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
                if (not isinstance(data,dict) or set(data)!={'version','high_water','entries'} or type(data['version']) is not int or data['version']!=1
                    or type(data['high_water']) is not int or data['high_water']<0 or not isinstance(data['entries'],list)
                    or len(data['entries'])>LIMIT or any(not valid_record(r) for r in data['entries'])
                    or len({r['delivery_id'] for r in data['entries']})!=len(data['entries'])
                    or len({(r['controller_uuid'],r['donation_uuid']) for r in data['entries']})!=len(data['entries'])):
                    raise ValueError('invalid execution journal')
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

    def reserve(self,event,action,now):
        record={k:event[k] for k in ('delivery_id','controller_uuid','donation_uuid','expires_at')}
        record.update(action_id=action['id'],command=action['command'],started_at=now,finished_at=None,state='attempting',http_status=None)
        if not valid_record(record):
            raise ValueError('invalid execution reservation')
        def operation(data):
            if now<data['high_water']:
                raise ValueError('clock rollback')
            entries=data['entries']
            if any(r['delivery_id']==record['delivery_id'] or (r['controller_uuid'],r['donation_uuid'])==(record['controller_uuid'],record['donation_uuid']) for r in entries):
                return False,False
            if len(entries)>=LIMIT:
                # Keep all potentially valid donations; remove only an expired entry.
                index=next((i for i,r in enumerate(entries) if now>=r['expires_at']),None)
                if index is None:
                    raise ValueError('execution journal full')
                entries.pop(index)
            entries.append(record)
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
