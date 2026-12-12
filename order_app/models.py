from django.db import models

ORDER_STATUS_CHOICES = [
    ('Pending', 'Pending'),
    ('Confirmed', 'Confirmed'),
    ('Shipped', 'Shipped'),
    ('Delivered', 'Delivered'),
    ('Cancelled', 'Cancelled'),
]


class Order(models.Model):
    """Customer order for a specific Product."""

    o_id = models.AutoField(primary_key=True)
    c_id = models.ForeignKey(
        'profile_app.Customer',
        on_delete=models.CASCADE,
        related_name='orders',
        db_column='c_id',
    )
    p_id = models.ForeignKey(
        'product_app.Product',
        on_delete=models.CASCADE,
        related_name='orders',
        db_column='p_id',
    )
    o_quantity = models.IntegerField()
    o_total_amt = models.DecimalField(max_digits=10, decimal_places=2)
    o_date = models.DateField(auto_now_add=True)
    o_status = models.CharField(max_length=10, default='Pending', choices=ORDER_STATUS_CHOICES)
    o_track_no = models.CharField(max_length=15, null=True, blank=True)

    class Meta:
        db_table = 'Order'

    def __str__(self):
        return f"Order #{self.o_id} ({self.o_track_no or 'No Track'}) - {self.o_status}"
