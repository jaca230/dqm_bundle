#!/usr/bin/env python3
"""Exercise the isolated simulator pipeline control API and run lifecycle.

Run from a built bundle after sourcing .env. Refuses an already running demo;
uses the demo experiment, resets its monitoring data, and stops owned processes.
"""
import json,os,signal,subprocess,time,urllib.request,urllib.parse,urllib.error,re
from pathlib import Path
root=Path(__file__).resolve().parents[1];os.chdir(root);base='http://127.0.0.1:8000'
password=os.environ.get('PIONEER_DQM_CONTROL_PASSWORD','pioneer')
midas=Path(os.environ['MIDASSYS'])
(root/'.runtime').mkdir(exist_ok=True)
checks=[]
def check(value,label):
 if not value:raise AssertionError(label)
 checks.append(label);print('PASS',label,flush=True)
def request(path,body=None,password=None,confirmed=True,origin='http://127.0.0.1:8080',server=base):
 headers={'Origin':origin}
 if body is not None:headers['Content-Type']='application/json'
 if password is not None:headers['X-DQM-Password']=password
 if confirmed:headers['X-DQM-Confirmed']='true'
 req=urllib.request.Request(server+path,data=None if body is None else json.dumps(body).encode(),headers=headers,method='GET' if body is None else 'POST')
 with urllib.request.urlopen(req,timeout=6) as r:return json.load(r)
def control(endpoint,body=None,password=None,**kw):return request('/api/v1/control/'+endpoint,body,password,**kw)
def until(fn,seconds=15):
 deadline=time.monotonic()+seconds
 while time.monotonic()<deadline:
  try:
   result=fn()
   if result:return result
  except (urllib.error.HTTPError,urllib.error.URLError,KeyError):pass
  time.sleep(.3)
 raise TimeoutError('Condition did not become true')
def command(endpoint,body,expect_error=False):
 q=control(endpoint,body,password if endpoint!='catalog' else None)
 def receipt():return next((c for c in control('status').get('command-results',[]) if c['id']==q['id']),None)
 r=until(receipt)
 if expect_error:check(bool(r['error']),'invalid command rejected by Gaudi')
 elif r['error']:raise AssertionError(r['error'])
 return r
def histogram(name):return request('/api/v1/histograms?'+urllib.parse.urlencode({'name':name,'max-bins':4096}))
def transition(action):
 env=os.environ.copy();env['MIDAS_EXPTAB']=str(root/'components/publisher/.artifacts/midas-demo/experiment/exptab')
 result=subprocess.run([str(midas/'bin/mtransition'),'-e','ZMQ_PUBLISHER_DEMO',action],env=env,capture_output=True,text=True,timeout=20)
 check(result.returncode==0,'MIDAS '+action)
def denied(endpoint,body,password,code,**kw):
 try:control(endpoint,body,password,**kw)
 except urllib.error.HTTPError as e:check(e.code==code,f'{endpoint}: rejects HTTP {code}');return
 raise AssertionError('Unauthorized control request accepted')
