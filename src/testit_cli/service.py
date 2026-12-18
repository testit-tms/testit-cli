import logging
import typing

import click
from testit_cli.adapters_api.model.assign_attachment_api_model import AssignAttachmentApiModel
from testit_cli.adapters_api.model.attachment_put_model import AttachmentPutModel
from .apiclient import ApiClient
from .autotests_filter import AutotestsFilter
from .converter import Converter
from .dir_worker import DirWorker
from .file_worker import FileWorker
from .importer import Importer
from .models.config import Config
from .models.testrun import TestRun
from .parser import Parser
from .testrun_metadata import merge_links, merge_tags, to_create_link_models, to_update_link_models
from .v2_client import V2Client


class Service:
    def __init__(
        self,
        config: Config,
        api_client: ApiClient,
        parser: Parser,
        importer: Importer,
        autotests_filter: AutotestsFilter,
        v2_client: typing.Optional[V2Client] = None,
    ):
        self.__config = config
        self.__api_client = api_client
        self.__parser = parser
        self.__importer = importer
        self.__autotests_filter = autotests_filter
        self.__v2_client = v2_client

    def import_results(self):
        self.__upload_results()
        self.__api_client.complete_test_run(self.__config.testrun_id)

    def upload_results(self):
        self.__upload_results()

    def create_test_run(self):
        test_run = self.__create_test_run()
        self.__update_test_run_with_attachments(test_run)

        self.__write_to_output(test_run.id)

    def launch_test_run(self) -> None:
        if self.__v2_client is None:
            raise RuntimeError("V2Client is required for testrun create launch")

        if self.__config.test_plan_id:
            work_item_ids = self.__v2_client.search_test_point_work_item_ids(
                self.__config.test_plan_id,
                self.__config.configuration_id,
            )
            if not work_item_ids:
                raise ValueError(
                    "No automated work items found for the given test plan and configuration"
                )
            test_run_id = self.__v2_client.create_run_by_work_items(
                self.__config.project_id,
                self.__config.test_plan_id,
                self.__config.configuration_id,
                work_item_ids,
                name=self.__config.testrun_name,
            )
        else:
            external_ids = self.__config.autotest_external_ids
            if external_ids is None and self.__config.launch_tags:
                external_ids = self.__v2_client.search_autotest_external_ids(
                    self.__config.project_id,
                    self.__config.launch_tags,
                )
            if not external_ids:
                raise ValueError(
                    "No autotest external IDs resolved for launch "
                    "(empty search result or empty ids file)"
                )
            test_run_id = self.__v2_client.create_run_by_auto_tests(
                self.__config.project_id,
                self.__config.configuration_id,
                external_ids,
                name=self.__config.testrun_name,
            )

        click.echo(test_run_id)
        if self.__config.output:
            self.__write_to_output(test_run_id)

    def rerun_test_run(self) -> None:
        self.__api_client.rerun_test_run(
            self.__config.testrun_id,
            configuration_ids=self.__config.configuration_ids,
            status_codes=self.__config.status_codes,
            failure_categories=self.__config.failure_categories,
            namespace=self.__config.namespace,
            class_name=self.__config.classname,
            auto_test_global_ids=self.__config.auto_test_global_ids,
            auto_test_tags=self.__config.auto_test_tags,
            exclude_auto_test_tags=self.__config.exclude_auto_test_tags,
            auto_test_name=self.__config.auto_test_name,
            test_result_ids=self.__config.test_result_ids,
            webhook_ids=self.__config.webhook_ids
        )

    def finished_test_run(self):
        test_run = self.__api_client.get_test_run(self.__config.testrun_id)
        self.__update_test_run_with_attachments(test_run)

        self.__api_client.complete_test_run(self.__config.testrun_id)

    def upload_attachments_for_test_run(self):
        test_run = self.__api_client.get_test_run(self.__config.testrun_id)
        self.__update_test_run_with_attachments(test_run)

    def __create_test_run(self) -> TestRun:
        return self.__api_client.create_test_run(
            self.__config.project_id,
            self.__config.testrun_name,
            tags=self.__config.testrun_tags,
            links=to_create_link_models(self.__config.testrun_links),
        )

    def __merge_configured_metadata(self, test_run: TestRun) -> None:
        test_run.tags = merge_tags(test_run.tags, self.__config.testrun_tags)
        test_run.links = merge_links(
            test_run.links,
            to_update_link_models(self.__config.testrun_links),
        )

    def __apply_testrun_tags_and_links(self, test_run: TestRun) -> TestRun:
        if not self.__config.testrun_tags and not self.__config.testrun_links:
            return test_run

        self.__merge_configured_metadata(test_run)
        self.__api_client.update_test_run(test_run)
        logging.info(
            "Merged tags/links into testrun (ID: %s): tags=%s links=%s",
            test_run.id,
            self.__config.testrun_tags,
            self.__config.testrun_links,
        )
        return test_run

    def __upload_attachments(self) -> list[AttachmentPutModel]:
        files = []

        for path_to_attachments in self.__config.paths_to_attachments:
            files.extend(FileWorker.get_files(path_to_attachments))

        return self.__api_client.upload_attachments(files)

    def __upload_results(self):
        logging.info("Collecting log files ...")

        results = self.__parser.read_file()

        if self.__config.testrun_id is None:
            test_run = self.__create_test_run()
            self.__config.testrun_id = test_run.id
        else:
            test_run = self.__api_client.get_test_run(self.__config.testrun_id)
            self.__config.project_id = test_run.project_id
            test_run = self.__apply_testrun_tags_and_links(test_run)

        logging.info("Sending test results to Test IT ...")

        self.__importer.send_results(results)

        self.__update_test_run_with_attachments(test_run)

        logging.info("Successfully sent test results")

    def __update_test_run_with_attachments(self, test_run: TestRun) -> None:
        self.__merge_configured_metadata(test_run)
        attachments: typing.List[AssignAttachmentApiModel] = Converter.attachment_put_models_to_assign_attachments(
            self.__upload_attachments())
        test_run.attachments.extend(attachments)
        self.__api_client.update_test_run(test_run)

    def __write_to_output(self, content: str) -> None:
        DirWorker.create_dir(self.__config.output)

        with open(self.__config.output, "w", encoding="utf-8") as text_file:
            text_file.write(content)

    def create_filter_for_test_framework(self):
        autotests_filter = self.__autotests_filter.create_filter()

        self.__write_to_output(autotests_filter)

    def create_project(self):
        project_id = self.__api_client.create_project(
            self.__config.project_name,
            self.__config.project_description,
            self.__config.project_is_favorite,
            self.__config.project_workflow_id
        )

        self.__write_to_output(project_id)
