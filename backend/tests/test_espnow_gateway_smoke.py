"""Targeted real-service integration with synthetic wire evidence, never board I/O."""
import json
import time
from uuid import uuid4
from gateway.central_bridge import CentralBridge
from backend import totp
from .test_central_mvp_smoke import live, post
from .test_kiosk_totp import SECRET


class Wire:
    def __init__(self, db, token):
        self.out=[]; self.mono=0.; self.pc_seq=0; self.node_seq=0; self.uptime=10000
        self.b=CentralBridge(db,token,self.out.append,monotonic=lambda:self.mono,device_enabled=True)
        self.pc('HELLO',{})
    def pc(self,kind,payload,request=None,tx='',locker=''):
        self.pc_seq+=1
        self.b.receive((json.dumps(dict(protocol_version=1,message_type=kind,source_node_id=1,target_node_id=0,
            request_id=request or str(uuid4()),transaction_id=tx,locker_id=locker,boot_id='central0001',sequence=self.pc_seq,payload=payload))+'\n').encode())
    def node(self,kind,command,payload):
        self.node_seq+=1; self.uptime+=100
        self.b.receive((json.dumps(dict(protocol_version=1,message_type=kind,source_node_id=2,target_node_id=0,
            request_id=command['request_id'],transaction_id=command['transaction_id'],locker_id=command['locker_id'],boot_id='node0001',sequence=self.node_seq,
            payload=dict(payload,central_boot_id='central0001',uptime_ms=self.uptime)))+'\n').encode())
    def status(self,door='CLOSED'):
        self.pc('HEARTBEAT',{}); self.b.tick()
        command=[m for m in self.out if m['message_type']=='COMMAND' and m['payload']['action']=='GET_STATUS'][-1]
        self.node('STATUS',command,dict(door=door,servo='OFF',ready=True,closed_ms=1000 if door=='CLOSED' else 0))
        return command
    def command(self,action):
        return [m for m in self.out if m['message_type']=='COMMAND' and m['payload']['action']==action][-1]
    def result(self,command):
        action=command['payload']['action']
        self.node('ACK',command,dict(action=action,status='RECEIVED'))
        self.node('COMMAND_RESULT',command,dict(action=action,result=action+'_APPLIED',door='CLOSED'))


def test_deposit_cycle_needs_real_ordered_evidence_and_restart_never_replays(system):
    db,_,tokens=system
    w=Wire(db,tokens['kiosk']); w.status()
    w.pc('REQUEST',dict(operation='DEPOSIT',room_code='001',recipient_phone='0000000001',parcel_size='S'))
    unlock=w.command('UNLOCK'); tx=unlock['transaction_id']
    assert unlock['payload']['node_boot_id']=='node0001' and int(unlock['payload']['deadline_ms'])>w.uptime
    w.node('ACK',unlock,dict(action='UNLOCK',status='RECEIVED'))
    with db.read() as c:
        assert c.execute('SELECT status FROM commands WHERE id=?',(unlock['request_id'],)).fetchone()[0]=='PENDING'
    w.node('COMMAND_RESULT',unlock,dict(action='UNLOCK',result='UNLOCK_APPLIED',door='CLOSED'))
    w.node('DOOR_EVENT',unlock,dict(door='OPEN'))
    w.node('DOOR_EVENT',unlock,dict(door='CLOSED'))
    assert not [m for m in w.out if m['message_type']=='COMMAND' and m['payload']['action']=='LOCK']
    w.pc('REQUEST',dict(operation='DEPOSIT_CONFIRM'),tx=tx,locker='L01')
    assert not [m for m in w.out if m['message_type']=='COMMAND' and m['payload']['action']=='LOCK']
    w.mono=1.6; w.status(); w.mono=3.2; w.status(); w.b.tick()
    lock=w.command('LOCK'); w.result(lock)
    with db.read() as c:
        assert c.execute('SELECT status FROM transactions WHERE id=?',(tx,)).fetchone()[0]=='COMPLETED'
        assert c.execute("SELECT state FROM lockers WHERE id='L01'").fetchone()[0]=='OCCUPIED'
    assert w.out[-1]['payload']['status']=='COMPLETED'
    count=len([m for m in w.out if m['message_type']=='COMMAND' and m['payload']['action']=='UNLOCK'])
    w.b.tick()
    assert len([m for m in w.out if m['message_type']=='COMMAND' and m['payload']['action']=='UNLOCK'])==count
    # A second locker can start a new flow; node loss keeps its reservation in EXCEPTION.
    w.mono=4.8; w.status()
    w.pc('REQUEST',dict(operation='DEPOSIT',room_code='001',recipient_phone='0000000001',parcel_size='M'))
    second=w.command('UNLOCK'); assert second['locker_id']=='L02'
    w.mono+=6; w.pc('HEARTBEAT',{}); w.b.tick()
    with db.read() as c:
        assert c.execute('SELECT status FROM transactions WHERE id=?',(second['transaction_id'],)).fetchone()[0]=='EXCEPTION'
    out=[]; restarted=CentralBridge(db,tokens['kiosk'],out.append,device_enabled=True)
    assert out==[]
    assert second['request_id'] in restarted.radio.sent


