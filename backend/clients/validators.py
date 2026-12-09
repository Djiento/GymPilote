import re
import uuid
import warnings

from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, UnidentifiedImageError


MAX_PROFILE_PHOTO_SIZE = 5 * 1024 * 1024
MAX_PROFILE_PHOTO_PIXELS = 20_000_000
ALLOWED_IMAGE_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}
PHONE_PATTERN = re.compile(r"^\+?[\d\s().-]{6,30}$")


def validate_phone_number(value):
    if not value:
        return
    value = value.strip()
    if not PHONE_PATTERN.fullmatch(value) or sum(char.isdigit() for char in value) < 6:
        raise ValidationError(
            "Saisissez un numéro de téléphone valide (au moins 6 chiffres)."
        )


def validate_birth_date(value):
    if value and value > timezone.localdate():
        raise ValidationError("La date de naissance ne peut pas être future.")


def _read_image_format(upload):
    try:
        upload.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(upload)
            image_format = image.format
            width, height = image.size
            if width * height > MAX_PROFILE_PHOTO_PIXELS:
                raise ValidationError("L'image dépasse la résolution autorisée.")
            image.verify()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
    ) as exc:
        raise ValidationError("Le fichier envoyé n'est pas une image valide.") from exc
    finally:
        upload.seek(0)
    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Formats autorisés : JPEG, PNG et WebP.")
    return image_format


def validate_profile_photo(upload):
    if upload.size > MAX_PROFILE_PHOTO_SIZE:
        raise ValidationError("La photo ne peut pas dépasser 5 Mo.")
    _read_image_format(upload)


def client_profile_photo_path(instance, filename):
    image_format = _read_image_format(instance.profile_photo.file)
    extension = ALLOWED_IMAGE_FORMATS[image_format]
    return f"clients/{instance.organization_id}/{uuid.uuid4().hex}{extension}"
