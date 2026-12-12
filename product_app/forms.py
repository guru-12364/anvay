import re
from decimal import Decimal
from django import forms
from profile_app.validators import validate_uploaded_image
from .models import CATEGORY_CHOICES, Product


class ProductForm(forms.ModelForm):
    """Validated form for adding or editing nursery products and gardening services."""

    class Meta:
        model = Product
        fields = ['p_name', 'p_category', 'p_price', 'p_stock', 'p_description', 'p_image']
        widgets = {
            'p_name': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'required': 'required',
                    'minlength': '3',
                    'maxlength': '25',
                    'placeholder': 'e.g. Monstera Deliciosa',
                }
            ),
            'p_category': forms.Select(choices=CATEGORY_CHOICES, attrs={'class': 'form-select', 'required': 'required'}),
            'p_price': forms.NumberInput(
                attrs={'class': 'form-control', 'required': 'required', 'step': '0.01', 'min': '1', 'max': '100000'}
            ),
            'p_stock': forms.NumberInput(
                attrs={'class': 'form-control', 'required': 'required', 'min': '0', 'max': '100000'}
            ),
            'p_description': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 3,
                    'required': 'required',
                    'minlength': '10',
                    'maxlength': '150',
                    'placeholder': 'Plant care tips, light, watering & dimensions (10-150 chars)',
                }
            ),
            'p_image': forms.ClearableFileInput(
                attrs={'class': 'form-control', 'accept': 'image/png,image/jpeg,image/webp,image/gif'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields['p_image'].required = True
            self.fields['p_image'].widget.attrs['required'] = 'required'

    def clean_p_name(self):
        name = ' '.join((self.cleaned_data.get('p_name') or '').split())
        if len(name) < 3 or len(name) > 25 or not re.search(r'[A-Za-z]', name):
            raise forms.ValidationError('Product name must be 3-25 characters and include letters.')
        return name

    def clean_p_price(self):
        price = self.cleaned_data.get('p_price')
        if price is None or price < Decimal('1.00') or price > Decimal('100000.00'):
            raise forms.ValidationError('Price must be between Rs. 1.00 and Rs. 1,00,000.00.')
        return price

    def clean_p_stock(self):
        stock = self.cleaned_data.get('p_stock')
        if stock is None or stock < 0 or stock > 100000:
            raise forms.ValidationError('Stock must be between 0 and 1,00,000 units.')
        return stock

    def clean_p_description(self):
        desc = (self.cleaned_data.get('p_description') or '').strip()
        if len(desc) < 10 or len(desc) > 150 or not re.search(r'[A-Za-z]', desc):
            raise forms.ValidationError('Description must be 10-150 characters with meaningful plant/service details.')
        return desc

    def clean_p_image(self):
        image = self.cleaned_data.get('p_image')
        if image and hasattr(image, 'file'):
            validate_uploaded_image(image, max_mb=5)
        elif not image and not self.instance.pk:
            raise forms.ValidationError('Please upload a product image (PNG, JPG, WEBP, or GIF up to 5 MB).')
        return image
