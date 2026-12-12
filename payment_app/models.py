from django.db import models

PAYMENT_METHOD_CHOICES = [
    ('UPI', 'UPI'),
    ('Card', 'Card'),
    ('NetBanking', 'Net Banking'),
    ('Wallet', 'Wallet (MobiKwik)'),
]

PAYMENT_STATUS_CHOICES = [
    ('Paid', 'Paid'),
    ('Refunded', 'Refunded'),
]


class Payment(models.Model):
    """Payment transaction record tied to an Order and Customer."""

    pay_id = models.AutoField(primary_key=True)
    o_id = models.ForeignKey(
        'order_app.Order',
        on_delete=models.CASCADE,
        related_name='payments',
        db_column='o_id',
    )
    c_id = models.ForeignKey(
        'profile_app.Customer',
        on_delete=models.CASCADE,
        related_name='payments',
        db_column='c_id',
    )
    pay_amount = models.DecimalField(max_digits=10, decimal_places=2)
    pay_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES)
    pay_status = models.CharField(max_length=10, choices=PAYMENT_STATUS_CHOICES)
    pay_date = models.DateField(auto_now_add=True)

    class Meta:
        db_table = 'Payment'

    def __str__(self):
        return f"Payment #{self.pay_id} - {self.pay_method} ({self.pay_status})"


class PaymentTransactionMeta(models.Model):
    """Optional metadata storing Razorpay gateway identifiers and receipt details."""

    meta_id = models.AutoField(primary_key=True)
    payment = models.OneToOneField(
        Payment, on_delete=models.CASCADE, related_name='meta'
    )
    razorpay_order_id = models.CharField(max_length=64, blank=True, default='')
    razorpay_payment_id = models.CharField(max_length=64, blank=True, default='')
    method_detail = models.CharField(max_length=80, blank=True, default='')
    receipt_no = models.CharField(max_length=30, unique=True)
    is_simulated = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'PaymentTransactionMeta'

    def __str__(self):
        return f"{self.receipt_no} ({self.razorpay_payment_id})"


class GatewayConfig(models.Model):
    """Stores optional Admin-configured Razorpay API & Webhook credentials."""

    config_id = models.AutoField(primary_key=True)
    razorpay_key_id = models.CharField(max_length=80, blank=True, default='')
    razorpay_key_secret = models.CharField(max_length=120, blank=True, default='')
    razorpay_webhook_secret = models.CharField(max_length=120, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'GatewayConfig'

    def __str__(self):
        return f"Razorpay Config ({self.razorpay_key_id or 'Simulated Mode'})"
