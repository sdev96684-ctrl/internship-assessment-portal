# Platform Audit Baseline

Total findings: **22**

| Check | Findings |
| --- | ---: |
| `track_literals` | 0 |
| `section_literals` | 0 |
| `seed_loaders` | 0 |
| `settings_drift` | 0 |
| `capabilities` | 22 |
| `data_hygiene` | 0 |
| `insecure_defaults` | 0 |
| `skill_tags` | 0 |
| `admin_ui` | 0 |
| `topic_quotas` | 0 |
| `salesforce_content` | 0 |

## Detailed Findings

| Check | Location | Detail |
| --- | --- | --- |
| `capabilities` | `coding_problems:76` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:77` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:78` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:79` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:80` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:81` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:82` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:83` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:84` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:85` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:86` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:87` | Unsupported problem_type='csharp' for track=dotnet_developer |
| `capabilities` | `coding_problems:137` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:138` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:139` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:140` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:141` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:142` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:143` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:144` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:145` | Unsupported problem_type='apex' for track=salesforce_developer |
| `capabilities` | `coding_problems:146` | Unsupported problem_type='apex' for track=salesforce_developer |

## Settings Precedence Snapshot

| Key | Source | In DB | Differs From Code Default |
| --- | --- | --- | --- |
| `mcq_count_mode` | `database` | True | False |
| `mcq_allowed_counts` | `database` | True | False |
| `mcq_random_min` | `database` | True | False |
| `mcq_random_max` | `database` | True | False |
| `mcq_resume_ratio` | `database` | True | False |
| `mcq_min_resume_questions` | `database` | True | False |
| `mcq_minutes_per_question` | `database` | True | False |
| `mcq_max_per_topic` | `database` | True | False |
| `mcq_topic_share_tolerance` | `database` | True | False |
| `ai_ds_max_sql_mcqs` | `database` | True | False |
| `ai_ds_allow_sql_coding` | `database` | True | False |
| `coding_count_min` | `database` | True | False |
| `coding_count_max` | `database` | True | False |
| `coding_minutes_per_problem` | `database` | True | False |
| `max_extra_time_minutes` | `database` | True | False |
| `display_timezone` | `database` | True | False |
| `dashboard_default_period_days` | `database` | True | False |
| `dashboard_cache_ttl_seconds` | `database` | True | False |
| `dashboard_low_sample_threshold` | `database` | True | False |
| `admin_page_size` | `database` | True | False |
| `resume_mcq_background_budget_seconds` | `database` | True | False |
| `lazy_mcq_wait_seconds` | `database` | True | False |
| `exam_mode` | `database` | True | False |
| `mcq_stage_count` | `database` | True | False |
| `adaptive_start_level` | `database` | True | False |
| `adaptive_weak_mistakes` | `database` | True | False |
| `skill_mcq_weight` | `database` | True | False |
| `skill_coding_weight` | `database` | True | False |
| `skill_min_evidence` | `database` | True | False |
| `skill_strong_threshold` | `database` | True | False |
| `skill_developing_threshold` | `database` | True | False |
| `rapid_answer_seconds` | `database` | True | False |
| `rapid_answer_min_chars` | `database` | True | False |
| `fast_hard_answer_seconds` | `database` | True | False |
| `reading_chars_per_second` | `database` | True | False |
| `fast_hard_base_seconds` | `database` | True | False |
| `fast_hard_single_weight` | `database` | True | False |
| `fast_hard_repeat_weight` | `database` | True | False |
| `fast_hard_repeat_min_count` | `database` | True | False |
| `screenshot_focus_grace_ms` | `database` | True | False |
| `focus_short_loss_ms` | `database` | True | False |
| `focus_long_loss_ms` | `database` | True | False |
| `focus_grace_ms` | `database` | True | False |
| `focus_blur_verify_ms` | `database` | True | False |
| `hide_content_on_blur` | `database` | True | False |
| `copy_warning_cooldown_ms` | `database` | True | False |
| `copy_warning_repeat_threshold` | `database` | True | False |
| `integrity_short_loss_weight` | `database` | True | False |
| `integrity_long_loss_weight` | `database` | True | False |
| `integrity_low_max` | `database` | True | False |
| `integrity_moderate_max` | `database` | True | False |
| `proctoring_warning_text` | `database` | True | False |
| `proctoring_repeat_warning_text` | `database` | True | False |
| `code_snapshot_idle_seconds` | `database` | True | False |
| `code_snapshot_large_insert_chars` | `database` | True | False |
| `code_snapshot_min_change_ratio` | `database` | True | False |
| `code_snapshot_max_per_problem` | `database` | True | False |
| `code_snapshot_max_code_bytes` | `database` | True | False |
| `code_history_min_tokens_single_step` | `database` | True | False |
| `coding_min_seconds_between_runs` | `database` | True | False |
| `coding_max_runs_per_problem` | `database` | True | False |
| `coding_allow_resubmit` | `database` | True | False |
| `coding_submission_policy` | `database` | True | False |
| `similarity_threshold` | `database` | True | False |
| `generated_similarity_threshold` | `database` | True | False |
| `resume_confidence_threshold` | `database` | True | True |
| `resume_parse_model` | `database` | True | False |
| `question_generation_model` | `database` | True | False |
| `verification_model` | `database` | True | False |
| `track_classification_model` | `database` | True | False |
| `embedding_model` | `database` | True | False |
| `ollama_concurrency_limit` | `database` | True | False |
| `resume_mcq_overgen_count` | `database` | True | False |
| `resume_mcq_temperature` | `database` | True | False |
| `resume_mcq_angles` | `database` | True | False |
| `exam_sections_config` | `database` | True | False |
| `aptitude_track_mix` | `database` | True | False |
| `theory_min_chars` | `database` | True | False |
| `theory_max_chars` | `database` | True | False |
| `theory_code_max_chars` | `database` | True | False |
| `salesforce_allow_unreviewed` | `database` | True | False |
| `dotnet_allow_unreviewed` | `database` | True | False |
| `coding_shared_timer_minutes` | `database` | True | False |
| `coding_slot_sql_weight` | `database` | True | False |
| `coding_slot_track_code_weight` | `database` | True | False |
| `coding_sql_pool_min` | `database` | True | False |
| `coding_track_code_pool_min` | `database` | True | False |
| `resume_mcq_chunk_size` | `database` | True | False |
| `practical_mode` | `database` | True | False |
| `practical_unlock_threshold` | `database` | True | False |
| `practical_days` | `database` | True | False |
| `practical_max_zip_mb` | `database` | True | False |
| `practical_max_doc_mb` | `database` | True | False |
| `practical_max_video_mb` | `database` | True | False |
| `practical_zip_max_entries` | `database` | True | False |
| `practical_zip_max_uncompressed_mb` | `database` | True | False |
| `practical_rubric_weights` | `database` | True | False |
| `section_grace_seconds` | `database` | True | False |
| `section_sweeper_interval_seconds` | `database` | True | False |
| `theory_grading_model` | `database` | True | False |
| `theory_partial_credit` | `database` | True | False |
| `theory_incorrect_penalty` | `database` | True | False |
| `theory_incorrect_max_penalty` | `database` | True | False |
| `theory_disagreement_threshold` | `database` | True | False |
| `theory_grading_concurrency` | `database` | True | False |
| `theory_grading_timeout_seconds` | `database` | True | False |
| `section_weights` | `database` | True | False |
| `cgpa_max` | `database` | True | False |
| `percentage_max` | `database` | True | False |
| `phone_country_prefix` | `database` | True | False |
| `phone_digits_length` | `database` | True | False |
| `phone_start_digits` | `database` | True | False |
| `grad_year_min_offset` | `database` | True | False |
| `grad_year_max_offset` | `database` | True | False |
