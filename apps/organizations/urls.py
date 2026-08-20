from rest_framework.routers import DefaultRouter

from apps.organizations.views import TeamViewSet

app_name = "organizations"

router = DefaultRouter()
router.register("teams", TeamViewSet, basename="team")

urlpatterns = router.urls
