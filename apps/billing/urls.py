from django.urls import path

from apps.billing import views

app_name = "billing"

urlpatterns = [
    path("plans/", views.PlanListView.as_view(), name="plan-list"),
    path("subscription/", views.CurrentSubscriptionView.as_view(), name="subscription"),
    path("subscription/change-plan/", views.ChangePlanView.as_view(), name="change-plan"),
    path("usage/", views.UsageSummaryView.as_view(), name="usage"),
]
