"""Webhook contract tests; no merchant keys, network requests or purchase credit."""
import hashlib
import hmac
import json
import pathlib
import sys
import unittest

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from payments.webhooks import stripe_event,razorpay_event,WebhookError

SECRET="test-webhook-secret-123456"
def sign(data):
    return hmac.new(SECRET.encode(),data,hashlib.sha256).hexdigest()

class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.stripe=b'{"object":"event","id":"evt_test123","type":"invoice.paid","livemode":false}'
        self.razor=b'{"entity":"event","account_id":"acc_test","event":"payment.captured"}'
        self.now=1700000000
    def test_valid_stripe_and_rotation(self):
        header=f"t={self.now},v1={'0'*64},v1={sign(str(self.now).encode()+b'.'+self.stripe)}"
        event=stripe_event(self.stripe,header,SECRET,now=self.now)
        self.assertEqual(event.event_id,"evt_test123")
        self.assertFalse(event.live)
        self.assertEqual(event.body_sha256,hashlib.sha256(self.stripe).hexdigest())
    def test_stripe_tamper_and_environment(self):
        header=f"t={self.now},v1={sign(str(self.now).encode()+b'.'+self.stripe)}"
        with self.assertRaises(WebhookError):stripe_event(self.stripe+b" ",header,SECRET,now=self.now)
        with self.assertRaises(WebhookError):stripe_event(self.stripe,header,SECRET,now=self.now+301)
        with self.assertRaises(WebhookError):stripe_event(self.stripe,header,SECRET,now=self.now,live=True)
        with self.assertRaises(WebhookError):stripe_event(self.stripe,header,SECRET,now=self.now,account_id="acct_other")
    def test_razorpay_authenticity(self):
        event=razorpay_event(self.razor,sign(self.razor),"event_1",SECRET,account_id="acc_test")
        self.assertEqual(event.event_type,"payment.captured")
        self.assertEqual(event.provider,"razorpay")
        with self.assertRaises(WebhookError):razorpay_event(self.razor+b" ",sign(self.razor),"event_1",SECRET,account_id="acc_test")
        with self.assertRaises(WebhookError):razorpay_event(self.razor,sign(self.razor),"event_1",SECRET,account_id="acc_other")
        with self.assertRaises(WebhookError):razorpay_event(self.razor,sign(self.razor),"",SECRET,account_id="acc_test")
    def test_malformed_and_duplicate_json(self):
        raw=b'{"account_id":"acc_test","event":"payment.captured","event":"other"}'
        with self.assertRaises(WebhookError):razorpay_event(raw,sign(raw),"event_1",SECRET,account_id="acc_test")
        with self.assertRaises(WebhookError):razorpay_event(b"x"*(1024*1024+1),"0"*64,"event_1",SECRET,account_id="acc_test")
        with self.assertRaises(WebhookError):razorpay_event(self.razor,sign(self.razor),"event_1","",account_id="acc_test")

if __name__=="__main__":unittest.main(verbosity=2)
