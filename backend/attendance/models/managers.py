from django.core.exceptions import ValidationError
from django.db import models


class ImmutableHistoryQuerySet(models.QuerySet):
    def delete(self):
        raise ValidationError("Les journaux de présence ne peuvent pas être supprimés.")


class ImmutableHistoryManager(models.Manager.from_queryset(ImmutableHistoryQuerySet)):
    pass
