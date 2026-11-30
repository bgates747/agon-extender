"""Run the frozen BENCH-025-016 offline cases with the runner test doubles."""

import argparse
from pathlib import Path
import unittest


CASES = {
    "O01": ("publish_and_idempotence_preserve_other_catalog_fields",
            "concurrent_publications_keep_both_entries"),
    "O02": ("concurrent_publications_keep_both_entries",
            "interrupted_commit_keeps_original_catalog_and_can_retry",
            "refuse_conflicting_name_pin_and_older_receipt",
            "refuse_unverified_path_and_missing_completion"),
    "O03": ("refuse_wrong_pin_unjoined_worker_and_bad_handback",
            "refuse_unverified_path_and_missing_completion",
            "historical_receipt_requires_completed_exact_get"),
    "O04": ("offboard_excludes_published_install_and_restore",
            "published_firmware_needs_no_sd_probe_or_upload",
            "emos_stage_uploads_only_the_custom_rom",
            "only_initial_deployment_reads_the_full_file"),
    "O05": ("regular_preflight_refuses_published_firmware_as_fixture_input",
            "offboard_excludes_published_install_and_restore"),
    "O06": ("offboard_proof_requires_pinned_files_and_fresh_reports",
            "production_job_can_admit_offboard_pins",
            "offboard_flash_uses_recognized_card_path",
            "named_run_proves_mos_and_leaves_report_on_card"),
    "O07": ("plain_production_plan_and_staging",
            "standard_mainboard_reuses_prior_handback_for_install_and_restore",
            "production_p4_and_emos_reuse_prior_handback",
            "cross_grant_inventory_from_another_board_is_refused",
            "entry_proof_refuses_wrong_slot_or_image"),
    "O08": ("same_candidate_after_guest_failure_and_revised_packet",
            "rally_pending_without_successful_stage_return_from_card"),
    "O09": ("candidate_and_restore_require_the_card_crc_before_confirming",
            "confirmation_and_reboot_are_required", "sync_retry_budget_and_reset_order",
            "compact_verification_never_reads_application_bytes",
            "failed_new_digest_blocks_handback"),
    "O10": ("verification_only_preserves_write_and_requires_bound_sync_failure",
            "verification_only_restore_rejects_wrong_pin_then_joins_without_flash",
            "rally_pending_without_successful_stage_return_from_card",
            "replace_pending_flash_without_reading_old_image",
            "legacy_offboard_replacement_option_selects_automatic_slots",
            "wrong_owner", "live_worker", "changed_config_binding", "refuses_ambiguous_write"),
    "O11": ("overwrite_set_failure_restart_and_idempotence", "numbered_concurrent_reservations",
            "report_save_and_close_have_independent_status",
            "missing_first_report_does_not_hide_other_report",
            "archive_publication_interruption_leaves_sd_file"),
    "O12": ("only_copy_and_unknown_paths", "collection_only_publishes_once_without_running_guest",
            "stage_reuse_skips_upload_with_matching_destination_metadata",
            "resume_worker_never_invokes_fixture", "resume_after_lost_collection_continues_multi_file",
            "resume_after_delete_ack_loss_never_downloads_or_deletes_again",
            "resume_before_delete_compares_exact_bytes",
            "resume_leaves_changed_same_size_path_after_interrupted_cleanup",
            "reset_after_joined_run_allows_archive_only", "changed_lease_refuses_before_listener",
            "stale_same_size_case_alias_blocks_before_attempt", "wrong_token_with_correct_filename_size_and_serial_is_retained"),
    "O13": ("deferred_invocation_dispatches_once_and_records_pending_reports",
            "import_after_reboot_archives_and_validates_without_bench_or_original_writes",
            "wrong_attempt_and_missing_output_can_be_corrected_without_losing_evidence",
            "changed_witness_and_unjoined_run_are_refused", "failed_workload_stays_failed_even_if_reports_are_accepted",
            "correct_token_still_requires_saved_length_and_fixture_verdict"),
    "O14": ("legacy_mode_uses_fresh_path_and_witness_or_retains", "manual_orders_and_incompatible_automation",
            "enter_cwd_leaves_the_exact_prompt_without_loading_or_running",
            "preload_dispatches_one_load_then_leaves_the_prompt", "report_verdict_without_console_pass_line",
            "single_fixture_uses_staged_uart_by_default_and_checks_report",
            "mirror_off_run_accepts_exit_marker_without_run_echo", "mirror_off_run_rejects_failure_and_prompt_without_marker"),
}


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", metavar="O01…O14", help="Default is all 14 cases")
    args = parser.parse_args()
    if set(args.cases) - CASES.keys():
        parser.error("Specify one or more case IDs from O01 through O14")
    discovered = unittest.defaultTestLoader.discover(str(Path(__file__).parent), "*olimex*.py")
    by_method = {}
    for test in flatten(discovered):
        method = test.id().split(".")[-1].removeprefix("test_")
        if method in by_method:
            raise RuntimeError(f"Ambiguous test method: {method}")
        by_method[method] = test
    failed = []
    for case in args.cases or CASES:
        print(f"BENCH-025-016-{case}", flush=True)
        selected = unittest.TestSuite(type(by_method[name])(f"test_{name}") for name in CASES[case])
        result = unittest.TextTestRunner(verbosity=2).run(selected)
        print(f"{case} {'PASS' if result.wasSuccessful() else 'FAIL'} ({result.testsRun} checks)", flush=True)
        if not result.wasSuccessful():
            failed.append(case)
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
