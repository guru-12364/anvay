import json
from decimal import Decimal
from unittest.mock import patch

from django.core import signing
from django.test import Client, TestCase
from django.urls import reverse

from order_app.models import Order
from payment_app.models import Payment, PaymentTransactionMeta
from product_app.models import Product
from profile_app.models import Customer, Gardener
from profile_app.security import (
    SESSION_LOGIN_ID,
    SESSION_NAME,
    SESSION_ROLE,
    SESSION_USER_ID,
    hash_password,
)


class RazorpayRedirectAndCoopTests(TestCase):
    def setUp(self):
        self.gardener = Gardener.objects.create(
            g_name='Ramesh Mali',
            g_login_id='gard_test',
            g_gender='M',
            g_business_name='GreenLeaf',
            g_gst_no='27TEST0001G1Z5',
            g_email='gard@anvay.test',
            g_password=hash_password('pass1234'),
            g_phone='9876543210',
            g_addrs='Pune',
        )
        self.customer = Customer.objects.create(
            c_name='Aarav Sharma',
            c_login_id='cust_test',
            c_gender='M',
            c_email='cust@anvay.test',
            c_password=hash_password('pass1234'),
            c_phone='9822220001',
            c_addrs='Bengaluru',
        )
        self.product = Product.objects.create(
            g_id=self.gardener,
            p_name='Money Plant',
            p_category='Indoor',
            p_price=Decimal('250.00'),
            p_description='Air purifying indoor plant.',
            p_image='products/test.png',
            p_stock=5,
            is_approved=True,
        )

    def _login_customer(self, client):
        sess = client.session
        sess[SESSION_ROLE] = 'Customer'
        sess[SESSION_USER_ID] = self.customer.c_id
        sess[SESSION_LOGIN_ID] = self.customer.c_login_id
        sess[SESSION_NAME] = self.customer.c_name
        sess['cart'] = {str(self.product.p_id): 2}
        sess.save()

    def test_coop_header_allows_popups(self):
        resp = self.client.get('/')
        self.assertEqual(resp.headers.get('Cross-Origin-Opener-Policy'), 'same-origin-allow-popups')

    def test_create_razorpay_order_returns_callback_url(self):
        client = Client()
        self._login_customer(client)
        with patch('payment_app.views.create_gateway_order') as mock_create:
            mock_create.return_value = {
                'simulated': False,
                'is_live_mode': False,
                'key_id': 'rzp_test_123',
                'razorpay_order_id': 'order_test_999',
                'amount': 50000,
                'currency': 'INR',
            }
            resp = client.post(
                reverse('create_razorpay_order'),
                data=json.dumps({'order_id': None}),
                content_type='application/json',
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('/payments/razorpay-callback/?ctx=', data.get('callback_url', ''))

    def test_hosted_callback_finalizes_cart_without_session_cookie(self):
        ctx_token = signing.dumps(
            {
                'c_id': self.customer.c_id,
                'cart': {str(self.product.p_id): 2},
                'order_id': None,
                'method': 'NetBanking',
            },
            salt='anvay-rzp-cb',
        )
        fresh_client = Client()
        with (
            patch('payment_app.views._verify_razorpay_signature', return_value=True),
            patch(
                'payment_app.views._resolve_razorpay_payment_details',
                return_value=('NetBanking', 'Net Banking (HDFC)'),
            ),
        ):
            resp = fresh_client.post(
                f"{reverse('razorpay_hosted_callback')}?ctx={ctx_token}",
                data={
                    'razorpay_order_id': 'order_cb_01',
                    'razorpay_payment_id': 'pay_cb_01',
                    'razorpay_signature': 'sig_ok',
                },
            )
        self.assertEqual(resp.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.p_stock, 3)
        self.assertEqual(Order.objects.count(), 1)
        pay = Payment.objects.get()
        self.assertEqual(resp.url, reverse('payment_receipt_html', args=[pay.pay_id]))
        self.assertEqual(pay.pay_method, 'NetBanking')
        self.assertEqual(pay.pay_amount, Decimal('500.00'))
        meta = PaymentTransactionMeta.objects.get(payment=pay)
        self.assertEqual(meta.razorpay_payment_id, 'pay_cb_01')

        receipt_resp = fresh_client.get(resp.url)
        self.assertEqual(receipt_resp.status_code, 200)
        self.assertContains(receipt_resp, 'pay_cb_01')

    def test_hosted_callback_reports_razorpay_error_description(self):
        ctx_token = signing.dumps(
            {'c_id': self.customer.c_id, 'cart': {str(self.product.p_id): 1}, 'order_id': None, 'method': 'NetBanking'},
            salt='anvay-rzp-cb',
        )
        fresh_client = Client()
        resp = fresh_client.post(
            f"{reverse('razorpay_hosted_callback')}?ctx={ctx_token}",
            data={'error[description]': 'Bank server timed out'},
            follow=True,
        )
        self.assertContains(resp, 'Bank server timed out')

    def test_gateway_page_uses_udyamnari_razorpay_modal_and_handler(self):
        client = Client()
        self._login_customer(client)
        with patch('payment_app.views.create_gateway_order') as mock_create:
            mock_create.return_value = {
                'simulated': False,
                'is_live_mode': False,
                'key_id': 'rzp_test_123',
                'razorpay_order_id': 'order_test_888',
                'amount': 50000,
                'currency': 'INR',
            }
            resp = client.get(reverse('razorpay_gateway'))

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'rzpLiveBtn')
        self.assertContains(resp, 'simPaymentModal')
        self.assertContains(resp, 'method-card')
        self.assertNotContains(resp, 'anvay-gold-coin')
        self.assertNotContains(resp, 'api.razorpay.com/v1/checkout/embedded')

        with (
            patch('payment_app.views._verify_razorpay_signature', return_value=True),
            patch(
                'payment_app.views._resolve_razorpay_payment_details',
                return_value=('UPI', 'UPI (okicici)'),
            ),
        ):
            post_resp = client.post(
                reverse('razorpay_gateway'),
                data={
                    'pay_method': 'UPI',
                    'method_detail': 'UPI via Razorpay',
                    'razorpay_order_id': 'order_test_888',
                    'razorpay_payment_id': 'pay_live_888',
                    'razorpay_signature': 'sig_live_888',
                    'is_simulated': 'false',
                },
            )
        self.assertEqual(post_resp.status_code, 302)
        pay = Payment.objects.get()
        self.assertEqual(post_resp.url, reverse('payment_receipt_html', args=[pay.pay_id]))

    def test_simulator_gateway_includes_udyamnari_modal_and_no_coin(self):
        client = Client()
        self._login_customer(client)
        resp = client.get(f"{reverse('razorpay_gateway')}?sim=1")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'openSimModalBtn')
        self.assertContains(resp, 'simPaymentModal')
        self.assertContains(resp, 'simConfirmBtn')
        self.assertContains(resp, 'Processing Payment...')
        self.assertNotContains(resp, 'anvay-gold-coin')
        self.assertNotContains(resp, 'simCountdownSec')
