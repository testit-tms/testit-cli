import typing
from itertools import chain

import click

from .launch_filter import LaunchFilterError, parse_launch_filter, read_autotest_external_ids_file
from .models.config import Config
from .service_factory import ServiceFactory
from .testrun_metadata import parse_testrun_links, parse_testrun_tags
from .validation import validate_url, validate_url_optional, validate_uuid


@click.group()
def execute():
    pass


@execute.group()
def results():
    """Uploading the test results"""
    pass


class ExtraArgsForOption(click.Option):
    def __init__(self, *args, **kwargs):
        self.save_other_options = kwargs.pop('save_other_options', True)
        nargs = kwargs.pop('nargs', -1)
        assert nargs == -1, 'nargs, if set, must be -1 not {}'.format(nargs)
        super(ExtraArgsForOption, self).__init__(*args, **kwargs)
        self._previous_parser_process = None
        self._eat_all_parser = None

    def add_to_parser(self, parser, ctx):

        def parser_process(value, state):
            # method to hook to the parser.process
            done = False
            value = [value]
            if self.save_other_options:
                # grab everything up to the next option
                while state.rargs and not done:
                    for prefix in self._eat_all_parser.prefixes:
                        if state.rargs[0].startswith(prefix):
                            done = True
                    if not done:
                        value.append(state.rargs.pop(0))
            else:
                # grab everything remaining
                value += state.rargs
                state.rargs[:] = []
            value = tuple(value)

            # call the actual process
            self._previous_parser_process(value, state)

        retval = super(ExtraArgsForOption, self).add_to_parser(parser, ctx)
        for name in self.opts:
            our_parser = parser._long_opt.get(name) or parser._short_opt.get(name)
            if our_parser:
                self._eat_all_parser = our_parser
                self._previous_parser_process = our_parser.process
                our_parser.process = parser_process
                break
        return retval


_TESTRUN_TAGS_HELP = (
    "Test run tags: comma-separated or JSON array "
    "(smoke,nightly or [\"smoke\",\"nightly\"])"
)
_TESTRUN_LINKS_HELP = (
    "Test run links as JSON array "
    '([{"url":"https://ci.example/jobs/1","title":"CI Job","type":"Related"}]). '
    "Types: Related, BlockedBy, Defect, Issue, Requirement, Repository"
)
_AUTOTEST_LAYER_HELP = (
    "Default autotest pyramid layer for all imported tests "
    "(E2E, UI, API, Contract, Integration, Component, Unit, or any string)"
)


def _parse_autotest_layer(raw: typing.Optional[str]) -> typing.Optional[str]:
    if raw is None or not str(raw).strip():
        return None
    return str(raw).strip()


@results.command("upload")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-ci", "--configuration-id", type=str, envvar='TMS_CONFIGURATION_ID', required=True, help="Set configuration id (15dbb164-c1aa-4cbf-830c-8c01ae14f4fb)", callback=validate_uuid)
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', required=True, help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", callback=validate_uuid)
@click.option("-trt", "--testruntags", type=str, envvar='TMS_TEST_RUN_TAGS', default=None, help=_TESTRUN_TAGS_HELP)
@click.option("-trl", "--testrunlinks", type=str, envvar='TMS_TEST_RUN_LINKS', default=None, help=_TESTRUN_LINKS_HELP)
@click.option("-s", "--separator", type=str, help="Separate the classname value in the results into namespace and classname (.)", default=None)
@click.option("-ns", "--namespace", type=str, help="Set namespace (NameSpace01)", default=None)
@click.option("-cn", "--classname", type=str, help="Set classname (ClassName01)", default=None)
@click.option("-r", "--results", multiple=True, type=list, required=True, help="Set directory with results file (DIR)", cls=ExtraArgsForOption)
@click.option("-a", "--attachments", multiple=True, type=list, help="Path to attachments for test run (multiple)", default=[], cls=ExtraArgsForOption)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
@click.option("-iff", "--ignore-flaky-failure", is_flag=True, help="Ignore status flakyFailure in results")
@click.option("-al", "--autotest-layer", type=str, envvar='TMS_AUTOTEST_LAYER', default=None, help=_AUTOTEST_LAYER_HELP)
def upload_results(url, token, configuration_id, testrun_id, testruntags, testrunlinks, separator, namespace, classname, results, debug, attachments, disable_cert_validation, ignore_flaky_failure, autotest_layer):
    """Uploading results from different streams"""
    config = Config(
        url=url,
        token=token,
        configuration_id=configuration_id,
        testrun_id=testrun_id,
        testrun_tags=parse_testrun_tags(testruntags),
        testrun_links=parse_testrun_links(testrunlinks),
        separator=separator,
        namespace=namespace,
        classname=classname,
        results=list(chain.from_iterable(results)),
        is_debug=debug,
        paths_to_attachments=list(chain.from_iterable(attachments)),
        disable_cert_validation=disable_cert_validation,
        ignore_flaky_failure=ignore_flaky_failure,
        autotest_layer=_parse_autotest_layer(autotest_layer),
    )
    service = ServiceFactory().get(config)

    service.upload_results()


