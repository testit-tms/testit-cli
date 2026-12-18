
# flake8: noqa

# Import all APIs into this package.
# If you have many APIs here with many many models used in each API this may
# raise a `RecursionError`.
# In order to avoid this, import only the API that you directly need like:
#
#   from testit_cli.adapters_api.api.attachments_api import AttachmentsApi
#
# or import this package, but before doing it, use:
#
#   import sys
#   sys.setrecursionlimit(n)

# Import APIs into API package:
from testit_cli.adapters_api.api.attachments_api import AttachmentsApi
from testit_cli.adapters_api.api.auto_tests_api import AutoTestsApi
from testit_cli.adapters_api.api.configurations_api import ConfigurationsApi
from testit_cli.adapters_api.api.custom_attributes_api import CustomAttributesApi
from testit_cli.adapters_api.api.parameters_api import ParametersApi
from testit_cli.adapters_api.api.project_attributes_api import ProjectAttributesApi
from testit_cli.adapters_api.api.project_sections_api import ProjectSectionsApi
from testit_cli.adapters_api.api.project_test_plan_attributes_api import ProjectTestPlanAttributesApi
from testit_cli.adapters_api.api.project_work_items_api import ProjectWorkItemsApi
from testit_cli.adapters_api.api.projects_api import ProjectsApi
from testit_cli.adapters_api.api.sections_api import SectionsApi
from testit_cli.adapters_api.api.test_plans_api import TestPlansApi
from testit_cli.adapters_api.api.test_points_api import TestPointsApi
from testit_cli.adapters_api.api.test_results_api import TestResultsApi
from testit_cli.adapters_api.api.test_runs_api import TestRunsApi
from testit_cli.adapters_api.api.work_items_api import WorkItemsApi
from testit_cli.adapters_api.api.workflows_api import WorkflowsApi
