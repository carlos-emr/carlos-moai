# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "moai.settings")
application = get_wsgi_application()