@results.command("import")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-pi", "--project-id", type=str, envvar='TMS_PROJECT_ID', required=True, help="Set project id (5236eb3f-7c05-46f9-a609-dc0278896464)", callback=validate_uuid)
@click.option("-ci", "--configuration-id", type=str, envvar='TMS_CONFIGURATION_ID', required=True, help="Set configuration id (15dbb164-c1aa-4cbf-830c-8c01ae14f4fb)", callback=validate_uuid)
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", default=None, callback=validate_uuid)
@click.option("-tn", "--testrun-name", type=str, envvar='TMS_TEST_RUN_NAME', help="Set test run name (TestRun01)", default=None)
@click.option("-trt", "--testruntags", type=str, envvar='TMS_TEST_RUN_TAGS', default=None, help=_TESTRUN_TAGS_HELP)
@click.option("-trl", "--testrunlinks", type=str, envvar='TMS_TEST_RUN_LINKS', default=None, help=_TESTRUN_LINKS_HELP)
@click.option("-s", "--separator", type=str, help="Separate the classname value in the results into namespace and classname (.)", default=None)
@click.option("-ns", "--namespace", type=str, help="Set namespace (NameSpace01)", default=None)
@click.option("-cn", "--classname", type=str, help="Set classname (ClassName01)", default=None)
@click.option("-r", "--results", multiple=True, type=list, required=True, help="Set directory with results file (DIR)", cls=ExtraArgsForOption)
@click.option("-a", "--attachments", multiple=True, type=list, help="Path to attachments for test run (multiple)", default=[], cls=ExtraArgsForOption)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
@click.option("-iff", "--ignore-flaky-failure", is_flag=True, help="Ignore status flakyFailure in results")
@click.option("-al", "--autotest-layer", type=str, envvar='TMS_AUTOTEST_LAYER', default=None, help=_AUTOTEST_LAYER_HELP)
def import_results(url, token, project_id, configuration_id, testrun_id, testrun_name, testruntags, testrunlinks, separator, namespace, classname, results, debug,
                   attachments, disable_cert_validation, ignore_flaky_failure, autotest_layer):
    """Uploading the first test results"""
    if testrun_id is not None and testrun_name is not None:
        click.echo("Illegal usage: `{}` are mutually exclusive arguments.".format(', '.join(["--testrun-id", "--testrun-name"])), err=True)

    config = Config(
        url=url,
        token=token,
        project_id=project_id,
        configuration_id=configuration_id,
        testrun_id=testrun_id,
        testrun_name=testrun_name,
        testrun_tags=parse_testrun_tags(testruntags),
        testrun_links=parse_testrun_links(testrunlinks),
        separator=separator,
        namespace=namespace,
        classname=classname,
        results=list(chain.from_iterable(results)),
        is_debug=debug,
        paths_to_attachments=list(chain.from_iterable(attachments)),
        disable_cert_validation=disable_cert_validation,
        ignore_flaky_failure=ignore_flaky_failure,
        autotest_layer=_parse_autotest_layer(autotest_layer),
    )
    service = ServiceFactory().get(config)

    service.import_results()


@execute.group()
def testrun():
    """Working with the test run"""
    pass


def _require_create_options(**required_options):
    """Validate empty-create required options when no subcommand is invoked."""
    for flag, value in required_options.items():
        if value is None or value == "":
            raise click.UsageError(f"Missing option '{flag}'.")


