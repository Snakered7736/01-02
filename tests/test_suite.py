"""Итоговый набор из 23 сгруппированных автоматизированных проверок.

Вспомогательные проверки сохранены в support_*.py и вызываются группами.
Так сохраняются все исходные проверки и их изоляция, но отчётный набор
содержит ровно 23 самостоятельных тестовых сценария unittest.
"""
import unittest
import tests.support_service as svc
import tests.support_api as api
import tests.support_assignee as assignee


def run_checks(*checks):
    """Выполнить один или несколько исходных проверочных методов с lifecycle unittest."""
    for case_class, method_name in checks:
        case = case_class(method_name)
        case.setUp()
        try:
            getattr(case, method_name)()
        finally:
            case.tearDown()


class TestTicketDeskFinal(unittest.TestCase):
    # 17 сгруппированных модульных проверок
    def test_01_creation_defaults_and_normalization(self):
        run_checks((svc.TestCreate, 'test_create_defaults'), (svc.TestCreate, 'test_title_trimmed'),
                   (svc.TestCreate, 'test_title_only_spaces_rejected'))

    def test_02_title_boundaries_and_types(self):
        run_checks((svc.TestCreate, 'test_title_short_after_trim_rejected'),
                   (svc.TestCreate, 'test_title_boundaries'), (svc.TestCreate, 'test_title_100_with_padding_accepted'),
                   (svc.TestCreate, 'test_title_not_string'))

    def test_03_description_validation(self):
        run_checks((svc.TestCreate, 'test_description_rules'))

    def test_04_priority_and_unknown_fields(self):
        run_checks((svc.TestCreate, 'test_priority_validation'), (svc.TestCreate, 'test_unknown_fields_rejected'))

    def test_05_update_persists_priority_and_partial_changes(self):
        run_checks((svc.TestUpdate, 'test_priority_is_saved'), (svc.TestUpdate, 'test_partial_update_keeps_other_fields'))

    def test_06_update_rejects_invalid_payloads(self):
        run_checks((svc.TestUpdate, 'test_update_rejects_empty_unknown_status'),
                   (svc.TestUpdate, 'test_update_invalid_priority'), (svc.TestUpdate, 'test_update_missing_ticket'))

    def test_07_status_transition_matrix(self):
        run_checks((svc.TestStatus, 'test_valid_chain'), (svc.TestStatus, 'test_full_transition_matrix'),
                   (svc.TestStatus, 'test_done_to_in_progress_forbidden'), (svc.TestStatus, 'test_unknown_status'))

    def test_08_status_history_and_timestamps(self):
        run_checks((svc.TestStatus, 'test_history_previous_status'),
                   (svc.TestStatus, 'test_failed_transition_adds_no_history'),
                   (svc.TestStatus, 'test_status_updates_updated_at'))

    def test_09_filtering_by_priority_and_status(self):
        run_checks((svc.TestSearchFilterReport, 'test_priority_filter'),
                   (svc.TestSearchFilterReport, 'test_status_filter'))

    def test_10_search_by_title_and_description(self):
        run_checks((svc.TestSearchFilterReport, 'test_search_substring_title_case_insensitive'),
                   (svc.TestSearchFilterReport, 'test_search_in_description'))

    def test_11_combined_and_invalid_filters(self):
        run_checks((svc.TestSearchFilterReport, 'test_combined_filters'),
                   (svc.TestSearchFilterReport, 'test_invalid_filters'))

    def test_12_order_and_reporting(self):
        run_checks((svc.TestSearchFilterReport, 'test_order_newest_first'),
                   (svc.TestSearchFilterReport, 'test_report_counts'),
                   (svc.TestSearchFilterReport, 'test_report_empty_has_zeros'))

    def test_13_delete_and_database_persistence(self):
        run_checks((svc.TestDeleteAndPersistence, 'test_delete_removes_ticket_and_history'),
                   (svc.TestDeleteAndPersistence, 'test_persistence_between_restarts'))

    def test_14_assignee_defaults_and_input_validation(self):
        run_checks((assignee.TestAssigneeService, 'test_default_empty'),
                   (assignee.TestAssigneeService, 'test_create_with_assignee_trimmed'),
                   (assignee.TestAssigneeService, 'test_length_boundaries'),
                   (assignee.TestAssigneeService, 'test_type_validation'))

    def test_15_assignee_update_and_clear(self):
        run_checks((assignee.TestAssigneeService, 'test_update_and_clear'),
                   (assignee.TestAssigneeService, 'test_update_other_fields_keeps_assignee'))

    def test_16_assignee_filtering(self):
        run_checks((assignee.TestAssigneeService, 'test_filter_exact'),
                   (assignee.TestAssigneeService, 'test_filter_combined'))

    def test_17_sqlite_migration_and_compatibility(self):
        run_checks((assignee.TestMigration, 'test_old_db_is_migrated_and_data_kept'),
                   (assignee.TestMigration, 'test_migration_is_idempotent'))

    # 6 сгруппированных интеграционных проверок HTTP/API
    def test_18_health_meta_and_create_contract(self):
        run_checks((api.TestApi, 'test_health_and_meta'), (api.TestApi, 'test_create_returns_201'))

    def test_19_http_validation_and_malformed_requests(self):
        run_checks((api.TestApi, 'test_create_blank_title_400'),
                   (api.TestApi, 'test_invalid_json_and_empty_body_400'))

    def test_20_http_update_and_status_contract(self):
        run_checks((api.TestApi, 'test_patch_priority_persisted'),
                   (api.TestApi, 'test_patch_status_via_general_endpoint_400'),
                   (api.TestApi, 'test_status_flow_and_done_is_final'))

    def test_21_http_history_search_filters_and_reports(self):
        run_checks((api.TestApi, 'test_history_endpoint'),
                   (api.TestApi, 'test_filters_and_search_over_http'),
                   (api.TestApi, 'test_report_over_http'))

    def test_22_http_delete_not_found_and_restart(self):
        run_checks((api.TestApi, 'test_delete_and_404'), (api.TestApi, 'test_persistence_after_restart'))

    def test_23_http_seed_and_assignee_endpoints(self):
        run_checks((api.TestSeedDemo, 'test_seed_only_on_empty_db'),
                   (assignee.TestAssigneeApi, 'test_http_create_update_filter'),
                   (assignee.TestAssigneeApi, 'test_http_too_long_assignee_400'))


if __name__ == '__main__':
    unittest.main()
