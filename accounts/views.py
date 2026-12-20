from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

class LoginThrottle(ScopedRateThrottle):
    scope = "login"

class ThrottledTokenObtainPairView(TokenObtainPairView):
    throttle_classes = [LoginThrottle]

class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [LoginThrottle]

@api_view(["GET"])
def me(request):
    return Response({"username": request.user.username,
                     "role": "admin" if request.user.is_staff else "staff"})
