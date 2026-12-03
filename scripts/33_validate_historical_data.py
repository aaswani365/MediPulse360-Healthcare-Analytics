"""MediPulse360 Step 33: read-only validation of 2024/2025 historical CSVs.

Run from project root:
 python scripts/33_validate_historical_data.py --input data/historical \
   --patients data/exports/patients.csv --doctors data/exports/doctors.csv \
   --mappings data/exports/doctor_departments.csv

No database connection or database writes. Live PostgreSQL PK/FK collision checks
must be performed separately before loading.
"""
import argparse, csv, json, sys
from collections import Counter, defaultdict
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path

ENTITIES = ('appointments','treatments','billing','payment_transactions','patient_feedback','doctor_schedules')
KEYS = dict(appointments='appointment_id',treatments='treatment_id',billing='bill_id',payment_transactions='transaction_id',patient_feedback='feedback_id',doctor_schedules='schedule_id')
FIELDS = {
 'appointments':['appointment_id','patient_id','doctor_id','appointment_date','appointment_time','status'],
 'treatments':['treatment_id','appointment_id','treatment_date','cost'],
 'billing':['bill_id','patient_id','treatment_id','bill_date','amount','payment_status','payment_method'],
 'payment_transactions':['transaction_id','bill_id','transaction_at','transaction_amount','transaction_status','payment_method','source_type'],
 'patient_feedback':['feedback_id','appointment_id','patient_id','rating','submitted_at','source_type'],
 'doctor_schedules':['schedule_id','doctor_id','department_id','schedule_date','start_time','end_time','slot_minutes','schedule_status','source_type'],
}
TARGETS={2024:{'appointments':30000,'treatments':21000,'billing':21000,'payment_transactions':21000,'patient_feedback':13043,'doctor_schedules':23222,'appointments_Completed':21000,'appointments_Cancelled':5100,'appointments_No-show':3900},
         2025:{'appointments':40000,'treatments':28000,'billing':28000,'payment_transactions':28000,'patient_feedback':17395,'doctor_schedules':28434,'appointments_Completed':28000,'appointments_Cancelled':6800,'appointments_No-show':5200}}

class Audit:
 def __init__(self): self.errors=[];self.counts=Counter();self.samples=defaultdict(list)
 def check(self, condition, code, message):
  if not condition:
   self.counts[code]+=1
   if len(self.samples[code])<5: self.samples[code].append(str(message))
 def finish(self):
  self.errors=[{'code':k,'count':v,'examples':self.samples[k]} for k,v in sorted(self.counts.items())]

def read(path, fields, audit):
 if not path.is_file(): audit.check(False,'missing_file',str(path));return []
 with path.open(encoding='utf-8-sig',newline='') as f:
  rd=csv.DictReader(f)
  missing=set(fields)-set(rd.fieldnames or [])
  audit.check(not missing,'missing_columns',f'{path}: {sorted(missing)}')
  if missing:return []
  return list(rd)

def day(value, audit, context):
 try:return date.fromisoformat(value.strip())
 except (ValueError,AttributeError):audit.check(False,'invalid_date',context);return None

def dt(value,audit,context):
 try:
  result=datetime.fromisoformat(value.strip())
  audit.check(result.tzinfo is not None and result.utcoffset() is not None,'timezone_missing',context)
  return result
 except (ValueError,AttributeError):audit.check(False,'invalid_timestamp',context);return None

def tm(value,audit,context):
 try:return time.fromisoformat(value.strip())
 except (ValueError,AttributeError):audit.check(False,'invalid_time',context);return None

def money(value,audit,context):
 try:
  d=Decimal(value.strip());audit.check(d.is_finite() and d>=0,'invalid_money',context)
  return d if d.is_finite() and d>=0 else None
 except (InvalidOperation,AttributeError):audit.check(False,'invalid_money',context);return None

def load_master(path, fields, audit):
 if path is None:return None
 rows=read(path,fields,audit)
 return rows

