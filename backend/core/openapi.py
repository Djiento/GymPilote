import re

from rest_framework import serializers

from drf_yasg import openapi
from drf_yasg.inspectors import FieldInspector
from drf_yasg.inspectors import SwaggerAutoSchema


class EmptyReadOnlyStringInspector(FieldInspector):
    """Do not document empty read-only outputs as strings requiring a character."""

    def process_result(self, result, method_name, obj, **kwargs):
        if (
            method_name == "field_to_swagger_object"
            and isinstance(obj, serializers.CharField)
            and obj.read_only
            and obj.default == ""
            and isinstance(result, openapi.Schema)
        ):
            result.pop("minLength", None)
        return result


class PathUniqueSwaggerAutoSchema(SwaggerAutoSchema):
    """Keep generated operation IDs unique for custom actions with same names."""

    def get_operation_id(self, operation_keys=None):
        base_id = super().get_operation_id(operation_keys)
        path_id = re.sub(r"[^a-zA-Z0-9]+", "_", self.path).strip("_")
        return f"{base_id}_{self.method.lower()}_{path_id}"
