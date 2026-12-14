import json

from django.test import RequestFactory, TestCase

from core.views import api_server_error


class ApiServerErrorTests(TestCase):
    def test_api_errors_return_generic_json_without_internal_details(self):
        request = RequestFactory().get(
            "/api/financial-reports/payments/",
            HTTP_ACCEPT="application/json",
        )

        response = api_server_error(request)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(
            json.loads(response.content),
            {"detail": "Une erreur interne est survenue. Réessayez plus tard."},
        )
