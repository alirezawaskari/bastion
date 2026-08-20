from django.urls import path

from apps.users import views

app_name = "users"

urlpatterns = [
    path("signup/", views.SignupView.as_view(), name="signup"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("refresh/", views.RefreshView.as_view(), name="refresh"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
    path("members/", views.MembershipListView.as_view(), name="member-list"),
    path("members/invite/", views.InviteMemberView.as_view(), name="member-invite"),
    path("members/<uuid:membership_id>/", views.RemoveMemberView.as_view(), name="member-remove"),
]
