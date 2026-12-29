#!/usr/bin/env python3
"""Offline tests: stub both upstreams, no external network, no key."""
import os,sys,json
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop('EMAILCHECK_RAPIDAPI_KEY',None)
import mcp_server as m
calls=[]
def fake_post(url,payload,headers=None,timeout=30):
 calls.append(url)
 if 'rapidapi' in url: return {'email':payload.get('email'),'score':100,'verdict':'valid','mode':'deep'}
 args=payload.get('params',{}).get('arguments',{})
 inner={'email':args.get('email'),'emails':args.get('emails'),'status':'ok','mode':'free'}
 return {'jsonrpc':'2.0','id':payload.get('id'),'result':{'content':[{'type':'text','text':json.dumps(inner)}],'isError':False}}
m._post_json=fake_post
def req(method,params=None): return m.handle({'jsonrpc':'2.0','id':1,'method':method,'params':params or {}})
r=req('initialize'); assert r['result']['serverInfo']['name'],r
r=req('tools/list'); names=[t['name'] for t in r['result']['tools']]
assert names==['check_email','check_emails'],names
r=req('tools/call',{'name':'check_email','arguments':{'email':'hello@newkwlab.com'}})
assert not r['result'].get('isError'),r
r=req('tools/call',{'name':'check_emails','arguments':{'emails':['a@newkwlab.com','b@newkwlab.com']}})
assert not r['result'].get('isError'),r
assert m.RAPIDAPI_HOST=='emailcheck-email-verification-api.p.rapidapi.com',m.RAPIDAPI_HOST
print('ALL TESTS PASSED',names,'upstream calls:',len(calls))