def validate_year(year, root, audit, masters, global_ids):
 folder=root/str(year)
 data={e:read(folder/f'{e}_historical_{year}.csv',FIELDS[e],audit) for e in ENTITIES}
 counts={e:len(rows) for e,rows in data.items()}
 appts={};trts={};bills={};schedules=defaultdict(list)
 appt_slots=set(); schedule_keys=set(); transactions=defaultdict(list); feedback_ids=set()
 for e,rows in data.items():
  ids=set();key=KEYS[e]
  for r in rows:
   rid=(r.get(key) or '').strip()
   audit.check(bool(rid),'empty_id',f'{year} {e}')
   audit.check(rid not in ids,'duplicate_id',f'{year} {e} {rid}')
   audit.check(rid not in global_ids[e],'cross_year_duplicate_id',f'{year} {e} {rid}')
   ids.add(rid)
  global_ids[e].update(ids)
 for r in data['doctor_schedules']:
  rid=r['schedule_id'];sd=day(r['schedule_date'],audit,rid);start=tm(r['start_time'],audit,rid);end=tm(r['end_time'],audit,rid)
  audit.check(sd is not None and sd.year==year,'schedule_wrong_year',rid)
  audit.check(start is not None and end is not None and end>start,'schedule_time_invalid',rid)
  try:slot=int(r['slot_minutes']);audit.check(5<=slot<=240,'slot_minutes_invalid',rid)
  except ValueError:audit.check(False,'slot_minutes_invalid',rid)
  audit.check(r['schedule_status'] in ('Available','Unavailable','Leave','Cancelled'),'schedule_status_invalid',rid)
  audit.check(r['source_type']=='Synthetic','source_type_invalid',rid)
  doctor=r['doctor_id'];dep=r['department_id']
  if masters['doctors'] is not None:audit.check(doctor in masters['doctors'],'unknown_doctor',rid)
  if masters['mappings'] is not None:audit.check(masters['mappings'].get(doctor)==dep,'doctor_department_mismatch',rid)
  sk=(doctor,sd,start,end)
  audit.check(sk not in schedule_keys,'duplicate_schedule_interval',rid)
  schedule_keys.add(sk)
  if sd and start and end:schedules[(doctor,sd)].append((start,end,r['schedule_status']))
 for r in data['appointments']:
  rid=r['appointment_id'];d=day(r['appointment_date'],audit,rid);t=tm(r['appointment_time'],audit,rid)
  audit.check(d is not None and d.year==year,'appointment_wrong_year',rid)
  audit.check(r['status'] in ('Completed','Cancelled','No-show'),'open_appointment',rid)
  counts['appointments_'+r['status']]=counts.get('appointments_'+r['status'],0)+1
  if masters['patients'] is not None:
   reg=masters['patients'].get(r['patient_id'])
   audit.check(reg is not None,'unknown_or_unregistered_patient',rid)
   if reg and d:audit.check(reg<=d,'appointment_before_registration',rid)
  if masters['doctors'] is not None:audit.check(r['doctor_id'] in masters['doctors'],'unknown_doctor',rid)
  key=(r['doctor_id'],d,t)
  audit.check(key not in appt_slots,'doctor_appointment_collision',rid);appt_slots.add(key)
  if d and t:
   audit.check(any(status=='Available' and start<=t<end for start,end,status in schedules[(r['doctor_id'],d)]),'appointment_outside_schedule',rid)
  appts[rid]=r
 for r in data['treatments']:
  rid=r['treatment_id'];a=appts.get(r['appointment_id']);d=day(r['treatment_date'],audit,rid);cost=money(r['cost'],audit,rid)
  audit.check(d is not None and d.year==year,'treatment_wrong_year',rid)
  audit.check(a is not None,'orphan_treatment',rid)
  if a:
   audit.check(a['status']=='Completed','treatment_for_noncompleted',rid)
   if d:audit.check(d>=date.fromisoformat(a['appointment_date']),'treatment_before_appointment',rid)
  trts[rid]=(r,a,d,cost)
 for r in data['billing']:
  rid=r['bill_id'];trt=trts.get(r['treatment_id']);d=day(r['bill_date'],audit,rid);amount=money(r['amount'],audit,rid)
  audit.check(d is not None and d.year==year,'bill_wrong_year',rid)
  audit.check(r['payment_status'] in ('Paid','Failed'),'pending_or_invalid_bill',rid)
  audit.check(trt is not None,'orphan_bill',rid)
  if trt:
   _,a,td,cost=trt
   if a:audit.check(r['patient_id']==a['patient_id'],'bill_patient_mismatch',rid)
   if td and d:audit.check(d>=td,'bill_before_treatment',rid)
   if cost is not None and amount is not None:audit.check(cost==amount,'bill_treatment_amount_mismatch',rid)
  bills[rid]=(r,d,amount)
 for r in data['payment_transactions']:
  rid=r['transaction_id'];b=bills.get(r['bill_id']);ts=dt(r['transaction_at'],audit,rid);amount=money(r['transaction_amount'],audit,rid)
  audit.check(ts is not None and ts.year==year,'transaction_wrong_year',rid)
  audit.check(r['transaction_status'] in ('Successful','Failed','Refunded'),'pending_or_invalid_transaction',rid)
  audit.check(r['source_type']=='Synthetic','source_type_invalid',rid)
  audit.check(b is not None,'orphan_transaction',rid)
  if b:
   bill,bd,ba=b
   if bd and ts:audit.check(ts.date()>=bd,'transaction_before_bill',rid)
   audit.check(r['payment_method']==bill['payment_method'],'transaction_payment_method_mismatch',rid)
  transactions[r['bill_id']].append((r,amount))
 for rid,(bill,bd,amount) in bills.items():
  txns=transactions.get(rid,[])
  audit.check(len(txns)==1,'transaction_count_per_bill',rid)
  if len(txns)==1:
   tx,paid=txns[0]
   expected='Successful' if bill['payment_status']=='Paid' else 'Failed'
   audit.check(tx['transaction_status']==expected,'bill_transaction_status_mismatch',rid)
   if amount is not None and paid is not None:audit.check(amount==paid,'bill_transaction_amount_mismatch',rid)
 for r in data['patient_feedback']:
  rid=r['feedback_id'];a=appts.get(r['appointment_id']);ts=dt(r['submitted_at'],audit,rid)
  audit.check(ts is not None and ts.year==year,'feedback_wrong_year',rid)
  audit.check(r['source_type']=='Synthetic','source_type_invalid',rid)
  try:rating=int(r['rating']);audit.check(1<=rating<=5,'rating_invalid',rid)
  except ValueError:audit.check(False,'rating_invalid',rid)
  audit.check(a is not None,'orphan_feedback',rid)
  if a:
   audit.check(a['status']=='Completed','feedback_for_noncompleted',rid)
   audit.check(r['patient_id']==a['patient_id'],'feedback_patient_mismatch',rid)
   if ts:audit.check(ts.date()>=date.fromisoformat(a['appointment_date']),'feedback_before_appointment',rid)
   audit.check(r['appointment_id'] not in feedback_ids,'multiple_feedback_per_appointment',rid)
   feedback_ids.add(r['appointment_id'])
 manifest=folder/'manifest.json'
 if manifest.exists():
  try:
   m=json.loads(manifest.read_text(encoding='utf-8-sig'))
   audit.check(m.get('year')==year,'manifest_wrong_year',str(manifest))
   audit.check(m.get('synthetic') is True,'manifest_not_synthetic',str(manifest))
   for k,v in m.get('counts',{}).items():audit.check(counts.get(k,0)==v,'manifest_count_mismatch',f'{year} {k}: actual={counts.get(k,0)}, expected={v}')
  except (ValueError,TypeError) as ex:audit.check(False,'manifest_invalid',str(ex))
 else:audit.check(False,'missing_manifest',str(manifest))
 for k,v in TARGETS[year].items():audit.check(counts.get(k,0)==v,'target_count_mismatch',f'{year} {k}: actual={counts.get(k,0)}, expected={v}')
 return counts

