from decimal import Decimal
from io import BytesIO
from unittest.mock import MagicMock, patch
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.context import BaseContext
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from chatbot_app.models import AIChatbot, ChatHistory
from order_app.models import Order
from payment_app.models import GatewayConfig, Payment
from product_app.models import Product, ProductReview
from profile_app.models import AccountVerification, Admin, Customer, Gardener
from profile_app.security import hash_password, verify_password


def _py314_base_context_copy(self):
    duplicate = self.__class__.__new__(self.__class__)
    duplicate.__dict__.update(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate


BaseContext.__copy__ = _py314_base_context_copy


def _make_test_png(color=(34, 139, 34)):
    buf = BytesIO()
    Image.new('RGB', (40, 40), color).save(buf, format='PNG')
    buf.seek(0)
    return SimpleUploadedFile('leaf.png', buf.read(), content_type='image/png')


class AnvayEndToEndTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create(
            a_name='Root Admin',
            a_login_id='admin_t',
            a_gender='M',
            a_email='admint@anvay.in',
            a_password=hash_password('admin123'),
            a_phone='9800000001',
            a_addrs='HQ',
        )
        self.gardener = Gardener.objects.create(
            g_name='Ravi',
            g_login_id='gard_t',
            g_gender='M',
            g_business_name='GreenThumb',
            g_gst_no='29GST1234',
            g_email='gardt@anvay.in',
            g_password=hash_password('gard123'),
            g_phone='9811110001',
            g_addrs='Bengaluru',
        )
        self.customer = Customer.objects.create(
            c_name='Aarav',
            c_login_id='cust_t',
            c_gender='M',
            c_email='custt@anvay.in',
            c_password=hash_password('cust123'),
            c_phone='9822220001',
            c_addrs='Indiranagar',
        )
        self.approved_product = Product.objects.create(
            g_id=self.gardener,
            p_name='Monstera Test',
            p_category='Indoor',
            p_price=Decimal('500.00'),
            p_description='Bright indirect sun',
            p_image=_make_test_png(),
            p_stock=10,
            is_approved=True,
        )
        self.pending_product = Product.objects.create(
            g_id=self.gardener,
            p_name='Hidden Fig',
            p_category='Indoor',
            p_price=Decimal('900.00'),
            p_description='Pending approval',
            p_image=_make_test_png(),
            p_stock=5,
            is_approved=False,
        )
        self.rule = AIChatbot.objects.create(
            chat_rules='water,watering,moisture',
            chat_question='How often to water?',
            chat_response='Water when top 2 inches of soil feel dry.',
        )

    def _login(self, client, role, login_id, password):
        return client.post(
            reverse('login_role', args=[role]),
            {'role': role, 'login_id': login_id, 'password': password},
            follow=True,
        )

    def test_bcrypt_hashing_and_dynamic_login_id_update(self):
        self.assertTrue(self.customer.c_password.startswith('$2'))
        self.assertTrue(verify_password('cust123', self.customer.c_password))
        self.assertFalse(verify_password('wrong', self.customer.c_password))

        client = Client()
        resp = self._login(client, 'Customer', 'cust_t', 'cust123')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Aarav')

        # Update login_id dynamically
        resp = client.post(
            reverse('profile'),
            {
                'action': 'update_profile',
                'c_name': 'Aarav Updated',
                'c_login_id': 'cust_new_id',
                'c_gender': 'M',
                'c_email': 'custt@anvay.in',
                'c_phone': '9822220001',
                'c_addrs': 'Koramangala',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.c_login_id, 'cust_new_id')

        # Sign out and sign back in with new login_id
        client.get(reverse('logout'))
        resp = self._login(client, 'Customer', 'cust_new_id', 'cust123')
        self.assertContains(resp, 'Aarav Updated')

    def test_catalog_visibility_and_admin_approval_flow(self):
        client = Client()
        resp = client.get(reverse('product_catalog'))
        self.assertContains(resp, 'Monstera Test')
        self.assertNotContains(resp, 'Hidden Fig')

        # Gardener adds a new product (starts unapproved)
        self._login(client, 'Gardener', 'gard_t', 'gard123')
        resp = client.post(
            reverse('add_product'),
            {
                'p_name': 'Rose Sapling',
                'p_category': 'Outdoor',
                'p_price': '250.00',
                'p_stock': '8',
                'p_description': 'Needs morning sunlight.',
                'p_image': _make_test_png(),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        rose = Product.objects.get(p_name='Rose Sapling')
        self.assertFalse(rose.is_approved)

        # Admin approves it
        client.get(reverse('logout'))
        self._login(client, 'Admin', 'admin_t', 'admin123')
        client.post(reverse('toggle_product_approval', args=[rose.p_id]))
        rose.refresh_from_db()
        self.assertTrue(rose.is_approved)

    @override_settings(RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET='')
    def test_cart_razorpay_checkout_receipt_invoice_cancel_and_refund(self):
        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')

        # Add 2 units to cart
        client.post(reverse('add_to_cart', args=[self.approved_product.p_id]), {'quantity': 2})
        resp = client.get(reverse('checkout'))
        self.assertEqual(resp.status_code, 200)

        # Create Razorpay order (simulated fallback)
        rzp_resp = client.post(
            reverse('create_razorpay_order'),
            data='{}',
            content_type='application/json',
        )
        self.assertEqual(rzp_resp.status_code, 200)
        rzp_data = rzp_resp.json()
        self.assertEqual(rzp_data['amount'], 100000)

        # Complete checkout payment
        pay_resp = client.post(
            reverse('complete_checkout_payment'),
            data={
                'pay_method': 'UPI',
                'method_detail': 'UPI (success@razorpay)',
                'razorpay_order_id': rzp_data['razorpay_order_id'],
                'razorpay_payment_id': 'pay_sim_test01',
                'is_simulated': True,
            },
            content_type='application/json',
        )
        self.assertEqual(pay_resp.status_code, 200)
        self.assertTrue(pay_resp.json()['success'])

        self.approved_product.refresh_from_db()
        self.assertEqual(self.approved_product.p_stock, 8)

        order = Order.objects.get(c_id=self.customer, p_id=self.approved_product)
        self.assertTrue(order.o_track_no.startswith('ANV-'))
        self.assertEqual(order.o_status, 'Pending')

        payment = Payment.objects.get(o_id=order)
        self.assertEqual(payment.pay_status, 'Paid')
        self.assertEqual(payment.pay_amount, Decimal('1000.00'))

        # Printable HTML & PDF Receipt and Invoice
        self.assertEqual(client.get(reverse('payment_receipt_html', args=[payment.pay_id])).status_code, 200)
        pdf_rec = client.get(reverse('payment_receipt_pdf', args=[payment.pay_id]))
        self.assertEqual(pdf_rec.status_code, 200)
        self.assertEqual(pdf_rec['Content-Type'], 'application/pdf')

        self.assertEqual(client.get(reverse('order_invoice_html', args=[order.o_id])).status_code, 200)
        pdf_inv = client.get(reverse('order_invoice_pdf', args=[order.o_id]))
        self.assertEqual(pdf_inv.status_code, 200)
        self.assertEqual(pdf_inv['Content-Type'], 'application/pdf')

        # Admin initiates refund -> sets Refunded, Cancelled, restores stock
        client.get(reverse('logout'))
        self._login(client, 'Admin', 'admin_t', 'admin123')
        client.post(reverse('admin_refund_payment', args=[payment.pay_id]))

        payment.refresh_from_db()
        order.refresh_from_db()
        self.approved_product.refresh_from_db()
        self.assertEqual(payment.pay_status, 'Refunded')
        self.assertEqual(order.o_status, 'Cancelled')
        self.assertEqual(self.approved_product.p_stock, 10)

    def test_customer_cancel_pending_order_restores_stock(self):
        order = Order.objects.create(
            c_id=self.customer,
            p_id=self.approved_product,
            o_quantity=3,
            o_total_amt=Decimal('1500.00'),
            o_status='Pending',
            o_track_no='ANV-TEST01',
        )
        Product.objects.filter(p_id=self.approved_product.p_id).update(p_stock=7)

        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')
        client.post(reverse('cancel_order', args=[order.o_id]))

        order.refresh_from_db()
        self.approved_product.refresh_from_db()
        self.assertEqual(order.o_status, 'Cancelled')
        self.assertEqual(self.approved_product.p_stock, 10)

    def test_chatbot_rule_lookup_live_order_and_image_upload(self):
        Order.objects.create(
            c_id=self.customer,
            p_id=self.approved_product,
            o_quantity=1,
            o_total_amt=Decimal('500.00'),
            o_status='Shipped',
            o_track_no='ANV-999888',
        )
        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')

        # Rule match
        resp1 = client.post(reverse('chatbot_ask'), {'message': 'How often should I water?'})
        self.assertEqual(resp1.status_code, 200)
        self.assertIn('top 2 inches', resp1.json()['reply'])

        # Live order lookup
        resp2 = client.post(reverse('chatbot_ask'), {'message': 'Track ANV-999888'})
        self.assertEqual(resp2.status_code, 200)
        self.assertIn('Shipped', resp2.json()['reply'])

        # Plant image upload analysis
        resp3 = client.post(
            reverse('chatbot_ask'),
            {'message': 'Check my leaf', 'image': _make_test_png(color=(30, 160, 40))},
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertIn('Visual Leaf Scan', resp3.json()['reply'])
        self.assertEqual(ChatHistory.objects.count(), 3)

    def test_admin_user_verification(self):
        client = Client()
        self._login(client, 'Admin', 'admin_t', 'admin123')
        client.post(reverse('admin_verify_user', args=['Gardener', self.gardener.g_id]))
        ver = AccountVerification.objects.get(role='Gardener', user_id=self.gardener.g_id)
        self.assertTrue(ver.is_verified)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_demo', RAZORPAY_KEY_SECRET='secret_demo')
    @patch('payment_app.views.razorpay.Client')
    def test_live_razorpay_sdk_flow_and_refund(self, mock_client_cls):
        mock_sdk = MagicMock()
        mock_sdk.order.create.return_value = {
            'id': 'order_rzp_live123',
            'amount': 50000,
            'currency': 'INR',
        }
        mock_sdk.utility.verify_payment_signature.return_value = True
        mock_sdk.payment.fetch.return_value = {
            'method': 'card',
            'card': {'network': 'Visa', 'last4': '1111'},
        }
        mock_sdk.payment.refund.return_value = {'id': 'rfnd_live123', 'status': 'processed'}
        mock_client_cls.return_value = mock_sdk

        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')
        client.post(reverse('add_to_cart', args=[self.approved_product.p_id]), {'quantity': 1})

        rzp_resp = client.post(
            reverse('create_razorpay_order'),
            data='{}',
            content_type='application/json',
        )
        self.assertEqual(rzp_resp.status_code, 200)
        rzp_data = rzp_resp.json()
        self.assertFalse(rzp_data['simulated'])
        self.assertEqual(rzp_data['razorpay_order_id'], 'order_rzp_live123')

        pay_resp = client.post(
            reverse('complete_checkout_payment'),
            data={
                'pay_method': 'UPI',
                'razorpay_order_id': 'order_rzp_live123',
                'razorpay_payment_id': 'pay_rzp_live123',
                'razorpay_signature': 'sig_valid',
                'is_simulated': False,
            },
            content_type='application/json',
        )
        self.assertEqual(pay_resp.status_code, 200)
        payment = Payment.objects.get(c_id=self.customer)
        self.assertEqual(payment.pay_method, 'Card')
        self.assertFalse(payment.meta.is_simulated)
        self.assertIn('Visa', payment.meta.method_detail)

        # Admin refund invokes Razorpay SDK payment.refund
        client.get(reverse('logout'))
        self._login(client, 'Admin', 'admin_t', 'admin123')
        client.post(reverse('admin_refund_payment', args=[payment.pay_id]))
        mock_sdk.payment.refund.assert_called_once_with('pay_rzp_live123', {'amount': 50000})
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, 'Refunded')

    @override_settings(RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET='')
    def test_checkout_redirects_to_razorpay_gateway_and_completes(self):
        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')

        # Buy Now goes straight to checkout
        buy_resp = client.post(reverse('buy_now', args=[self.approved_product.p_id]), {'quantity': 2})
        self.assertRedirects(buy_resp, reverse('checkout'))

        # Submitting Checkout redirects to Razorpay Gateway Page
        chk_resp = client.post(
            reverse('checkout'),
            {'c_phone': '9822229999', 'c_addrs': 'New Address Bengaluru', 'pay_method': 'Card'},
        )
        self.assertEqual(chk_resp.status_code, 302)
        self.assertIn(reverse('razorpay_gateway'), chk_resp.url)

        # Render Razorpay Gateway page
        gw_get = client.get(chk_resp.url)
        self.assertEqual(gw_get.status_code, 200)
        self.assertContains(gw_get, 'Razorpay Secure Checkout')

        # Submit simulated gateway payment -> redirects to receipt
        gw_post = client.post(
            reverse('razorpay_gateway'),
            {
                'pay_method': 'Card',
                'method_detail': 'Card ending 1111',
                'razorpay_order_id': 'order_anv_gw1',
                'is_simulated': 'true',
            },
        )
        self.assertEqual(gw_post.status_code, 302)
        self.assertIn('/payments/receipt/', gw_post.url)
        self.assertEqual(Order.objects.filter(c_id=self.customer).count(), 1)

    def test_reviews_public_tracker_admin_csv_and_gateway_settings(self):
        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')

        # Submit product review
        client.post(
            reverse('add_product_review', args=[self.approved_product.p_id]),
            {'rating': 5, 'comment': 'Lush green foliage!'},
        )
        self.assertEqual(ProductReview.objects.count(), 1)
        detail_resp = client.get(reverse('product_detail', args=[self.approved_product.p_id]))
        self.assertContains(detail_resp, 'Lush green foliage!')

        # Filter catalog
        cat_resp = client.get(reverse('product_catalog'), {'min_price': '400', 'in_stock': '1', 'sort': 'rating'})
        self.assertContains(cat_resp, 'Monstera Test')

        # Public Order Tracker
        order = Order.objects.create(
            c_id=self.customer,
            p_id=self.approved_product,
            o_quantity=1,
            o_total_amt=Decimal('500.00'),
            o_status='Confirmed',
            o_track_no='ANV-777888',
        )
        client.get(reverse('logout'))
        trk_resp = client.get(reverse('track_order_public'), {'track_no': 'ANV-777888'})
        self.assertEqual(trk_resp.status_code, 200)
        self.assertContains(trk_resp, 'Confirmed')

        # Admin CSV exports & Gateway Settings
        self._login(client, 'Admin', 'admin_t', 'admin123')
        self.assertEqual(client.get(reverse('admin_orders_csv'))['Content-Type'], 'text/csv')
        self.assertEqual(client.get(reverse('admin_payments_csv'))['Content-Type'], 'text/csv')

        client.post(
            reverse('admin_gateway_settings'),
            {'action': 'save', 'razorpay_key_id': 'rzp_test_abc123', 'razorpay_key_secret': 'sec_xyz'},
        )
        cfg = GatewayConfig.objects.first()
        self.assertEqual(cfg.razorpay_key_id, 'rzp_test_abc123')

        # Admin create verified Gardener
        client.post(
            reverse('admin_create_user', args=['Gardener']),
            {
                'g_name': 'Suresh',
                'g_login_id': 'suresh_g',
                'g_gender': 'M',
                'g_business_name': 'Lotus Blooms',
                'g_gst_no': '',
                'g_email': 'suresh@anvay.in',
                'g_phone': '9811119999',
                'g_addrs': 'Mysuru',
                'password': 'pass123',
                'confirm_password': 'pass123',
            },
        )
        self.assertTrue(Gardener.objects.filter(g_login_id='suresh_g').exists())

    @override_settings(RAZORPAY_WEBHOOK_SECRET='whsec_test_anvay')
    def test_razorpay_webhook_payment_captured_and_refund(self):
        import hashlib
        import hmac
        import json

        client = Client()
        payload = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_9001',
                        'order_id': 'order_wh_9001',
                        'method': 'upi',
                        'notes': {
                            'c_id': str(self.customer.c_id),
                            'cart': json.dumps({str(self.approved_product.p_id): 2}),
                            'order_id': '',
                            'method': 'UPI',
                        },
                    }
                }
            },
        }
        raw_body = json.dumps(payload).encode('utf-8')
        sig = hmac.new(b'whsec_test_anvay', raw_body, hashlib.sha256).hexdigest()

        # Invalid signature rejected
        bad_resp = client.post(
            reverse('razorpay_webhook'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='invalid_sig',
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Valid signature creates Order + Payment idempotently
        ok_resp = client.post(
            reverse('razorpay_webhook'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()['status'], 'processed')
        self.approved_product.refresh_from_db()
        self.assertEqual(self.approved_product.p_stock, 8)
        self.assertEqual(Payment.objects.filter(c_id=self.customer, pay_status='Paid').count(), 1)

        # Duplicate webhook event is idempotent
        dup_resp = client.post(
            reverse('razorpay_webhook'),
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
        )
        self.assertEqual(dup_resp.json()['status'], 'already_processed')
        self.assertEqual(Payment.objects.filter(c_id=self.customer).count(), 1)

        # Refund webhook restores stock & marks Refunded + Cancelled
        refund_payload = {
            'event': 'refund.processed',
            'payload': {'refund': {'entity': {'id': 'rfnd_wh_1', 'payment_id': 'pay_wh_9001'}}},
        }
        refund_body = json.dumps(refund_payload).encode('utf-8')
        refund_sig = hmac.new(b'whsec_test_anvay', refund_body, hashlib.sha256).hexdigest()
        rf_resp = client.post(
            reverse('razorpay_webhook'),
            data=refund_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=refund_sig,
        )
        self.assertEqual(rf_resp.status_code, 200)
        self.approved_product.refresh_from_db()
        self.assertEqual(self.approved_product.p_stock, 10)
        self.assertEqual(Payment.objects.get(c_id=self.customer).pay_status, 'Refunded')
        self.assertEqual(Order.objects.get(c_id=self.customer).o_status, 'Cancelled')

    @override_settings(RAZORPAY_KEY_ID='rzp_test_demo', RAZORPAY_KEY_SECRET='secret_demo')
    @patch('payment_app.views.verify_payment_link_callback', return_value=True)
    @patch('payment_app.views.create_payment_link')
    def test_razorpay_payment_link_redirect_and_callback(self, mock_create_plink, mock_verify_plink):
        mock_create_plink.return_value = {'id': 'plink_test_1', 'short_url': 'https://rzp.io/rzp/test123'}

        client = Client()
        self._login(client, 'Customer', 'cust_t', 'cust123')
        client.post(reverse('add_to_cart', args=[self.approved_product.p_id]), {'quantity': 1})

        # Redirects straight to external https://rzp.io/... URL
        resp = client.get(reverse('razorpay_payment_link'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, 'https://rzp.io/rzp/test123')

        cb_url = mock_create_plink.call_args.kwargs['callback_url']
        ctx_query = cb_url.split('ctx=')[1]

        # Callback completes order and redirects to receipt
        cb_resp = client.get(
            reverse('razorpay_payment_link_callback'),
            {
                'ctx': ctx_query,
                'razorpay_payment_id': 'pay_plink_123',
                'razorpay_payment_link_id': 'plink_test_1',
                'razorpay_payment_link_reference_id': 'anv_ref_1',
                'razorpay_payment_link_status': 'paid',
                'razorpay_signature': 'sig_plink_ok',
            },
        )
        self.assertEqual(cb_resp.status_code, 302)
        self.assertIn('/payments/receipt/', cb_resp.url)
        self.assertEqual(Order.objects.filter(c_id=self.customer).count(), 1)
        mock_verify_plink.assert_called_once()

        # Test Mode ?sim=1 renders offline simulator even when test keys exist
        client.post(reverse('add_to_cart', args=[self.approved_product.p_id]), {'quantity': 1})
        sim_resp = client.get(f"{reverse('razorpay_gateway')}?sim=1")
        self.assertContains(sim_resp, 'TEST SIMULATOR')


class AnvayValidationTests(TestCase):
    """Verify strict server-side validations across Profile, Product, Order, Payment, and Chatbot."""

    def setUp(self):
        self.admin = Admin.objects.create(
            a_name='Root Admin',
            a_login_id='val_admin',
            a_gender='M',
            a_email='val_admin@anvay.in',
            a_password=hash_password('admin123'),
            a_phone='9800000010',
            a_addrs='Admin HQ Bengaluru',
        )
        self.gardener = Gardener.objects.create(
            g_name='Riya Patel',
            g_login_id='val_gardener',
            g_gender='F',
            g_business_name='Leafy Haven',
            g_gst_no='29ABCDE1234F1Z5',
            g_email='val_gard@anvay.in',
            g_password=hash_password('gard123'),
            g_phone='9811110010',
            g_addrs='Indiranagar Bengaluru',
        )
        AccountVerification.objects.create(role='Gardener', user_id=self.gardener.g_id, is_verified=True)

        self.customer = Customer.objects.create(
            c_name='Kiran Rao',
            c_login_id='val_cust',
            c_gender='M',
            c_email='val_cust@anvay.in',
            c_password=hash_password('cust123'),
            c_phone='9822220010',
            c_addrs='HSR Layout Bengaluru',
        )
        self.product = Product.objects.create(
            g_id=self.gardener,
            p_name='Calathea Orbifolia',
            p_category='Indoor',
            p_price=Decimal('650.00'),
            p_description='Broad striped leaves suited for indirect indoor light.',
            p_image=_make_test_png(),
            p_stock=5,
            is_approved=True,
        )

    def _login(self, client, role, login_id, password):
        return client.post(
            reverse('login_role', args=[role]),
            {'role': role, 'login_id': login_id, 'password': password},
        )

    def test_registration_and_profile_reject_invalid_inputs(self):
        client = Client()
        # Bad phone, bad GSTIN, weak numeric-only password, spaces in login_id, short address
        resp = client.post(
            reverse('register_role', args=['Gardener']),
            {
                'g_name': '1234',
                'g_login_id': 'bad user',
                'g_gender': 'M',
                'g_business_name': '12',
                'g_gst_no': 'INVALIDGST',
                'g_email': 'newgard@anvay.in',
                'g_phone': '12345',
                'g_addrs': 'Hi',
                'password': 'passwordonly',
                'confirm_password': 'passwordonly',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Gardener.objects.filter(g_email='newgard@anvay.in').exists())

        # Weak password rejected during customer profile password change
        self._login(client, 'Customer', 'val_cust', 'cust123')
        client.post(
            reverse('profile'),
            {
                'action': 'change_password',
                'current_password': 'cust123',
                'new_password': 'weak',
                'confirm_password': 'weak',
            },
        )
        self.customer.refresh_from_db()
        self.assertTrue(verify_password('cust123', self.customer.c_password))

    def test_product_upload_and_review_reject_invalid_data(self):
        client = Client()
        self._login(client, 'Gardener', 'val_gardener', 'gard123')

        fake_image = SimpleUploadedFile('not_an_image.txt', b'hello world', content_type='image/png')
        resp = client.post(
            reverse('add_product'),
            {
                'p_name': '12',
                'p_category': 'Indoor',
                'p_price': '0',
                'p_stock': '-5',
                'p_description': 'Too short',
                'p_image': fake_image,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Product.objects.count(), 1)

        # Invalid stock update (>100000 or negative) leaves stock unchanged
        client.post(reverse('update_stock', args=[self.product.p_id]), {'p_stock': '-10'})
        self.product.refresh_from_db()
        self.assertEqual(self.product.p_stock, 5)

        # Invalid rating / short review rejected
        client.get(reverse('logout'))
        self._login(client, 'Customer', 'val_cust', 'cust123')
        client.post(reverse('add_product_review', args=[self.product.p_id]), {'rating': '9', 'comment': 'ok'})
        self.assertEqual(ProductReview.objects.count(), 0)

    def test_checkout_tracking_payment_and_chatbot_reject_invalid_inputs(self):
        client = Client()
        self._login(client, 'Customer', 'val_cust', 'cust123')
        client.post(reverse('add_to_cart', args=[self.product.p_id]), {'quantity': 1})

        # Invalid checkout phone/address re-renders checkout and does not save bad contact info
        chk_resp = client.post(
            reverse('checkout'),
            {'c_phone': '12345', 'c_addrs': 'AB', 'pay_method': 'UPI'},
        )
        self.assertEqual(chk_resp.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.c_phone, '9822220010')
        self.assertEqual(self.customer.c_addrs, 'HSR Layout Bengaluru')

        # Simulated payment rejects failure@razorpay and malformed UPI/Card details
        fail_upi = client.post(
            reverse('complete_checkout_payment'),
            data={
                'pay_method': 'UPI',
                'method_detail': 'UPI (failure@razorpay)',
                'is_simulated': True,
            },
            content_type='application/json',
        )
        self.assertEqual(fail_upi.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)

        # Invalid public tracking format rejected
        trk = client.get(reverse('track_order_public'), {'track_no': 'BAD-CODE!'})
        self.assertEqual(trk.status_code, 200)
        self.assertContains(trk, 'Tracking ID must follow format ANV-XXXXXX')

        # Chatbot rejects oversized message and fake image file
        long_msg_resp = client.post(reverse('chatbot_ask'), {'message': 'A' * 501})
        self.assertEqual(long_msg_resp.status_code, 400)

        bad_img_resp = client.post(
            reverse('chatbot_ask'),
            {
                'message': 'Check leaf',
                'image': SimpleUploadedFile('bad.png', b'not-a-real-png', content_type='image/png'),
            },
        )
        self.assertEqual(bad_img_resp.status_code, 400)

        # Admin Razorpay gateway settings rejects malformed key_id
        client.get(reverse('logout'))
        self._login(client, 'Admin', 'val_admin', 'admin123')
        client.post(
            reverse('admin_gateway_settings'),
            {
                'action': 'save',
                'razorpay_key_id': 'bad_key',
                'razorpay_key_secret': 'short',
            },
        )
        self.assertFalse(GatewayConfig.objects.exists())

    def test_admin_dashboard_and_executive_reports(self):
        order = Order.objects.create(
            c_id=self.customer,
            p_id=self.product,
            o_quantity=2,
            o_total_amt=Decimal('1300.00'),
            o_status='Delivered',
            o_track_no='ANV-REP001',
        )
        Payment.objects.create(
            o_id=order,
            c_id=self.customer,
            pay_amount=Decimal('1300.00'),
            pay_method='UPI',
            pay_status='Paid',
        )

        client = Client()
        # Non-admin blocked from admin reports
        self._login(client, 'Customer', 'val_cust', 'cust123')
        self.assertEqual(client.get(reverse('admin_report')).status_code, 302)
        self.assertEqual(client.get(reverse('admin_report_pdf')).status_code, 302)

        client.get(reverse('logout'))
        self._login(client, 'Admin', 'val_admin', 'admin123')

        dash = client.get(reverse('dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'Platform Executive Report')
        self.assertContains(dash, 'Plain-English Summary')
        self.assertContains(dash, 'Leafy Haven')

        # Printable executive report + date filter + invalid date validation
        rep = client.get(reverse('admin_report'), {'period': '7d'})
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, 'Key Executive Takeaways')

        bad_range = client.get(
            reverse('admin_report'),
            {'period': 'custom', 'start': '2026-12-20', 'end': '2026-12-01'},
        )
        self.assertEqual(bad_range.status_code, 200)
        self.assertContains(bad_range, 'Start date cannot be later than end date.')

        # Downloadable PDF report
        pdf_resp = client.get(reverse('admin_report_pdf'), {'period': 'all'})
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp['Content-Type'], 'application/pdf')

    def test_services_showcase_and_nearby_gardeners_maps_api(self):
        # Add an approved Service to the gardener and test landing, services catalog, and Maps API
        Product.objects.create(
            g_id=self.gardener,
            p_name='Terrace Care Visit',
            p_category='Service',
            p_price=Decimal('999.00'),
            p_description='Complete pruning, soil aeration, and organic feed visit.',
            p_image=_make_test_png(),
            p_stock=10,
            is_approved=True,
        )

        client = Client()
        land = client.get(reverse('landing'))
        self.assertEqual(land.status_code, 200)
        self.assertContains(land, 'Calathea Orbifolia')
        self.assertContains(land, 'Terrace Care Visit')
        self.assertContains(land, 'Find Verified Gardeners Near You')

        srv = client.get(reverse('services_catalog'))
        self.assertEqual(srv.status_code, 200)
        self.assertContains(srv, 'Terrace Care Visit')
        self.assertNotContains(srv, 'Calathea Orbifolia')

        map_page = client.get(reverse('nearby_gardeners'))
        self.assertEqual(map_page.status_code, 200)
        self.assertContains(map_page, 'Leafy Haven')

        # API sorted by distance from Bengaluru center
        api_ok = client.get(
            reverse('api_nearby_gardeners'),
            {'lat': '12.9716', 'lng': '77.5946', 'radius': '50', 'category': 'Service'},
        )
        self.assertEqual(api_ok.status_code, 200)
        data = api_ok.json()
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['gardeners'][0]['business_name'], 'Leafy Haven')
        self.assertIsNotNone(data['gardeners'][0]['distance_km'])

        # Reject invalid coordinates
        api_bad = client.get(reverse('api_nearby_gardeners'), {'lat': '999', 'lng': '77'})
        self.assertEqual(api_bad.status_code, 400)