def _require_exactly_one_launch_source(
    test_plan_id: typing.Optional[str],
    launch_filter: typing.Optional[str],
    autotest_external_ids_file: typing.Optional[str],
) -> None:
    sources = [
        bool(test_plan_id),
        bool(launch_filter),
        bool(autotest_external_ids_file),
    ]
    if sum(sources) != 1:
        raise click.UsageError(
            "Provide exactly one of: --test-plan-id, --filter, or --autotest-external-ids-file"
        )


def _parse_launch_tags(launch_filter: typing.Optional[str]) -> typing.Optional[typing.List[str]]:
    if not launch_filter:
        return None
    try:
        return parse_launch_filter(launch_filter)
    except LaunchFilterError as exc:
        raise click.BadParameter(str(exc), param_hint="--filter") from exc


def _load_autotest_external_ids(path: typing.Optional[str]) -> typing.Optional[typing.List[str]]:
    if not path:
        return None
    autotest_external_ids = read_autotest_external_ids_file(path)
    if not autotest_external_ids:
        raise click.BadParameter(
            "Autotest external ids file is empty (no external IDs)",
            param_hint="--autotest-external-ids-file",
        )
    return autotest_external_ids


@testrun.group("create", invoke_without_command=True)
@click.pass_context
@click.option("-u", "--url", type=str, envvar='TMS_URL', default=None, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url_optional)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', default=None, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-pi", "--project-id", type=str, envvar='TMS_PROJECT_ID', default=None, help="Set project id (5236eb3f-7c05-46f9-a609-dc0278896464)", callback=validate_uuid)
@click.option("-tn", "--testrun-name", type=str, envvar='TMS_TEST_RUN_NAME', default=None, help="Set test run name (TestRun01)")
@click.option("-trt", "--testruntags", type=str, envvar='TMS_TEST_RUN_TAGS', default=None, help=_TESTRUN_TAGS_HELP)
@click.option("-trl", "--testrunlinks", type=str, envvar='TMS_TEST_RUN_LINKS', default=None, help=_TESTRUN_LINKS_HELP)
@click.option("-o", "--output", type=str, default=None, help="Set file path for output (FILE)")
@click.option("-a", "--attachments", multiple=True, type=list, help="Path to attachments for test run (multiple)", default=[], cls=ExtraArgsForOption)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def create_test_run(ctx, url, token, project_id, testrun_name, testruntags, testrunlinks, output, debug, attachments, disable_cert_validation):
    """Creating a new test run"""
    if ctx.invoked_subcommand is not None:
        return

    _require_create_options(
        **{"--url": url, "--token": token, "--project-id": project_id, "--output": output}
    )

    config = Config(
        url=url,
        token=token,
        project_id=project_id,
        testrun_name=testrun_name,
        testrun_tags=parse_testrun_tags(testruntags),
        testrun_links=parse_testrun_links(testrunlinks),
        is_debug=debug,
        output=output,
        paths_to_attachments=list(chain.from_iterable(attachments)),
        disable_cert_validation=disable_cert_validation,
    )
    service = ServiceFactory().get(config)

    service.create_test_run()


@create_test_run.command("launch")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-pi", "--project-id", type=str, envvar='TMS_PROJECT_ID', required=True, help="Set project id (5236eb3f-7c05-46f9-a609-dc0278896464)", callback=validate_uuid)
@click.option("-ci", "--configuration-id", type=str, envvar='TMS_CONFIGURATION_ID', required=True, help="Set configuration id (15dbb164-c1aa-4cbf-830c-8c01ae14f4fb)", callback=validate_uuid)
@click.option("-tpi", "--test-plan-id", type=str, envvar='TMS_TEST_PLAN_ID', default=None, help="Create run from test plan (UUID)", callback=validate_uuid)
@click.option("-f", "--filter", "launch_filter", type=str, default=None, help="TMS filter, e.g. tags=smoke,nightly")
@click.option("-af", "--autotest-external-ids-file", type=click.Path(exists=True, dir_okay=False, readable=True), default=None, help="File with autotest external IDs (one per line)")
@click.option("-tn", "--testrun-name", type=str, envvar='TMS_TEST_RUN_NAME', help="Set test run name (TestRun01)", default=None)
@click.option("-o", "--output", type=str, default=None, help="Optional file path to write test run id")
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def create_launch(url, token, project_id, configuration_id, test_plan_id, launch_filter, autotest_external_ids_file, testrun_name, output, debug, disable_cert_validation):
    """Create and fill a test run (by plan, tags, or external IDs)"""
    _require_exactly_one_launch_source(test_plan_id, launch_filter, autotest_external_ids_file)
    launch_tags = _parse_launch_tags(launch_filter)
    autotest_external_ids = _load_autotest_external_ids(autotest_external_ids_file)

    config = Config(
        url=url,
        token=token,
        project_id=project_id,
        configuration_id=configuration_id,
        test_plan_id=test_plan_id,
        launch_tags=launch_tags,
        autotest_external_ids=autotest_external_ids,
        testrun_name=testrun_name,
        is_debug=debug,
        output=output or "",
        disable_cert_validation=disable_cert_validation,
    )
    service = ServiceFactory().get(config)
    service.launch_test_run()