def main():
 p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 p.add_argument('--input',type=Path,default=Path('data/historical'))
 p.add_argument('--patients',type=Path,help='Full patient master CSV with registration dates (strongly recommended)')
 p.add_argument('--doctors',type=Path,help='Full doctor master CSV')
 p.add_argument('--mappings',type=Path,help='Doctor-department master CSV')
 p.add_argument('--report',type=Path,default=Path('data/historical/validation_report.json'))
 args=p.parse_args();a=Audit()
 patients=load_master(args.patients,['patient_id','registration_date'],a)
 doctors=load_master(args.doctors,['doctor_id'],a)
 mappings=load_master(args.mappings,['doctor_id','department_id'],a)
 master={'patients':None,'doctors':None,'mappings':None}
 if patients is not None:
  master['patients']={}
  for r in patients:
   pid=r['patient_id'];a.check(pid not in master['patients'],'duplicate_master_patient',pid)
   master['patients'][pid]=day(r['registration_date'],a,pid) if r['registration_date'] else None
 if doctors is not None:
  master['doctors']=set()
  for r in doctors:
   did=r['doctor_id'];a.check(did not in master['doctors'],'duplicate_master_doctor',did);master['doctors'].add(did)
 if mappings is not None:
  master['mappings']={}
  for r in mappings:
   did=r['doctor_id'];a.check(did not in master['mappings'],'duplicate_master_mapping',did);master['mappings'][did]=r['department_id']
 if master['doctors'] is not None and master['mappings'] is not None:
  a.check(set(master['mappings'])==master['doctors'],'master_mapping_coverage','Doctor/mapping ID sets differ')
 all_ids=defaultdict(set);summary={}
 for year in (2024,2025):
  print(f'Checking {year}...',flush=True)
  summary[str(year)]=validate_year(year,args.input,a,master,all_ids)
 a.finish();result={'status':'PASS' if not a.errors else 'FAIL','counts':summary,'checks_skipped':[],'errors':a.errors,'database_collision_check':'NOT PERFORMED (requires live PostgreSQL check)'}
 for key,label in [('patients','patient registration eligibility'),('doctors','doctor FK membership'),('mappings','doctor-department assignment')]:
  if master[key] is None:result['checks_skipped'].append(label)
 args.report.parent.mkdir(parents=True,exist_ok=True)
 args.report.write_text(json.dumps(result,indent=2),encoding='utf-8')
 print('\nCSV VALIDATION:',result['status'])
 for year,counts in summary.items():print(year,counts)
 for e in a.errors[:20]:print('ERROR',e['code'],e['count'],e['examples'][:2])
 print('Skipped master checks:',result['checks_skipped'])
 print('Live DB collision checks: NOT PERFORMED')
 print('Report:',args.report)
 return 0 if not a.errors else 1

if __name__=='__main__':sys.exit(main())
