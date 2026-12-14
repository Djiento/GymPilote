from django.http import JsonResponse
from django.views.defaults import server_error


def api_server_error(request):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"detail": "Une erreur interne est survenue. Réessayez plus tard."},
            status=500,
        )
    return server_error(request)
