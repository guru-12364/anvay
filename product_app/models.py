from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

CATEGORY_CHOICES = [
    ('Indoor', 'Indoor'),
    ('Outdoor', 'Outdoor'),
    ('Seeds', 'Seeds'),
    ('Fertilizer', 'Fertilizer'),
    ('Tools', 'Tools'),
    ('Service', 'Service'),
]


class Product(models.Model):
    """Plant, gardening supply, or gardening service listed by a Gardener."""

    p_id = models.AutoField(primary_key=True)
    g_id = models.ForeignKey(
        'profile_app.Gardener',
        on_delete=models.CASCADE,
        related_name='products',
        db_column='g_id',
    )
    p_name = models.CharField(max_length=25)
    p_category = models.CharField(max_length=10, choices=CATEGORY_CHOICES)
    p_price = models.DecimalField(max_digits=10, decimal_places=2)
    p_description = models.TextField(max_length=150)
    p_image = models.ImageField(upload_to='products/')
    p_stock = models.IntegerField(default=0)
    is_approved = models.BooleanField(default=False)

    class Meta:
        db_table = 'Product'

    def __str__(self):
        return f"{self.p_name} ({self.p_category})"


class ProductReview(models.Model):
    """Customer rating and botanical review for an approved product."""

    review_id = models.AutoField(primary_key=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    customer = models.ForeignKey('profile_app.Customer', on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=250)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ProductReview'
        unique_together = ('product', 'customer')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.product.p_name} - {self.rating}/5 by {self.customer.c_name}"
