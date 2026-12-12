from django.db import models

GENDER_CHOICES = [
    ('M', 'Male'),
    ('F', 'Female'),
    ('O', 'Other'),
]


class Admin(models.Model):
    """Platform administrator account with BCrypt-hashed password."""

    a_id = models.AutoField(primary_key=True)
    a_name = models.CharField(max_length=25)
    a_login_id = models.CharField(max_length=25, unique=True)
    a_gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    a_email = models.EmailField(max_length=25, unique=True)
    a_password = models.CharField(max_length=255)
    a_phone = models.CharField(max_length=13)
    a_addrs = models.TextField(max_length=100)

    class Meta:
        db_table = 'Admin'

    def __str__(self):
        return f"{self.a_name} ({self.a_login_id})"


class Gardener(models.Model):
    """Nursery/gardener vendor account with business and optional GST details."""

    g_id = models.AutoField(primary_key=True)
    g_name = models.CharField(max_length=25)
    g_login_id = models.CharField(max_length=25, unique=True)
    g_gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    g_business_name = models.CharField(max_length=25)
    g_gst_no = models.CharField(max_length=25, unique=True, null=True, blank=True)
    g_email = models.EmailField(max_length=25, unique=True)
    g_password = models.CharField(max_length=255)
    g_phone = models.CharField(max_length=13)
    g_addrs = models.TextField(max_length=100)

    class Meta:
        db_table = 'Gardener'

    def __str__(self):
        return f"{self.g_business_name} ({self.g_login_id})"


class Customer(models.Model):
    """Customer buyer account."""

    c_id = models.AutoField(primary_key=True)
    c_name = models.CharField(max_length=25)
    c_login_id = models.CharField(max_length=25, unique=True)
    c_gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    c_email = models.EmailField(max_length=25, unique=True)
    c_password = models.CharField(max_length=255)
    c_phone = models.CharField(max_length=13)
    c_addrs = models.TextField(max_length=100)

    class Meta:
        db_table = 'Customer'

    def __str__(self):
        return f"{self.c_name} ({self.c_login_id})"


class AccountVerification(models.Model):
    """Tracks Admin verification status for Gardener and Customer accounts."""

    ROLE_CHOICES = [
        ('Gardener', 'Gardener'),
        ('Customer', 'Customer'),
    ]

    v_id = models.AutoField(primary_key=True)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    user_id = models.IntegerField()
    is_verified = models.BooleanField(default=False)
    verified_by = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='verifications'
    )
    verified_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'AccountVerification'
        unique_together = ('role', 'user_id')

    def __str__(self):
        return f"{self.role} #{self.user_id} - {'Verified' if self.is_verified else 'Unverified'}"


class GardenerLocation(models.Model):
    """Stores map coordinates and service coverage radius for each Gardener / Nursery."""

    loc_id = models.AutoField(primary_key=True)
    gardener = models.OneToOneField(
        Gardener, on_delete=models.CASCADE, related_name='location'
    )
    latitude = models.FloatField()
    longitude = models.FloatField()
    city = models.CharField(max_length=40, blank=True, default='')
    service_radius_km = models.PositiveIntegerField(default=15)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'GardenerLocation'

    def __str__(self):
        return f"{self.gardener.g_business_name} ({self.latitude:.4f}, {self.longitude:.4f})"