@testrun.command("complete")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', required=True, help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", callback=validate_uuid)
@click.option("-a", "--attachments", multiple=True, type=list, help="Path to attachments for test run (multiple)", default=[], cls=ExtraArgsForOption)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def complete_test_run(url, token, testrun_id, debug, attachments, disable_cert_validation):
    """Completing the test run"""
    config = Config(
        url=url,
        token=token,
        testrun_id=testrun_id,
        is_debug=debug,
        paths_to_attachments=list(chain.from_iterable(attachments)),
        disable_cert_validation=disable_cert_validation,
    )
    service = ServiceFactory().get(config)

    service.finished_test_run()


@testrun.command("upload_attachments")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', required=True, help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", callback=validate_uuid)
@click.option("-a", "--attachments", multiple=True, type=list, required=True, help="Path to attachments for test run (multiple)", default=[], cls=ExtraArgsForOption)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def upload_attachments_for_test_run(url, token, testrun_id, debug, attachments, disable_cert_validation):
    """Uploading attachments for the test run"""
    config = Config(
        url=url,
        token=token,
        testrun_id=testrun_id,
        is_debug=debug,
        paths_to_attachments=list(chain.from_iterable(attachments)),
        disable_cert_validation=disable_cert_validation,
    )
    service = ServiceFactory().get(config)

    service.upload_attachments_for_test_run()


@testrun.command("rerun")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', required=True, help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", callback=validate_uuid)
@click.option("-ci", "--configuration-id", type=str, envvar='TMS_CONFIGURATION_ID', multiple=True, help="Set configuration id (15dbb164-c1aa-4cbf-830c-8c01ae14f4fb)", callback=validate_uuid)
@click.option("-sc", "--status-code", type=str, multiple=True, help="Set status code for filtering test results")
@click.option("-fc", "--failure-category", type=str, multiple=True, help="Set failure category for filtering test results")
@click.option("-ns", "--namespace", type=str, help="Set namespace for filtering test results")
@click.option("-cn", "--classname", type=str, help="Set class name for filtering test results")
@click.option("-atgi", "--autotest-global-id", type=int, multiple=True, help="Set autotest global ID for filtering test results")
@click.option("-att", "--autotest-tag", type=str, multiple=True, help="Set autotest tag for filtering test results")
@click.option("-eatt", "--exclude-autotest-tag", type=str, multiple=True, help="Set autotest tag to exclude from filtering test results")
@click.option("-atn", "--autotest-name", type=str, help="Set autotest name for filtering test results")
@click.option("-tri", "--test-result-id", type=str, multiple=True, help="Set test result ID for extraction (UUID)", callback=validate_uuid)
@click.option("-wi", "--webhook-id", type=str, multiple=True, help="Set webhook ID for rerunning (UUID)", callback=validate_uuid)
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def rerun_test_run(url, token, testrun_id, configuration_id, status_code, failure_category,
                   namespace, classname, autotest_global_id, autotest_tag, exclude_autotest_tag,
                   autotest_name, test_result_id, webhook_id, debug, disable_cert_validation):
    """Rerunning the test run"""
    config = Config(
        url=url,
        token=token,
        testrun_id=testrun_id,
        is_debug=debug,
        disable_cert_validation=disable_cert_validation,
        configuration_ids=list(configuration_id) if configuration_id else None,
        status_codes=list(status_code) if status_code else None,
        failure_categories=list(failure_category) if failure_category else None,
        namespace=namespace,
        classname=classname,
        auto_test_global_ids=list(autotest_global_id) if autotest_global_id else None,
        auto_test_tags=list(autotest_tag) if autotest_tag else None,
        exclude_auto_test_tags=list(exclude_autotest_tag) if exclude_autotest_tag else None,
        auto_test_name=autotest_name,
        test_result_ids=list(test_result_id) if test_result_id else None,
        webhook_ids=list(webhook_id) if webhook_id else None,
    )
    service = ServiceFactory().get(config)

    service.rerun_test_run()


