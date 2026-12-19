#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import os
import sys

from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "moai.settings")
    if sys.argv[1:2] == ["test"]:
        os.environ["MOAI_DEMO"] = "1"
    execute_from_command_line(sys.argv)
