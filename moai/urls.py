# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.health, name="health"),
    path("login/", views.login, name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", views.worklist, name="worklist"),
    path("upload/", views.upload, name="upload"),
    path("sample/", views.sample, name="sample"),
    path("carlos/stored/", views.import_stored, name="import_stored"),
    path("documents/<uuid:pk>/", views.detail, name="detail"),
    path("documents/<uuid:pk>/pages/<int:number>/", views.page_image, name="page_image"),
    path("documents/<uuid:pk>/command/", views.command, name="command"),
    path("shadow/", views.dashboard, name="dashboard"),
    path("checks/", views.checks, name="checks"),
    path("setup/", views.setup, name="setup"),
]
