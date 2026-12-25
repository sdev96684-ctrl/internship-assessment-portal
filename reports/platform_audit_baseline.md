# Platform Audit Baseline

Total findings: **574**

| Check | Findings |
| --- | ---: |
| `track_literals` | 444 |
| `section_literals` | 115 |
| `seed_loaders` | 1 |
| `settings_drift` | 1 |
| `capabilities` | 1 |
| `data_hygiene` | 9 |
| `insecure_defaults` | 3 |

## Detailed Findings

| Check | Location | Detail |
| --- | --- | --- |
| `track_literals` | `app/constants.py:20` | Hard-coded track literal 'python' |
| `track_literals` | `app/constants.py:20` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/constants.py:20` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/models/coding.py:23` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:116` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:192` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:212` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:429` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:174` | Hard-coded track literal 'python' |
| `track_literals` | `app/routers/exam.py:1133` | Hard-coded track literal 'python' |
| `track_literals` | `app/schemas/candidate.py:13` | Hard-coded track literal 'python' |
| `track_literals` | `app/schemas/candidate.py:21` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/schemas/candidate.py:29` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/schemas/candidate.py:183` | Literal[...] with track keys ['ai_data_science', 'data_analyst', 'python'] |
| `track_literals` | `app/schemas/candidate.py:183` | Hard-coded track literal 'python' |
| `track_literals` | `app/schemas/candidate.py:183` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/schemas/candidate.py:183` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/schemas/coding.py:19` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/adaptive_engine.py:286` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/adaptive_engine.py:544` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/adaptive_engine.py:378` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/adaptive_engine.py:535` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/adaptive_engine.py:178` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/aptitude_service.py:22` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/aptitude_service.py:22` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/aptitude_service.py:22` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/aptitude_service.py:263` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/aptitude_service.py:227` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/aptitude_service.py:229` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/aptitude_service.py:243` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/code_history.py:56` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/coding_service.py:184` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/coding_service.py:161` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/coding_service.py:204` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/coding_service.py:136` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/coding_service.py:41` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/coding_service.py:55` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:36` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:37` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/mcq_generator.py:38` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/mcq_generator.py:42` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:58` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/mcq_generator.py:77` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/mcq_generator.py:302` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:307` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/mcq_generator.py:312` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/mcq_generator.py:36` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:43` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:78` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:111` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:112` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/mcq_generator.py:113` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/mcq_generator.py:344` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/mcq_generator.py:386` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/question_quality.py:191` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/question_quality.py:191` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/question_quality.py:191` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:459` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:495` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:538` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:482` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:586` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:505` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:528` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/question_selector.py:568` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/resume_parser.py:131` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/section_service.py:261` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/section_service.py:261` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/section_service.py:261` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/section_service.py:121` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_gap.py:331` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_gap.py:321` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_gap.py:341` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_gap.py:55` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_service.py:15` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/skill_service.py:22` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/skill_service.py:29` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:64` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:64` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:72` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:72` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:79` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:79` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:86` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:86` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:93` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:93` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:100` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:100` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:107` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:107` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:114` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:114` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:121` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:121` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:128` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:128` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:135` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:135` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:142` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:142` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:149` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:149` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:156` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:156` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:163` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:163` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:170` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:170` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:177` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:177` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:184` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:184` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:191` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:191` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:198` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:198` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:205` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:205` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:212` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:212` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:219` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:219` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:226` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:226` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:233` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:233` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:240` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:240` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:247` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:247` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:254` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:254` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:261` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:261` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:268` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:268` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:276` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:283` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:290` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:297` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:304` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:311` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:318` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:325` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:332` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:339` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:346` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:353` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:360` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:367` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:374` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:381` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:388` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:395` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:402` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:409` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:416` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:423` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:430` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:437` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:444` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:451` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:458` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:465` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:472` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:479` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/theory_service.py:487` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:494` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:501` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:508` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:515` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:522` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:530` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:537` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:544` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:551` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:558` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:558` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:565` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:572` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:579` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:586` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:593` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:600` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:607` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:614` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:621` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:628` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:635` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:642` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:649` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:656` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:663` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:670` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:677` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:684` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:691` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/theory_service.py:836` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:828` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/theory_service.py:830` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:21` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:21` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/track_guard.py:21` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:32` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:62` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/track_guard.py:81` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:127` | Literal[...] with track keys ['ai_data_science', 'data_analyst', 'other', 'python'] |
| `track_literals` | `app/services/track_guard.py:127` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:127` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/track_guard.py:127` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:304` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:497` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:548` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_guard.py:596` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:491` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:594` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/track_guard.py:306` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_guard.py:520` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_scope_service.py:18` | Hard-coded track literal 'python' |
| `track_literals` | `app/services/track_scope_service.py:79` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `app/services/track_scope_service.py:134` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `app/services/track_scope_service.py:214` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/add_genai_seed_data.py:30` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/add_genai_seed_data.py:132` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/add_genai_seed_data.py:134` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/audit_track_scope.py:23` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/audit_track_scope.py:23` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/audit_track_scope.py:23` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/audit_track_scope.py:27` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/audit_track_scope.py:36` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/audit_track_scope.py:43` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/audit_track_scope.py:51` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/audit_track_scope.py:56` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/audit_track_scope.py:60` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/audit_track_scope.py:114` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/audit_track_scope.py:157` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/audit_track_scope.py:208` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/benchmark_models.py:111` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/benchmark_models.py:112` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/benchmark_models.py:113` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:20` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:21` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:22` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:23` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:24` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:25` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:26` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:27` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:28` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:29` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:30` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:31` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:32` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:33` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:34` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/calibrate_theory_grading.py:37` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:38` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:39` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:40` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:41` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:42` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:43` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:44` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:45` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:46` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:47` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:48` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:49` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:50` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:51` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/calibrate_theory_grading.py:54` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:55` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:56` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:57` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:58` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:59` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:60` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:61` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:62` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:63` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:64` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:65` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:66` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:67` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/calibrate_theory_grading.py:68` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/check_resume_llm.py:104` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/check_resume_llm.py:104` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/check_resume_llm.py:104` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:148` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:149` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:150` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:151` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:152` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:153` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:154` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:155` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:156` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:157` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:158` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:159` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:160` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:161` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:162` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:163` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:164` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:165` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:166` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:167` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:170` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:171` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:172` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:173` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:174` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:175` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:176` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:177` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:178` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:179` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:180` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:181` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:182` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:183` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:184` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:185` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:186` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:187` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:188` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:189` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:192` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:193` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:194` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:195` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:196` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:197` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:198` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:199` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:200` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:201` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:202` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:203` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:204` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:205` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:206` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:207` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:208` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:209` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:210` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:211` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:259` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:259` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:271` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:271` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:283` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:283` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:295` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:295` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:307` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:307` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:319` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:319` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:331` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:331` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:345` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:366` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:387` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:387` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:405` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:405` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:423` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:423` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:443` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:443` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:455` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:455` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:467` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:467` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:479` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:479` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:491` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:491` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:503` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:503` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:515` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:515` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:527` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:527` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:539` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:539` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:551` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:551` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:564` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:564` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:576` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:576` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:588` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:588` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:600` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:600` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:612` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:612` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:625` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:646` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:646` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:664` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:664` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:682` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:682` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:701` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:701` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:719` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:719` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:756` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:770` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/complete_phase4_seed_banks.py:775` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:136` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:145` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:154` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:199` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:208` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:217` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:329` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:442` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:442` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:442` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:474` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:474` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:474` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:171` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:185` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:330` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:332` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:184` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:191` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/populate_phase4_banks.py:190` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/populate_phase4_banks.py:337` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:341` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/populate_phase4_banks.py:344` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/proxy_smoke_test.py:69` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/smoke_test.py:258` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/smoke_test.py:259` | Hard-coded track literal 'data_analyst' |
| `track_literals` | `scripts/smoke_test.py:260` | Hard-coded track literal 'ai_data_science' |
| `track_literals` | `scripts/smoke_test.py:261` | Hard-coded track literal 'python' |
| `track_literals` | `scripts/smoke_test.py:262` | Hard-coded track literal 'python' |
| `section_literals` | `app/models/coding.py:22` | Hard-coded section literal 'coding' |
| `section_literals` | `app/models/mcq.py:28` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/models/mcq.py:70` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/routers/admin.py:783` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/routers/admin.py:783` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/admin.py:794` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/admin.py:810` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/admin.py:480` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/routers/admin.py:598` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:410` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:620` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:725` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/routers/exam.py:245` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:1030` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:1031` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:1033` | Hard-coded section literal 'coding' |
| `section_literals` | `app/routers/exam.py:213` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:215` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:218` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:232` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:325` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:357` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:386` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/routers/exam.py:430` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:432` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:435` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:450` | Hard-coded section literal 'theory' |
| `section_literals` | `app/routers/exam.py:790` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/routers/exam.py:273` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/schemas/exam.py:69` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/aptitude_service.py:166` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:169` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:173` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:209` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:219` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:231` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:256` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/aptitude_service.py:340` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/coding_service.py:42` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/coding_service.py:54` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/grader.py:48` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/grader.py:118` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/question_selector.py:615` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/question_selector.py:423` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/runtime_settings.py:1059` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:489` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:499` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:509` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:519` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:529` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:539` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:549` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:559` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:569` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:577` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/runtime_settings.py:711` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:721` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:731` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:739` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:749` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:759` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:769` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:779` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/runtime_settings.py:789` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:16` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:17` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:18` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:19` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:134` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:135` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:136` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:137` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:150` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:151` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:152` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:153` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:169` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:169` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:169` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:169` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:60` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:96` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:56` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:56` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:56` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:56` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:62` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:99` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:217` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:217` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:218` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:218` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:64` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:102` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:214` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:246` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:293` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:67` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:105` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/section_service.py:213` | Hard-coded section literal 'technical_mcq' |
| `section_literals` | `app/services/section_service.py:277` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:211` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:212` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/section_service.py:263` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/section_service.py:264` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/skill_gap.py:81` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/skill_gap.py:87` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/skill_service.py:112` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/theory_service.py:765` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/theory_service.py:780` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/theory_service.py:832` | Hard-coded section literal 'theory' |
| `section_literals` | `app/services/theory_service.py:769` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/theory_service.py:740` | Hard-coded section literal 'aptitude' |
| `section_literals` | `app/services/track_guard.py:549` | Hard-coded section literal 'coding' |
| `section_literals` | `app/services/track_scope_service.py:74` | Hard-coded section literal 'coding' |
| `seed_loaders` | `app/services/coding_service.py:24` | seed_coding_bank() returns early when table is non-empty |
| `settings_drift` | `app_settings:resume_confidence_threshold:diff` | Stored value differs from code default (source=database) |
| `capabilities` | `app/execution.py` | No central app/execution.py capability registry declaring supported problem_types |
| `data_hygiene` | `portal.db:candidates` | 3000 synthetic candidate rows present in portal.db |
| `data_hygiene` | `scripts/add_genai_seed_data.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/audit_banks.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/audit_track_scope.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/benchmark_models.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/calibrate_theory_grading.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/check_resume_llm.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/proxy_smoke_test.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `data_hygiene` | `scripts/warm_up_models.py` | Script uses SessionLocal without isolated --db / DATABASE_URL guard |
| `insecure_defaults` | `app/config.py:secret_key` | Insecure default secret_key without non-dev startup guard |
| `insecure_defaults` | `app/config.py:admin_password` | Insecure default admin_password without non-dev startup guard |
| `insecure_defaults` | `.gitignore:.env` | .gitignore does not ignore '.env' |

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