PYTHON_FRAMEWORKS = ['pytest', 'robotframework', 'behave', 'nose']
JAVA_FRAMEWORKS = ['gradle-testng', 'gradle-junit6', 'gradle-junit5', 'gradle-junit4', 'gradle-cucumber', 'maven-testng', 'maven-junit6', 'maven-junit5', 'maven-junit4', 'maven-cucumber']
KOTLIN_FRAMEWORKS = ['kotest']
JAVASCRIPT_FRAMEWORKS = ['cucumberjs', 'codeceptjs', 'jest', 'mocha', 'playwright', 'testcafe', 'cypress']
DOTNET_FRAMEWORKS = ['mstest', 'nunit', 'xunit', 'specflow']
GOLANG_FRAMEWORKS = ['golang']
SWIFT_FRAMEWORKS = ['xctest']
DART_FRAMEWORKS = ['flutter']
ALL_FRAMEWORKS = (
    PYTHON_FRAMEWORKS
    + JAVA_FRAMEWORKS
    + KOTLIN_FRAMEWORKS
    + JAVASCRIPT_FRAMEWORKS
    + DOTNET_FRAMEWORKS
    + GOLANG_FRAMEWORKS
    + SWIFT_FRAMEWORKS
    + DART_FRAMEWORKS
)


@execute.command("autotests_filter")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-ci", "--configuration-id", type=str, envvar='TMS_CONFIGURATION_ID', required=True, help="Set configuration id (15dbb164-c1aa-4cbf-830c-8c01ae14f4fb)", callback=validate_uuid)
@click.option("-ti", "--testrun-id", type=str, envvar='TMS_TEST_RUN_ID', required=True, help="Set test run id (3802f329-190c-4617-8bb0-2c3696abeb8f)", callback=validate_uuid)
@click.option("-f", "--framework", type=click.Choice(ALL_FRAMEWORKS), required=True, help="Set test framework")
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-o", "--output", type=str, required=True, help="Set file path for output (FILE)")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def create_filter_for_framework(url, token, configuration_id, testrun_id, framework, debug, output, disable_cert_validation):
    """Creating filter by autotests for test frameworks"""
    config = Config(
        url=url,
        token=token,
        configuration_id=configuration_id,
        testrun_id=testrun_id,
        is_debug=debug,
        output=output,
        disable_cert_validation=disable_cert_validation,
        framework=framework,
    )
    service = ServiceFactory().get(config)

    service.create_filter_for_test_framework()


@execute.group()
def project():
    """Working with projects"""
    pass


@project.command("create")
@click.option("-u", "--url", type=str, envvar='TMS_URL', required=True, help="Set url address of the Test IT instance (https://demo.testit.software)", callback=validate_url)
@click.option("-t", "--token", type=str, envvar='TMS_TOKEN', required=True, help="Set API token (T2lKd2pLZGI4WHRhaVZUejNl)")
@click.option("-n", "--name", type=str, envvar='TMS_PROJECT_NAME', required=True, help="Set project name (Project01)")
@click.option("-d", "--description", type=str, help="Set project description (Description of the project)", default=None)
@click.option("-f", "--favorite", is_flag=True, help="Mark project as favorite")
@click.option("-wf", "--workflow-id", type=str, help="Set workflow id for the project", default=None)
@click.option("-o", "--output", type=str, required=True, help="Set file path for output (FILE)")
@click.option("-d", "--debug", is_flag=True, help="Set debug logs")
@click.option("-dcv", "--disable-cert-validation", is_flag=True, help="Disables certificate validation")
def create_project(url, token, name, description, favorite, workflow_id, output, debug, disable_cert_validation):
    """Creating a new project"""
    config = Config(
        url=url,
        token=token,
        project_name=name,
        project_description=description,
        project_is_favorite=favorite,
        project_workflow_id=workflow_id,
        is_debug=debug,
        output=output,
        disable_cert_validation=disable_cert_validation,
    )
    service = ServiceFactory().get(config)

    service.create_project()