def test_app_selected_pickup_and_app_confirmation_preserve_other_parcel(live):
    a=live; w=Wire(a.db,a.tokens['kiosk'])
    w.status(); w.mono=1.6; w.status()
    assert post(a,'/me/totp/pickup-intent',{'parcel_id':a.parcels[1]}).status_code==200
    w.pc('REQUEST',dict(operation='PICKUP_VERIFY',room_code='001',pickup_code=totp.generate_totp(SECRET,a.clock[0])))
    unlock=w.command('UNLOCK'); assert unlock['locker_id']=='L02'
    w.result(unlock)
    w.node('DOOR_EVENT',unlock,dict(door='OPEN')); w.node('DOOR_EVENT',unlock,dict(door='CLOSED'))
    assert post(a,'/pickups/'+a.parcels[1]+'/confirm',None).status_code==200
    w.b.tick()
    assert not [m for m in w.out if m['message_type']=='COMMAND' and m['payload']['action']=='LOCK']
    w.mono=3.2; w.status(); w.mono=4.8; w.status(); w.b.tick()
    lock=w.command('LOCK')
    assert any(m['payload'].get('status')=='LOCKING' and m['payload'].get('confirmed') for m in w.out)
    w.result(lock)
    with a.db.read() as c:
        assert c.execute('SELECT status FROM parcels WHERE id=?',(a.parcels[1],)).fetchone()[0]=='COMPLETED'
        assert c.execute('SELECT status FROM parcels WHERE id=?',(a.parcels[0],)).fetchone()[0]=='STORED'


def test_usb_loss_retains_reservation_without_writing_closed_port(system):
    db,_,tokens=system
    w=Wire(db,tokens['kiosk']); w.status()
    w.pc('REQUEST',dict(operation='DEPOSIT',room_code='001',recipient_phone='0000000001',parcel_size='S'))
    tx=w.command('UNLOCK')['transaction_id']
    def closed(_):
        raise OSError('port already closed')
    w.b.send=closed
    w.b.close()
    with db.read() as c:
        row=c.execute('SELECT status,active FROM transactions WHERE id=?',(tx,)).fetchone()
        assert tuple(row)==('EXCEPTION',1)
        assert c.execute("SELECT state FROM lockers WHERE id='L01'").fetchone()[0]=='UNKNOWN'


def test_close_only_recovery_never_completes_failed_deposit(system):
    db,_,tokens=system
    w=Wire(db,tokens['kiosk']); w.status()
    w.pc('REQUEST',dict(operation='DEPOSIT',room_code='001',recipient_phone='0000000001',parcel_size='S'))
    unlock=w.command('UNLOCK'); w.result(unlock)
    w.node('DOOR_EVENT',unlock,dict(door='OPEN'))
    w.node('ERROR',unlock,dict(action='UNLOCK',code='CYCLE_TIMEOUT'))
    recover=dict(unlock,request_id='central-recover-1')
    w.node('ACK',recover,dict(action='RECOVER_LOCK',status='RECEIVED'))
    w.node('COMMAND_RESULT',recover,dict(action='RECOVER_LOCK',result='RECOVER_LOCK_APPLIED',door='CLOSED'))
    with db.read() as c:
        tx=c.execute('SELECT * FROM transactions WHERE id=?',(unlock['transaction_id'],)).fetchone()
        assert tx['status']=='EXCEPTION' and tx['active']==1 and tx['locked_sequence'] is None
        assert c.execute('SELECT status FROM parcels WHERE id=?',(tx['parcel_id'],)).fetchone()[0]=='EXCEPTION'
        assert c.execute("SELECT state,online FROM lockers WHERE id='L01'").fetchone()[:]==('UNKNOWN',0)
        assert c.execute("SELECT count(*) FROM event_logs WHERE transaction_id=? AND event='RECOVERY_LOCK_APPLIED'",(tx['id'],)).fetchone()[0]==1
    assert not any(m['payload'].get('status')=='COMPLETED' for m in w.out)
