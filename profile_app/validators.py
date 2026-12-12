"""Centralized strict input validators shared across all Anvay modules."""

import re
from io import BytesIO
from datetime import date
from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z\s.'-]{1,24}$")
LOGIN_ID_RE = re.compile(r'^[A-Za-z0-9_.-]{3,25}$')
PHONE_RE = re.compile(r'^(?:\+?91)?[6-9]\d{9}$')
BUSINESS_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\s&.'-]{2,24}$")
GSTIN_RE = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$')
PASSWORD_RE = re.compile(r'^(?=.*[A-Za-z])(?=.*\d)\S{6,64}$')
UPI_VPA_RE = re.compile(r'^[A-Za-z0-9._-]{2,50}@[A-Za-z]{2,25}$')
TRACK_NO_RE = re.compile(r'^ANV-[A-Z0-9]{4,11}$')
RAZORPAY_KEY_RE = re.compile(r'^rzp_(test|live)_[A-Za-z0-9]{4,60}$')
ALLOWED_IMAGE_FORMATS = {'PNG', 'JPEG', 'JPG', 'WEBP', 'GIF'}
RESERVED_LOGIN_IDS = {'all', 'null', 'none', 'undefined', 'system'}


def validate_person_name(value: str, label: str = 'Full name') -> str:
    cleaned = ' '.join((value or '').split())
    if not NAME_RE.match(cleaned):
        raise ValidationError(
            f"{label} must be 2–25 characters and contain only letters, spaces, dots, hyphens, or apostrophes."
        )
    return cleaned


def validate_login_id(value: str) -> str:
    cleaned = (value or '').strip()
    if not LOGIN_ID_RE.match(cleaned):
        raise ValidationError(
            'Login ID must be 3–25 characters using only letters, numbers, underscores (_), dots (.), or hyphens (-).'
        )
    if cleaned.lower() in RESERVED_LOGIN_IDS:
        raise ValidationError('This Login ID is reserved. Please choose another.')
    return cleaned


def validate_phone_number(value: str) -> str:
    raw = re.sub(r'[\s-]+', '', (value or '').strip())
    if not PHONE_RE.match(raw):
        raise ValidationError(
            'Enter a valid 10-digit Indian mobile number starting with 6–9 (optional +91 prefix).'
        )
    return raw


def validate_address(value: str, label: str = 'Address') -> str:
    cleaned = ' '.join((value or '').split())
    if len(cleaned) < 5 or len(cleaned) > 100:
        raise ValidationError(f'{label} must be between 5 and 100 characters.')
    if not re.search(r'[A-Za-z]', cleaned):
        raise ValidationError(f'{label} must include street, area, or city letters.')
    return cleaned


def validate_business_name(value: str) -> str:
    cleaned = ' '.join((value or '').split())
    if not BUSINESS_NAME_RE.match(cleaned) or not re.search(r'[A-Za-z]', cleaned):
        raise ValidationError(
            'Business name must be 3–25 characters using letters, digits, spaces, or & . - characters.'
        )
    return cleaned


def validate_gst_number(value: str | None) -> str | None:
    cleaned = (value or '').strip().upper()
    if not cleaned:
        return None
    if not GSTIN_RE.match(cleaned):
        raise ValidationError(
            'Enter a valid 15-character Indian GSTIN (e.g. 29ABCDE1234F1Z5), or leave blank.'
        )
    return cleaned


def validate_password_strength(value: str, label: str = 'Password') -> str:
    pwd = value or ''
    if not PASSWORD_RE.match(pwd):
        raise ValidationError(
            f'{label} must be 6–64 characters with no spaces and include at least one letter and one number.'
        )
    return pwd


def validate_uploaded_image(uploaded_file, max_mb: int = 5):
    if not uploaded_file:
        return uploaded_file
    if uploaded_file.size > max_mb * 1024 * 1024:
        raise ValidationError(f'Image size must not exceed {max_mb} MB.')
    try:
        pos = uploaded_file.tell() if hasattr(uploaded_file, 'tell') else 0
        raw_bytes = uploaded_file.read()
        with Image.open(BytesIO(raw_bytes)) as img:
            img_format = (img.format or '').upper()
            img.verify()
        if img_format not in ALLOWED_IMAGE_FORMATS:
            raise ValidationError('Only PNG, JPG, JPEG, WEBP, or GIF image files are allowed.')
        if hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(pos)
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValidationError('Upload a valid, non-corrupted image file (PNG, JPG, WEBP, or GIF).')
    return uploaded_file


def validate_upi_vpa(vpa: str) -> str:
    cleaned = (vpa or '').strip()
    if not UPI_VPA_RE.match(cleaned):
        raise ValidationError('Enter a valid UPI ID (e.g. yourname@okicici or success@razorpay).')
    if cleaned.lower() == 'failure@razorpay':
        raise ValidationError('Simulated UPI decline for failure@razorpay. Use success@razorpay.')
    return cleaned


def validate_card_expiry(exp: str) -> str:
    cleaned = (exp or '').strip()
    m = re.match(r'^(\d{2})/(\d{2})$', cleaned)
    if not m:
        raise ValidationError('Expiry must be in MM/YY format (e.g. 12/29).')
    month, year = int(m.group(1)), 2000 + int(m.group(2))
    if not (1 <= month <= 12):
        raise ValidationError('Card expiry month must be between 01 and 12.')
    today = date.today()
    if (year, month) < (today.year, today.month):
        raise ValidationError('Card has expired. Use a valid future expiry date.')
    return cleaned
