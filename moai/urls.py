# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.contrib.auth.views import LogoutView
from django.urls import path

from . import batch_review, batch_views, views

urlpatterns = [
    path("batches/", batch_views.index, name="batches"),
    path("batches/samples/<str:name>/", batch_views.sample, name="batch_sample"),
    path("batches/create/", batch_views.create, name="batch_create"),
    path("batches/<uuid:pk>/", batch_views.detail, name="batch"),
    path("batches/<uuid:pk>/status/", batch_views.status, name="batch_status"),
    path("batches/<uuid:pk>/upload/<uuid:item>/", batch_views.upload, name="batch_upload"),
    path("batches/<uuid:pk>/action/", batch_views.action, name="batch_action"),
    path("batches/<uuid:pk>/review/<uuid:item>/", batch_review.detail, name="batch_review"),
    path(
        "batches/<uuid:pk>/review/<uuid:item>/pages/<int:number>/",
        batch_review.page,
        name="batch_page",
    ),
    path(
        "batches/<uuid:pk>/review/<uuid:item>/feedback/",
        batch_review.feedback,
        name="batch_feedback",
    ),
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
