"""Verify gateway webhook authenticity. Does not create or credit purchases.
Provider onboarding and end-to-end test-mode reconciliation are mandatory before use.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import time

MAX_BODY=1024*1024
class WebhookError(ValueError):pass

@dataclass(frozen=True)
class VerifiedEvent:
    provider:str
    event_id:str
    event_type:str
    body_sha256:str
    account_id:str|None
    live:bool

def _body(raw):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_BODY:
        raise WebhookError("Invalid webhook body")
    return raw

def _digest(secret,message):
    if not isinstance(secret,str) or not 16<=len(secret)<=1024:
        raise WebhookError("Webhook secret is not configured")
    return hmac.new(secret.encode(),message,hashlib.sha256).hexdigest()

def _matches(expected,value):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-fA-F]{64}",value) is not None and hmac.compare_digest(expected,value.lower())

def _object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise WebhookError("Duplicate JSON field")
        result[key]=value
    return result

def _payload(raw):
    try:result=json.loads(raw.decode("utf-8"),object_pairs_hook=_object)
    except (ValueError,UnicodeError,RecursionError):raise WebhookError("Invalid webhook JSON") from None
    if not isinstance(result,dict):raise WebhookError("Invalid webhook event")
    return result

def _field(value,pattern):
    if not isinstance(value,str) or not re.fullmatch(pattern,value):
        raise WebhookError("Invalid webhook identifier")
    return value

def stripe_event(raw,header,secret,*,live=False,now=None,tolerance=300,account_id=None):
    raw=_body(raw)
    if not isinstance(header,str) or len(header)>8192:raise WebhookError("Invalid Stripe signature")
    fields={}
    for item in header.split(","):
        key,sep,value=item.strip().partition("=")
        if sep:fields.setdefault(key,[]).append(value)
    stamps=fields.get("t",[])
    if len(stamps)!=1 or not re.fullmatch(r"[0-9]{1,12}",stamps[0]):
        raise WebhookError("Invalid Stripe timestamp")
    stamp=int(stamps[0])
    if not 1<=tolerance<=300 or abs((time.time() if now is None else now)-stamp)>tolerance:
        raise WebhookError("Stripe webhook outside timestamp tolerance")
    expected=_digest(secret,stamps[0].encode()+b"."+raw)
    if not any(_matches(expected,value) for value in fields.get("v1",[])):
        raise WebhookError("Invalid Stripe signature")
    event=_payload(raw)
    if event.get("object")!="event" or type(event.get("livemode")) is not bool or event["livemode"] is not live:
        raise WebhookError("Stripe event environment mismatch")
    account=event.get("account")
    if account_id is not None and account!=account_id:raise WebhookError("Stripe account mismatch")
    return VerifiedEvent("stripe",_field(event.get("id"),r"evt_[A-Za-z0-9_]{1,180}"),
        _field(event.get("type"),r"[a-zA-Z0-9_.]{1,160}"),hashlib.sha256(raw).hexdigest(),account,live)

def razorpay_event(raw,signature,event_id,secret,*,account_id,live=False):
    raw=_body(raw)
    if not _matches(_digest(secret,raw),signature):raise WebhookError("Invalid Razorpay signature")
    event=_payload(raw)
    if not isinstance(account_id,str) or not account_id or event.get("account_id")!=account_id:
        raise WebhookError("Razorpay account mismatch")
    # Razorpay's environment is bound by separately configured endpoint secrets.
    # The event-id header is not signed, so the durable inbox must deduplicate both ID and body digest.
    return VerifiedEvent("razorpay",_field(event_id,r"[A-Za-z0-9_.:-]{1,200}"),
        _field(event.get("event"),r"[a-zA-Z0-9_.]{1,160}"),hashlib.sha256(raw).hexdigest(),account_id,live)
