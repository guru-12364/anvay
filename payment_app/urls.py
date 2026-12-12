from django.urls import path
from . import views

urlpatterns = [
    path('gateway/', views.razorpay_gateway_page, name='razorpay_gateway'),
    path('gateway/<int:o_id>/', views.razorpay_gateway_page, name='razorpay_gateway_order'),
    path('payment-link/', views.razorpay_payment_link_redirect, name='razorpay_payment_link'),
    path('payment-link/<int:o_id>/', views.razorpay_payment_link_redirect, name='razorpay_payment_link_order'),
    path('payment-link-callback/', views.razorpay_payment_link_callback, name='razorpay_payment_link_callback'),
    path('razorpay-callback/', views.razorpay_hosted_callback, name='razorpay_hosted_callback'),
    path('webhook/', views.razorpay_webhook, name='razorpay_webhook'),
    path('create-razorpay-order/', views.create_razorpay_order, name='create_razorpay_order'),
    path('complete/', views.complete_checkout_payment, name='complete_checkout_payment'),
    path('pay/<int:o_id>/', views.pay_existing_order, name='pay_existing_order'),
    path('my/', views.customer_payments, name='customer_payments'),
    path('gardener/', views.gardener_payments, name='gardener_payments'),
    path('admin/', views.admin_payments, name='admin_payments'),
    path('admin/export-csv/', views.admin_payments_csv, name='admin_payments_csv'),
    path('gateway-settings/', views.admin_gateway_settings, name='admin_gateway_settings'),
    path('<int:pay_id>/refund/', views.admin_refund_payment, name='admin_refund_payment'),
    path('receipt/<int:pay_id>/', views.payment_receipt_html, name='payment_receipt_html'),
    path('receipt/<int:pay_id>/verified/', views.payment_verified_coin_page, name='payment_verified_coin'),
    path('verified/', views.payment_verified_coin_page, name='payment_verified_coin_multi'),
    path('receipt/<int:pay_id>/pdf/', views.payment_receipt_pdf, name='payment_receipt_pdf'),
    path('invoice/<int:o_id>/', views.order_invoice_html, name='order_invoice_html'),
    path('invoice/<int:o_id>/pdf/', views.order_invoice_pdf, name='order_invoice_pdf'),
]