log=root/'.runtime/control-integration-launch.log'
with log.open('w') as output:
 proc=subprocess.Popen(['./scripts/run.sh','--rate-hz','20','--hdsoc-windows','1'],stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
 try:
  until(lambda:'DQM demo is running:' in log.read_text() if proc.poll() is None else (_ for _ in ()).throw(RuntimeError(log.read_text())),90)
  check(True,'full demo launched with rebuilt controls')
  range_test=root/'.runtime/histogram_range_test'
  subprocess.run(['c++','-std=c++17','-I'+str(root/'components/reco_testbeam/online_dqm/include'),str(root/'components/reco_testbeam/online_dqm/tests/histogram_range_test.cpp'),'-o',str(range_test)],check=True)
  subprocess.run([str(range_test)],check=True)
  check(True,'asymmetric sigma bounds use the sampled mean and standard deviation')
  denied('reset',{},password+'-incorrect',403)
  denied('reset',{},password,400,confirmed=False)
  denied('reset',{},password,403,origin='https://other.invalid')
  try:request('/api/reset',{},password+'-incorrect',origin='http://127.0.0.1:8090',server='http://127.0.0.1:8090')
  except urllib.error.HTTPError as e:check(e.code==403,'publisher also rejects wrong password')
  req=urllib.request.Request(base+'/api/v1/control/plot',method='OPTIONS',headers={'Origin':'http://127.0.0.1:8080','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type,x-dqm-password,x-dqm-confirmed'})
  with urllib.request.urlopen(req) as r:check(r.status==204 and 'X-DQM-Password' in r.headers.get('Access-Control-Allow-Headers',''),'cross-origin dashboard preflight')
  forbidden=urllib.request.Request(base+'/api/v1/control/plot',method='OPTIONS',headers={'Origin':'https://other.invalid','Access-Control-Request-Method':'POST'})
  try:urllib.request.urlopen(forbidden,timeout=6)
  except urllib.error.HTTPError as e:check(e.code==403,'unapproved preflight origin rejected')
  else:raise AssertionError('Unapproved preflight accepted')
  command('settings',{'every-ms':200,'every-events':0,'reset-on-run':False})
  check(control('status')['settings']['every-ms']==200,'confirmed publication settings acknowledged')
  time.sleep(6)
  command('catalog',{})
  targets=control('targets')['targets'];histograms=[t for t in targets if t['kind']=='histogram' and t['configuration']]
  check(len(histograms)>=2,'Gaudi publishes configurable histogram definitions')
  primary=next(t for t in histograms if t['name']=='PulseIntegrals/sampic/global/pulse_integral')
  other=next(t for t in histograms if t['name']=='PulseIntegrals/hdsoc/global/pulse_integral')
  transition('STOP');until(lambda:control('status').get('run-state')=='stopped')
  time.sleep(.5)
  before=histogram(other['name'])
  command('plot',{'target':primary['id'],'configuration':{'bins':32,'minimum':-1,'maximum':20}})
  updated=until(lambda:(h if len(h['counts'])==32 else None) if (h:=histogram(primary['name'])) else None)
  check(sum(updated['counts'])==0 and updated['edges'][0]==-1 and updated['edges'][-1]==20,'source rebin changes edges and clears selected histogram')
  after=histogram(other['name'])
  check(before['counts']==after['counts'] and before['reset-generation']==after['reset-generation'],'source rebin preserves unrelated histogram counts and generation')
  saved_generation=updated['reset-generation']
  command('plot',{'target':primary['id'],'configuration':{'bins':-1,'minimum':0,'maximum':1}},True)
  check(histogram(primary['name'])['reset-generation']==saved_generation,'rejected settings leave generation unchanged')
  command('reset',{'targets':[other['id']]})
  until(lambda:sum(histogram(other['name'])['counts'])==0)
  check(histogram(primary['name'])['reset-generation']==saved_generation,'selected reset preserves other targets')
  channels=[t for t in targets if t['name'].startswith('PulseIntegrals/hdsoc/module-')][:2]
  check(len(channels)==2,'detector path prefix finds a compatible plot group')
  ids=[t['id'] for t in channels]
  other_before=histogram(other['name'])
  command('plot',{'targets':ids,'configuration':{'bounds-mode':'fixed','bins':48,'minimum':0,'maximum':20000}})
  until(lambda:all(len(histogram(t['name'])['counts'])==48 for t in channels))
  check(histogram(other['name'])['counts']==other_before['counts'],'group source settings preserve plots outside the selection')
  command('plot',{'target':ids[1],'configuration':{'maximum':200}})
  stable=next(t for t in control('targets')['targets'] if t['id']==ids[0])
  command('plot',{'targets':ids,'configuration':{'minimum':1000}},True)
  unchanged=next(t for t in control('targets')['targets'] if t['id']==ids[0])
  check(unchanged['configuration']==stable['configuration'] and unchanged['generation']==stable['generation'],'batch validation rejects all changes if a later plot has invalid bounds')
  command('plot',{'targets':[ids[0],'atar:noise'],'configuration':{'bins':32}},True)
  check(next(t for t in control('targets')['targets'] if t['id']==ids[0])['generation']==stable['generation'],'mixed plot types cannot partially change a selection')
  command('plot',{'targets':ids,'configuration':{'bounds-mode':'dynamic','bins':40,'calibration-events':4,'lower-sigma':2,'upper-sigma':1}})
  check(all(next(t for t in control('targets')['targets'] if t['id']==id)['configuration']['bounds-mode']=='dynamic' for id in ids),'group dynamic mode accepts separate lower and upper sigma widths')
  two=next(t for t in targets if t['id']=='atar:charge-vs-amplitude');configuration=dict(two['configuration']);configuration['x-bins']=32
  command('plot',{'target':two['id'],'configuration':configuration})
  check(next(t for t in control('targets')['targets'] if t['id']==two['id'])['configuration']['x-bins']==32,'ATAR 2D source binning changes at runtime')
  def atar_cleared():
   try:return not request('/api/v1/atar?view=charge-vs-amplitude')
   except urllib.error.HTTPError as e:return e.code==404
  until(atar_cleared)
  check(True,'scoped plot reset removes the previous ATAR snapshot')
  check(bool(request('/api/v1/atar?view=occupancy')),'scoped plot reset retains unrelated ATAR view')
  transition('START');until(lambda:sum(histogram(primary['name'])['counts'])>0)
  two_view=until(lambda:(v if v['data']['x-bins']==32 else None) if (v:=request('/api/v1/atar?view=charge-vs-amplitude')) else None)
  check(two_view['data']['x-bins']==32,'updated ATAR geometry reaches gateway')
  until(lambda:all(len(histogram(t['name'])['counts'])==40 for t in channels))
  command('catalog',{})
  calibrated=[next(t for t in control('targets')['targets'] if t['id']==id) for id in ids]
  check(all(t['configuration']['lower-sigma']==2 and t['configuration']['upper-sigma']==1 and t['configuration']['minimum']<t['configuration']['maximum'] for t in calibrated),'dynamic group bounds calibrate independently from new samples')
  check(all(histogram(t['name'])['edges'][-1]!=20000 for t in channels),'dynamic bounds replace fixed limits after calibration')
  epoch=histogram(primary['name'])['epoch'];transition('PAUSE');time.sleep(.3);transition('RESUME');time.sleep(.5)
  check(histogram(primary['name'])['epoch']==epoch,'pause/resume retains monitoring epoch')
  command('settings',{'every-ms':200,'every-events':0,'reset-on-run':True})
  transition('STOP');until(lambda:control('status').get('run-state')=='stopped');time.sleep(.5)
  final=histogram(primary['name']);command('catalog',{})
  check(next(t for t in control('targets')['targets'] if t['id']==primary['id'])['generation']==final['reset-generation'],'STOP preserves per-target generation ordering')
  time.sleep(1)
  check(histogram(primary['name'])['counts']==final['counts'],'automatic end-run reset preserves final displayed snapshot')
  retained=histogram(other['name'])
  command('plot',{'target':primary['id'],'configuration':{'bins':64,'minimum':-1,'maximum':20}})
  until(lambda:len(histogram(primary['name'])['counts'])==64)
  check(histogram(other['name'])['counts']==retained['counts'] and histogram(other['name'])['epoch']==retained['epoch'],'scoped control after automatic STOP preserves unrelated frozen snapshot')
  command('settings',{'every-ms':200,'every-events':0,'reset-on-run':False})
  transition('START');until(lambda:histogram(primary['name'])['epoch']!=final['epoch'])
  check(len(histogram(primary['name'])['counts'])==64,'completed run reset gets a new epoch even if policy is disabled before START')
  command('settings',{'every-ms':1000,'every-events':0,'reset-on-run':True})
  page=urllib.request.urlopen('http://127.0.0.1:8080/DQM').read().decode()
  asset=re.search(r'src="(/static/js/[^\"]+)"',page).group(1)
  check(b'Pipeline controls' in urllib.request.urlopen('http://127.0.0.1:8080'+asset).read(),'MIDAS serves frontend bundle containing custom control tab')
  print(json.dumps({'checks':checks},indent=2),flush=True)
 finally:
  if proc.poll() is None:
   os.kill(proc.pid,signal.SIGINT)
   try:proc.wait(timeout=25)
   except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=10)
