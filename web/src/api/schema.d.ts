/**
 * 자동 생성 파일 — 직접 고치지 말 것.
 * 원본: packages/server/openapi.json (`npm run gen:api`).
 */

export interface paths {
    "/api/v1/admin/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin Audit */
        get: operations["admin_audit_api_v1_admin_audit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/invites": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin List Invites */
        get: operations["admin_list_invites_api_v1_admin_invites_get"];
        put?: never;
        /**
         * Admin Create Invite
         * @description T-54 (N8): 초대 링크 (링크는 이 응답에서만 보임).
         */
        post: operations["admin_create_invite_api_v1_admin_invites_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/invites/{invite_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Admin Revoke Invite */
        post: operations["admin_revoke_invite_api_v1_admin_invites__invite_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin Settings */
        get: operations["admin_settings_api_v1_admin_settings_get"];
        /** Admin Put Settings */
        put: operations["admin_put_settings_api_v1_admin_settings_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin Usage */
        get: operations["admin_usage_api_v1_admin_usage_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin Users */
        get: operations["admin_users_api_v1_admin_users_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/disable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Admin Disable */
        post: operations["admin_disable_api_v1_admin_users__user_id__disable_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/enable": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Admin Enable */
        post: operations["admin_enable_api_v1_admin_users__user_id__enable_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/quotas": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Admin Quotas */
        put: operations["admin_quotas_api_v1_admin_users__user_id__quotas_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/code/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Code Login */
        post: operations["code_login_api_v1_auth_code_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/code/request": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Code Request */
        post: operations["code_request_api_v1_auth_code_request_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/config": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Auth Config
         * @description 화면이 가입·로그인 양식을 그리는 데 쓰는 공개 설정 (비밀 없음).
         */
        get: operations["auth_config_api_v1_auth_config_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Login */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Logout */
        post: operations["logout_api_v1_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout-all": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Logout All */
        post: operations["logout_all_api_v1_auth_logout_all_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Me */
        get: operations["get_me_api_v1_auth_me_get"];
        put?: never;
        post?: never;
        /**
         * Delete Me
         * @description 계정 지우기: 모든 프로젝트를 지우고 키를 없앤 뒤 (crypto-shredding) 세션을 끊고 계정 행을 지운다.
         */
        delete: operations["delete_me_api_v1_auth_me_delete"];
        options?: never;
        head?: never;
        /** Patch Me */
        patch: operations["patch_me_api_v1_auth_me_patch"];
        trace?: never;
    };
    "/api/v1/auth/password/change": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Change Password */
        post: operations["change_password_api_v1_auth_password_change_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/password/reset": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reset */
        post: operations["reset_api_v1_auth_password_reset_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/password/reset-request": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reset Request */
        post: operations["reset_request_api_v1_auth_password_reset_request_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/password/reset/peek": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reset Peek
         * @description T-53: 재설정 링크의 주인 (가린 주소) 만 본다 — 토큰을 쓰지 않음.
         */
        post: operations["reset_peek_api_v1_auth_password_reset_peek_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/reauth": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reauth
         * @description 관리자 기능 전에 본인 확인 (비밀번호 또는 이메일 코드) — 세션을 새로 만들고(회전) 재인증 시각을 지금으로.
         */
        post: operations["reauth_api_v1_auth_reauth_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/resend-verification": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resend Verification */
        post: operations["resend_verification_api_v1_auth_resend_verification_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/signup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Signup */
        post: operations["signup_api_v1_auth_signup_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/verify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Verify */
        post: operations["verify_api_v1_auth_verify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/verify/peek": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Verify Peek
         * @description T-53: 확인 링크의 주인 (가린 주소) 만 본다 — 토큰을 쓰지 않음. 화면은 이것을 보여 주고 [확인] 을 눌러야 verify.
         */
        post: operations["verify_peek_api_v1_auth_verify_peek_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Health
         * @description F9: worker = "up" | "down" (이 프로세스가 감독하는 워커; --with-worker) | "external" (관리하지 않음).
         *     worker_seen_s = 어느 워커든 마지막으로 생존을 기록한 뒤 지난 초 (null = 기록 없음). 워커를 따로 띄우는 배치에서
         *     화면이 "워커가 꺼져 있음" 을 알리는 데 쓴다. 토큰 없이, 자료 없음.
         */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/legal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Legal
         * @description T-50: 이용 약관·개인정보 처리방침 (docs/legal/*.ko.md) 과 버전 id. 로그인 없이.
         */
        get: operations["legal_api_v1_legal_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Meta
         * @description 업로드·자료 한도, 받는 파일 종류, 버전, 저장 암호화 상태 (비밀 정보·경로 없음).
         */
        get: operations["meta_api_v1_meta_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Projects */
        get: operations["list_projects_api_v1_projects_get"];
        put?: never;
        /** Create Project */
        post: operations["create_project_api_v1_projects_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Project */
        get: operations["get_project_api_v1_projects__project_id__get"];
        put?: never;
        post?: never;
        /** Delete Project */
        delete: operations["delete_project_api_v1_projects__project_id__delete"];
        options?: never;
        head?: never;
        /** Rename Project */
        patch: operations["rename_project_api_v1_projects__project_id__patch"];
        trace?: never;
    };
    "/api/v1/projects/{project_id}/analyses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Submit Analysis */
        post: operations["submit_analysis_api_v1_projects__project_id__analyses_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/docs/{kind}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Doc */
        get: operations["get_doc_api_v1_projects__project_id__docs__kind__get"];
        /** Put Doc */
        put: operations["put_doc_api_v1_projects__project_id__docs__kind__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/docs/{kind}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Doc Versions */
        get: operations["doc_versions_api_v1_projects__project_id__docs__kind__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/docs/mapping/export.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Mapping
         * @description 매핑표 엑셀 (exporting.mapping_to_xlsx): 변수 종류, 변수, 하위요인, 문항, 레이블, 역문항, 측정 모형 제외.
         */
        get: operations["export_mapping_api_v1_projects__project_id__docs_mapping_export_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/efa/suggest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Efa Suggest
         * @description 끝난 요인분석 실행의 문항 제거 제안 (planner.efa_suggestion; 적용하지 않음). 설계 구조는 그 실행이
         *     기록한 mapping 버전의 문서.
         */
        post: operations["efa_suggest_api_v1_projects__project_id__efa_suggest_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/plan-repro.zip": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Export Plan Repro
         * @description 저장된 계획의 끝나고 낡지 않은 실행 전부의 재현 패키지. 빠진·낡은 분석은 README 에 적는다.
         */
        post: operations["export_plan_repro_api_v1_projects__project_id__exports_plan_repro_zip_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/report.docx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Export Report Docx
         * @description 논문형 전체 보고서 (표본 특성 → 측정도구 → 기술통계·상관 → 가설 검증 → 요약표). 끝나고 낡지 않은
         *     실행만 넣고, 빠진·낡은 실행은 첫 쪽 안내에 적는다. 머리글 X-Report-Missing 에 빠진 분석 수.
         */
        post: operations["export_report_docx_api_v1_projects__project_id__exports_report_docx_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/report.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export Report Xlsx */
        post: operations["export_report_xlsx_api_v1_projects__project_id__exports_report_xlsx_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/repro.zip": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export Repro */
        post: operations["export_repro_api_v1_projects__project_id__exports_repro_zip_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/tables.docx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export Tables Docx */
        post: operations["export_tables_docx_api_v1_projects__project_id__exports_tables_docx_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/exports/tables.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export Tables Xlsx */
        post: operations["export_tables_xlsx_api_v1_projects__project_id__exports_tables_xlsx_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/hypotheses/{hypothesis_id}/criterion": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Set Criterion
         * @description T-41: 가설 하나의 판정 기준 (verdicts 문서). 요청을 바꾸지 않는 기준(예: 모형 4 의 부트스트랩 ↔ Sobel)은
         *     실행을 낡게 하지 않고, 판정은 이미 있는 결과로 다시 한다. 요청을 바꾸는 기준(Baron & Kenny)은 계획 상태에
         *     request_changed 로 나타난다.
         */
        post: operations["set_criterion_api_v1_projects__project_id__hypotheses__hypothesis_id__criterion_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/hypotheses/{hypothesis_id}/override": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Override
         * @description 수동 판정. T-41: 문서 종류 verdicts 에 저장한다 (가설 문서 버전을 올리지 않음 → 실행이 낡지 않음).
         */
        post: operations["override_api_v1_projects__project_id__hypotheses__hypothesis_id__override_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/hypotheses/evaluate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Evaluate
         * @description 가설 판정. 계획은 지금 문서(와 저장된 계획의 설정)로 만들고, 실행은 run_ids 를 주면 그 실행,
         *     주지 않으면 계획으로 제출한 실행 기록에서 찾아 계획의 분석에 대응시킨다 (planner.match_runs).
         */
        post: operations["evaluate_api_v1_projects__project_id__hypotheses_evaluate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Job */
        get: operations["get_job_api_v1_projects__project_id__jobs__job_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/jobs/{job_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel Job */
        post: operations["cancel_job_api_v1_projects__project_id__jobs__job_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/mapping/suggest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Mapping Suggest
         * @description 문항 이름만으로 변수·하위요인 후보 (planner.suggest_mapping; 적용하지 않음).
         */
        post: operations["mapping_suggest_api_v1_projects__project_id__mapping_suggest_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/model/hypotheses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Model Hypotheses
         * @description 가설 목록 (저장된 가설 문서가 있으면 merge). T-41: X·Y 여럿 그래프는 나눈 그래프마다, 하위가설 문장은
         *     mapping 의 하위요인 레이블, ``order`` (사용자가 순서를 바꿨으면 이전 순서 + 새 항목, 아니면 None = 기본
         *     순서) 와 ``display_numbers``.
         */
        post: operations["model_hypotheses_api_v1_projects__project_id__model_hypotheses_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/model/match": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Model Match
         * @description 대응 결과. X·Y 가 여럿이면 ``expanded`` 에 나눈 그래프마다 대응 (others_as_cov 를 주지 않으면 그래프
         *     옵션, 없으면 True), ``supported`` 는 모형 문서로 저장할 수 있는지 (T-41).
         */
        post: operations["model_match_api_v1_projects__project_id__model_match_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/plan": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Plan */
        get: operations["get_plan_api_v1_projects__project_id__plan_get"];
        put?: never;
        /**
         * Make Plan
         * @description 저장된 model·hypotheses·mapping 문서로 계획을 만들어 문서 종류 plan 으로 저장한다 (버전).
         */
        post: operations["make_plan_api_v1_projects__project_id__plan_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/plan/analyses/{analysis_id}/tables": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Plan Analysis Tables
         * @description 전체 | 집단 A | 집단 B (계획의 집단별 분석) 표를 reporting.groups 규칙으로 나란히 또는 차례로.
         *     끝나고 낡지 않은 실행만 블록이 되고, 빠진 블록은 missing 에 적는다. 칸은 출처 주소와 실행 id 를 갖는다.
         */
        get: operations["plan_analysis_tables_api_v1_projects__project_id__plan_analyses__analysis_id__tables_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/plan/run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Run Plan
         * @description 계획한 분석을 모두 제출한다 (같은 요청은 같은 실행 — 다시 불러도 새 작업이 생기지 않음).
         *     T-41: analysis_ids 를 주면 그 분석만 (계획에 없는 id 는 422 unknown_analysis). 문서가 바뀌었어도 계획한
         *     요청이 그대로이면 실행한다 (요청이 달라졌을 때만 409 plan_stale).
         */
        post: operations["run_plan_api_v1_projects__project_id__plan_run_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/plan/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Plan Run History
         * @description 그 분석 id 로 계획에서 제출한 끝난 실행들 (끝난 시각 최근 순)과 지금 계획의 요청과 다른 옵션 (diff).
         *     "이전 설정과 비교" 가 다시 불러와도 남도록 (비교는 GET runs/{id}/tables?compare_to=).
         */
        get: operations["plan_run_history_api_v1_projects__project_id__plan_runs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/plan/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Plan Status
         * @description 분석마다 실행 상태·진행률과 낡음 (planning 모듈 문서의 이유 코드).
         */
        get: operations["plan_status_api_v1_projects__project_id__plan_status_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Run */
        get: operations["get_run_api_v1_projects__project_id__runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/runs/{run_id}/spss-layout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Run Spss Layout
         * @description SPSS 배치 (exporting.layouts_for) + 논문 표 칸 ↔ 배치 칸 대응. 배치가 없는 종류는 404 no_spss_layout.
         */
        get: operations["get_run_spss_layout_api_v1_projects__project_id__runs__run_id__spss_layout_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/runs/{run_id}/spss-layout.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Run Spss Layout Xlsx
         * @description T-41: SPSS 배치 엑셀 (exporting.spss_layout_to_xlsx: 배치 시트 + 대응 시트, 전체 정밀도 숫자 셀).
         */
        get: operations["get_run_spss_layout_xlsx_api_v1_projects__project_id__runs__run_id__spss_layout_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/runs/{run_id}/tables": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Run Tables
         * @description 논문 표·문단·판정 근거. T-41: compare_to (같은 프로젝트의 끝난 실행) 를 주면 칸마다 ``changed`` —
         *     서버가 렌더링한 문자열이 그 실행의 같은 칸(같은 표 제목·차례, 같은 행 이름표, 같은 열 머리글)과 다르면 true
         *     (문자열 비교만; 비교 실행에 그 칸이 없어도 true).
         */
        get: operations["get_run_tables_api_v1_projects__project_id__runs__run_id__tables_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Snapshots */
        get: operations["list_snapshots_api_v1_projects__project_id__snapshots_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Snapshot
         * @description small_group_threshold 를 주지 않으면 프로젝트 설정 (T-41).
         */
        get: operations["get_snapshot_api_v1_projects__project_id__snapshots__snapshot_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/categories": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Snapshot Categories
         * @description 인구통계 변수(또는 column)의 범주 빈도와 소수 집단 표시 (dataprep.category_frequencies).
         *     threshold 를 주지 않으면 프로젝트 설정 (T-41).
         */
        get: operations["snapshot_categories_api_v1_projects__project_id__snapshots__snapshot_id__categories_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/changes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Changes */
        post: operations["post_changes_api_v1_projects__project_id__snapshots__snapshot_id__changes_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/changes/impact": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Change Impact
         * @description F8: 작업을 적용하면 무엇이 바뀌고 낡는지 (저장하지 않는 dry-run; 본문은 …/changes 와 같음).
         *     잘못된 작업은 …/changes 와 같은 422. 규칙은 server.impact 모듈 문서. T-53: 크기는 계산 전에 (check_change_size).
         */
        post: operations["change_impact_api_v1_projects__project_id__snapshots__snapshot_id__changes_impact_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/code-suggestion": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Snapshot Code Suggestion
         * @description 문자 범주 → 숫자 코드 제안 (dataprep.suggest_codes; 적용하지 않음).
         */
        get: operations["snapshot_code_suggestion_api_v1_projects__project_id__snapshots__snapshot_id__code_suggestion_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/confirm-sample": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm Sample */
        post: operations["confirm_sample_api_v1_projects__project_id__snapshots__snapshot_id__confirm_sample_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/export.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Export Snapshot */
        get: operations["export_snapshot_api_v1_projects__project_id__snapshots__snapshot_id__export_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Snapshot Profile
         * @description 변수 프로파일 (dataprep.column_profile). column 을 주면 그 열 하나, 아니면 열 순서로 쪽 나눔 (한 쪽 최대
         *     PROFILE_MAX_COLUMNS 열). T-55 (F2): 변수마다 빈도는 많은 순 상위 PROFILE_TOP_K (50) 개만 (``truncated``,
         *     ``distinct`` = 서로 다른 값 수), 척도 밖 셀은 앞 50 개 (``out_of_range_count`` = 전체 수) — 응답이 자료 크기에
         *     비례해 커지지 않게.
         */
        get: operations["snapshot_profile_api_v1_projects__project_id__snapshots__snapshot_id__profile_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/snapshots/{snapshot_id}/rows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Rows */
        get: operations["get_rows_api_v1_projects__project_id__snapshots__snapshot_id__rows_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/uploads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Uploads */
        get: operations["list_uploads_api_v1_projects__project_id__uploads_get"];
        put?: never;
        /**
         * Upload
         * @description 업로드 (T-43: 읽기는 워커의 작업 ``ingest``). 모듈 문서의 "업로드 흐름" 참고.
         */
        post: operations["upload_api_v1_projects__project_id__uploads_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/uploads/{upload_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Upload
         * @description 업로드 정보와 읽기 상태 (T-43). 읽기가 끝났으면 업로드 때의 구조 (원자료 스냅숏에서 dataprep 으로 다시 계산;
         *     파생 자료는 저장하지 않음) — 예전 POST 201 본문과 같은 필드. 실패했으면 error {code, message, detail}.
         */
        get: operations["get_upload_api_v1_projects__project_id__uploads__upload_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/workspace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Workspace */
        get: operations["get_workspace_api_v1_projects__project_id__workspace_get"];
        /**
         * Put Workspace
         * @description 사용자가 정하는 부분 (지금 스냅숏, 단계 표시). 스냅숏은 이 프로젝트의 것이어야 한다.
         */
        put: operations["put_workspace_api_v1_projects__project_id__workspace_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/session": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Session
         * @description T-43: 일회용 실행 코드 → 세션 토큰 (토큰 없이 부름; server.session). 코드는 한 번만, 5분 안에만 쓸 수 있다.
         *     F9: ``{"mode": "local"}`` 는 로컬 접속 방식(ANALYSIS03_ACCESS=local)에서 같은 출처의 화면에만 토큰을 준다
         *     (조건과 절충은 server.session; launch 방식이면 403 local_access_off).
         */
        post: operations["session_api_v1_session_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Templates
         * @description 템플릿 카드 24개 (네 묶음) + 빈 캔버스 (planner.template_catalog). 그림은 graph 로 UI 가 그린다.
         */
        get: operations["templates_api_v1_templates_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** Analysis */
        Analysis: {
            group?: components["schemas"]["Group"] | null;
            /** Id */
            id: string;
            /** Request */
            request: {
                [key: string]: unknown;
            };
        };
        /** AnalysisSubmit */
        AnalysisSubmit: {
            analysis: components["schemas"]["Analysis"];
            /**
             * Sample Snapshot Id
             * Format: uuid
             */
            sample_snapshot_id: string;
        };
        /** CategoryList */
        CategoryList: {
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
            /** Threshold */
            threshold: number;
            /** Variables */
            variables: components["schemas"]["CategoryVariable"][];
        } & {
            [key: string]: unknown;
        };
        /** CategoryVariable */
        CategoryVariable: {
            /** Categories */
            categories: {
                [key: string]: unknown;
            }[];
            /** Column */
            column: string;
            /** Missing */
            missing: number;
            /** N */
            n: number;
            /** Next Code */
            next_code: number;
            /** Threshold */
            threshold: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * ChangeImpact
         * @description F8: 변경 작업의 영향 (dry-run; 저장하지 않음). sample_changes 이면 stale_steps 가 "재실행 필요"가 된다.
         */
        ChangeImpact: {
            /** Changes Data */
            changes_data: boolean;
            /** Columns */
            columns: components["schemas"]["ImpactColumn"][];
            /** Finished Runs On Sample */
            finished_runs_on_sample: number;
            /** Hash After */
            hash_after: string;
            /** Sample Changes */
            sample_changes: boolean;
            /** Sample Confirmed */
            sample_confirmed: boolean;
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
            /** Stale Steps */
            stale_steps: components["schemas"]["ImpactStep"][];
            /** Usages */
            usages: components["schemas"]["ImpactUsage"][];
        } & {
            [key: string]: unknown;
        };
        /** ChangeOperation */
        ChangeOperation: {
            /** Op */
            op: string;
            /** Params */
            params?: {
                [key: string]: unknown;
            };
            /**
             * Reason
             * @default
             */
            reason: string;
        };
        /**
         * ChangePasswordRequest
         * @description 비밀번호가 있으면 current_password, 없으면 (코드 전용 계정) 방금 받은 이메일 코드 ``code`` 가 필요하다.
         *     T-52: 이메일 확인 링크로 로그인한 세션은 15분 안에 (비밀번호가 아직 없을 때) 둘 다 없이 첫 비밀번호를 만들 수 있다.
         */
        ChangePasswordRequest: {
            /** Code */
            code?: string | null;
            /** Current Password */
            current_password?: string | null;
            /** New Password */
            new_password: string;
        };
        /** ChangeRequest */
        ChangeRequest: {
            /** Operations */
            operations: components["schemas"]["ChangeOperation"][];
            /**
             * Operator
             * @default
             */
            operator: string;
        };
        /** ChangesResult */
        ChangesResult: {
            /**
             * Change Log Id
             * Format: uuid
             */
            change_log_id: string;
            /** Issues */
            issues: {
                [key: string]: unknown;
            };
            /** N Operations */
            n_operations: number;
            /** Small Groups */
            small_groups: {
                [key: string]: unknown;
            };
            snapshot: components["schemas"]["SnapshotInfo"];
            /** Snapshot Created */
            snapshot_created: boolean;
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
        } & {
            [key: string]: unknown;
        };
        /** CodeLoginRequest */
        CodeLoginRequest: {
            /** Code */
            code: string;
            /** Email */
            email: string;
            /** Turnstile */
            turnstile?: string | null;
        };
        /** CodeSuggestion */
        CodeSuggestion: {
            /** Applied */
            applied: boolean;
            /** Basis */
            basis: string;
            /** Column */
            column: string;
            /** Numeric Values */
            numeric_values: number;
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
            /** Suggestion */
            suggestion: {
                [key: string]: unknown;
            }[];
        } & {
            [key: string]: unknown;
        };
        /** ColumnProfile */
        ColumnProfile: {
            /** Column */
            column: string;
            /** Distinct */
            distinct: number;
            /** Frequencies */
            frequencies: components["schemas"]["FrequencyRow"][];
            /** Has Text */
            has_text: boolean;
            /** Max */
            max: number | null;
            /** Min */
            min: number | null;
            /** Missing */
            missing: number;
            /** N */
            n: number;
            /** Numeric Count */
            numeric_count: number;
            /** Out Of Range */
            out_of_range: {
                [key: string]: unknown;
            }[];
            /** Out Of Range Count */
            out_of_range_count: number;
            /** Reverse Preview */
            reverse_preview: components["schemas"]["ReversePair"][] | null;
            /** Role */
            role: string;
            /** Text Count */
            text_count: number;
            /** Truncated */
            truncated: boolean;
        } & {
            [key: string]: unknown;
        };
        /** ConfirmSample */
        ConfirmSample: {
            /** Columns */
            columns?: string[] | null;
            /** Confirmed */
            confirmed: boolean;
            /** Confirmed At */
            confirmed_at?: string | null;
            /** N */
            n?: number | null;
            /** Refusals */
            refusals?: {
                [key: string]: unknown;
            }[] | null;
            /** Sample Hash */
            sample_hash?: string | null;
            /** Snapshot Hash */
            snapshot_hash?: string | null;
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
            /** Workspace Version */
            workspace_version?: number | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * CriterionRequest
         * @description T-41: POST hypotheses/{id}/criterion 의 본문 (verdicts 문서에 저장).
         */
        CriterionRequest: {
            /** Method */
            method?: ("bootstrap" | "sobel" | "baron_kenny") | null;
            /**
             * Multi Index Rule
             * @default any
             * @enum {string}
             */
            multi_index_rule: "any" | "all" | "manual";
        };
        /**
         * DerivedColumn
         * @description F7: 변경 기록의 recode_to_new_column 으로 만든 열 (취소되지 않은 것, 지금 스냅숏에 있는 열만).
         */
        DerivedColumn: {
            /** Column */
            column: string;
            /** Seq */
            seq: number;
            /** Source */
            source: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * DerivedDefinition
         * @description F8: 파생 열의 지금 정의 (dataprep 재생기 기준: 다시 정의·병합 풀기·undo 반영). seq = 지금 정의를 만든 작업
         *     순번 (recode_to_new_column 또는 redefine_derived_column), mapping = [원래 값, 새 값] 목록 (목록에 없는 값은
         *     그대로 옮김), definition = 몇 번째 정의 (만들 때 1, 다시 정의할 때마다 1 씩).
         */
        DerivedDefinition: {
            /** Column */
            column: string;
            /** Definition */
            definition: number;
            /** Mapping */
            mapping: unknown[][];
            /** Seq */
            seq: number;
            /** Source */
            source: string;
        } & {
            [key: string]: unknown;
        };
        /** Doc */
        Doc: {
            /** Body */
            body: unknown;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Kind */
            kind: string;
            /** Sha256 */
            sha256: string;
            /** Version */
            version: number;
        } & {
            [key: string]: unknown;
        };
        /** DocPut */
        DocPut: {
            /** Body */
            body: unknown;
        };
        /** DocPutResult */
        DocPutResult: {
            /** Body */
            body: unknown;
            /** Created */
            created: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Kind */
            kind: string;
            /** Sha256 */
            sha256: string;
            /** Version */
            version: number;
        } & {
            [key: string]: unknown;
        };
        /** DocVersions */
        DocVersions: {
            /** Kind */
            kind: string;
            /** Versions */
            versions: {
                [key: string]: unknown;
            }[];
        } & {
            [key: string]: unknown;
        };
        /** EdgeDescription */
        EdgeDescription: {
            /** Kind */
            kind: string;
            /** Moderators */
            moderators?: string[] | null;
            /** Source */
            source: string;
            /** Target */
            target: string;
            /** Text */
            text: string;
        } & {
            [key: string]: unknown;
        };
        /** EfaSuggestion */
        EfaSuggestion: {
            /** Applied */
            applied: boolean;
            /** Cumulative Variance */
            cumulative_variance: {
                [key: string]: unknown;
            };
            /** Designed Structure Differs */
            designed_structure_differs: boolean;
            /** Factor Assignment */
            factor_assignment: {
                [key: string]: unknown;
            };
            /** Format */
            format: string;
            /** Items */
            items: {
                [key: string]: unknown;
            }[];
            /** Loading Table */
            loading_table: string;
            /** Mapping Version */
            mapping_version: number;
            /** N Factors */
            n_factors: number;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Status */
            status: string;
            /** Suggestion */
            suggestion: {
                [key: string]: unknown;
            } | null;
            /** Thresholds */
            thresholds: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: {
                [key: string]: unknown;
            }[];
        } & {
            [key: string]: unknown;
        };
        /** EfaSuggestRequest */
        EfaSuggestRequest: {
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            thresholds?: components["schemas"]["Thresholds"] | null;
        };
        /** EmailRequest */
        EmailRequest: {
            /** Email */
            email: string;
            /** Turnstile */
            turnstile?: string | null;
        };
        /**
         * Encryption
         * @description 저장 암호화 상태 (T-32). keystore: "windows" | "file" (테스트는 "memory"). 경로·키 없음.
         */
        Encryption: {
            /** Enabled */
            enabled: boolean;
            /** Keystore */
            keystore: string;
        } & {
            [key: string]: unknown;
        };
        /** ErrorBody */
        ErrorBody: {
            /** Code */
            code: string;
            /** Detail */
            detail?: unknown;
            /** Message */
            message: string;
        } & {
            [key: string]: unknown;
        };
        /** ErrorResponse */
        ErrorResponse: {
            error: components["schemas"]["ErrorBody"];
        } & {
            [key: string]: unknown;
        };
        /**
         * EvaluateRequest
         * @description run_ids 를 주지 않으면 저장된 계획의 실행 기록에서 찾는다.
         */
        EvaluateRequest: {
            /** Run Ids */
            run_ids?: string[] | null;
        };
        /** Evaluation */
        Evaluation: {
            /** Hypotheses Version */
            hypotheses_version: number;
            /** Plan Hash */
            plan_hash: string;
            /** Plan Version */
            plan_version: number | null;
            /** Results */
            results: components["schemas"]["HypothesisVerdict"][];
            /** Verdicts Version */
            verdicts_version?: number | null;
        } & {
            [key: string]: unknown;
        };
        /** ExpandedGraph */
        ExpandedGraph: {
            graph: components["schemas"]["Graph"];
            match: components["schemas"]["MatchResult"];
            /** Supported */
            supported: boolean;
            /** X */
            x: string | null;
            /** Y */
            y: string | null;
        } & {
            [key: string]: unknown;
        };
        /** ExpansionRef */
        ExpansionRef: {
            /** X */
            x: string | null;
            /** Y */
            y: string | null;
        } & {
            [key: string]: unknown;
        };
        /** ExpansionSummary */
        ExpansionSummary: {
            /** Model */
            model: number | null;
            /** N Mediators */
            n_mediators: number | null;
            /** Status */
            status: string;
            /** Supported */
            supported: boolean;
            /** X */
            x: string | null;
            /** Y */
            y: string | null;
        } & {
            [key: string]: unknown;
        };
        /** FrequencyRow */
        FrequencyRow: {
            /** Count */
            count: number;
            /** Label */
            label: string | null;
            /** Numeric */
            numeric: boolean;
            /** Value */
            value: unknown;
        } & {
            [key: string]: unknown;
        };
        /** Graph */
        Graph: {
            /** Decisions */
            decisions: {
                [key: string]: unknown;
            }[];
            /** Moderations */
            moderations: components["schemas"]["GraphModeration"][];
            /** Nodes */
            nodes: components["schemas"]["GraphNode"][];
            options: components["schemas"]["GraphOptions"];
            /** Paths */
            paths: components["schemas"]["GraphPath"][];
        } & {
            [key: string]: unknown;
        };
        /** GraphError */
        GraphError: {
            /** Code */
            code: string;
            /** Detail */
            detail?: {
                [key: string]: unknown;
            } | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * GraphIn
         * @description 연구모형 그래프 (modelspec.Graph.to_dict 모양). 구조 검사는 modelspec.validate 가 한다.
         */
        GraphIn: {
            /** Decisions */
            decisions?: {
                [key: string]: unknown;
            }[];
            /** Moderations */
            moderations?: components["schemas"]["GraphModerationIn"][];
            /** Nodes */
            nodes: components["schemas"]["GraphNodeIn"][];
            options?: components["schemas"]["GraphOptionsIn"] | null;
            /** Paths */
            paths?: components["schemas"]["GraphPathIn"][];
        };
        /** GraphModeration */
        GraphModeration: {
            /** Co Moderator */
            co_moderator?: string | null;
            /** Moderator */
            moderator: string;
            /** Source */
            source: string;
            /** Target */
            target: string;
        } & {
            [key: string]: unknown;
        };
        /** GraphModerationIn */
        GraphModerationIn: {
            /** Co Moderator */
            co_moderator?: string | null;
            /** Moderator */
            moderator: string;
            /** Source */
            source: string;
            /** Target */
            target: string;
        };
        /** GraphNode */
        GraphNode: {
            /** Id */
            id: string;
            /** Label */
            label?: string | null;
            /** Role */
            role: string;
            /** Variable */
            variable: string | null;
        } & {
            [key: string]: unknown;
        };
        /** GraphNodeIn */
        GraphNodeIn: {
            /** Id */
            id: string;
            /** Label */
            label?: string | null;
            /** Role */
            role: string;
            /** Variable */
            variable: string | null;
        };
        /** GraphOptions */
        GraphOptions: {
            /**
             * Cov Scope
             * @default all
             */
            cov_scope: string;
            /** Others As Cov */
            others_as_cov?: boolean | null;
        } & {
            [key: string]: unknown;
        };
        /** GraphOptionsIn */
        GraphOptionsIn: {
            /**
             * Cov Scope
             * @default all
             */
            cov_scope: string;
            /** Others As Cov */
            others_as_cov?: boolean | null;
        };
        /** GraphPath */
        GraphPath: {
            /** Source */
            source: string;
            /** Target */
            target: string;
        } & {
            [key: string]: unknown;
        };
        /** GraphPathIn */
        GraphPathIn: {
            /** Source */
            source: string;
            /** Target */
            target: string;
        };
        /** Group */
        Group: {
            /** Value */
            value: number;
            /** Variable */
            variable: string;
        };
        /** GroupArrangement */
        GroupArrangement: {
            /** Blocks */
            blocks?: components["schemas"]["GroupBlockInfo"][] | null;
            /** Label Headers */
            label_headers?: string[] | null;
            /** Layout */
            layout: string;
            /** Max Columns */
            max_columns: number;
            /** Notes */
            notes?: string[] | null;
            /** Reason */
            reason: string | null;
            /** Rows */
            rows?: components["schemas"]["GroupCell"][][] | null;
            /** Tables */
            tables?: components["schemas"]["GroupStackedTable"][] | null;
            /** Title */
            title: string;
        } & {
            [key: string]: unknown;
        };
        /** GroupBlockInfo */
        GroupBlockInfo: {
            /** Columns */
            columns: string[];
            /** Label */
            label: string;
            /** Run Id */
            run_id: string | null;
        } & {
            [key: string]: unknown;
        };
        /** GroupCell */
        GroupCell: {
            /** Block */
            block: number | null;
            /** Run Id */
            run_id: string | null;
            /** Source */
            source: string | null;
            /** Text */
            text: string;
        } & {
            [key: string]: unknown;
        };
        /** GroupStackedTable */
        GroupStackedTable: {
            /** Block */
            block: string;
            /** Columns */
            columns: string[];
            /** Notes */
            notes: string[];
            /** Rows */
            rows: components["schemas"]["GroupCell"][][];
            /** Run Id */
            run_id: string | null;
            /** Title */
            title: string;
        } & {
            [key: string]: unknown;
        };
        /** GroupTables */
        GroupTables: {
            /** Analysis Id */
            analysis_id: string;
            /** Blocks */
            blocks: {
                [key: string]: unknown;
            }[];
            /** Missing */
            missing: {
                [key: string]: unknown;
            }[];
            /** Requested Layout */
            requested_layout: string;
            /** Tables */
            tables: components["schemas"]["GroupArrangement"][];
        } & {
            [key: string]: unknown;
        };
        /** Health */
        Health: {
            /** Status */
            status: string;
            /** Version */
            version: string;
            /**
             * Worker
             * @enum {string}
             */
            worker: "up" | "down" | "external";
            /** Worker Seen S */
            worker_seen_s: number | null;
        } & {
            [key: string]: unknown;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HypothesesRequest */
        HypothesesRequest: {
            graph: components["schemas"]["GraphIn"];
            /** Sub Factors */
            sub_factors?: {
                [key: string]: string[];
            } | null;
        };
        /** HypothesesResponse */
        HypothesesResponse: {
            /** Display Numbers */
            display_numbers: {
                [key: string]: string;
            };
            /** Expansions */
            expansions: components["schemas"]["ExpansionSummary"][];
            hypotheses: components["schemas"]["HypothesisList"];
            match: components["schemas"]["MatchResult"];
            /** Merged With Version */
            merged_with_version: number | null;
            /** Missing Variables */
            missing_variables: string[];
            /** Numbers */
            numbers: {
                [key: string]: components["schemas"]["NumberSpec"];
            };
            /** Order */
            order: string[] | null;
        } & {
            [key: string]: unknown;
        };
        /** HypothesisAnalysis */
        HypothesisAnalysis: {
            /** Arguments */
            arguments: {
                [key: string]: unknown;
            };
            /** Method */
            method: string;
            /** Model */
            model: number | null;
            /** Read */
            read: {
                [key: string]: unknown;
            }[];
        } & {
            [key: string]: unknown;
        };
        /** HypothesisChildVerdict */
        HypothesisChildVerdict: {
            /** Analysis Id */
            analysis_id: string | null;
            /** Criterion */
            criterion: string | null;
            /** Decision */
            decision: {
                [key: string]: unknown;
            } | null;
            /** Display Number */
            display_number?: string | null;
            /** Id */
            id: string;
            locator: components["schemas"]["Locator"] | null;
            /** Method */
            method: string | null;
            /** Multi Index Rule */
            multi_index_rule: string;
            /** Run Id */
            run_id: string | null;
            /** Separately Estimated */
            separately_estimated: boolean;
            /** Text */
            text: string | null;
            verdict: components["schemas"]["Verdict"];
        } & {
            [key: string]: unknown;
        };
        /** HypothesisGroupVerdict */
        HypothesisGroupVerdict: {
            /** Analysis Id */
            analysis_id: string | null;
            /** Children */
            children: components["schemas"]["HypothesisChildVerdict"][];
            paragraph: components["schemas"]["Paragraph"];
            /** Run Id */
            run_id: string | null;
            /** Value */
            value: number;
            verdict: components["schemas"]["Verdict"];
        } & {
            [key: string]: unknown;
        };
        /** HypothesisItem */
        HypothesisItem: {
            analysis: components["schemas"]["HypothesisAnalysis"];
            /** Children */
            children: components["schemas"]["HypothesisItem"][];
            /** Display Number */
            display_number?: string | null;
            expansion?: components["schemas"]["ExpansionRef"] | null;
            /** Expected */
            expected: string | null;
            /** Id */
            id: string;
            /** Key */
            key: string;
            /** Kind */
            kind: string;
            /** Labels */
            labels: string[];
            /** Nodes */
            nodes: string[];
            /** Roles */
            roles: string[];
            /** Text */
            text: string;
            /** Text Edited */
            text_edited: boolean;
            /** Variables */
            variables: string[];
        } & {
            [key: string]: unknown;
        };
        /** HypothesisList */
        HypothesisList: {
            /** Decisions */
            decisions: {
                [key: string]: unknown;
            }[];
            /** Errors */
            errors: components["schemas"]["GraphError"][];
            /**
             * Expansions
             * @default []
             */
            expansions: components["schemas"]["ExpansionSummary"][];
            /** Items */
            items: components["schemas"]["HypothesisItem"][];
            /** Model */
            model: number | null;
            /** Status */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** HypothesisVerdict */
        HypothesisVerdict: {
            /** Analysis Id */
            analysis_id: string | null;
            /** Children */
            children: components["schemas"]["HypothesisChildVerdict"][];
            /** Criterion */
            criterion: string | null;
            /** Decision */
            decision: {
                [key: string]: unknown;
            } | null;
            /** Display Number */
            display_number?: string | null;
            /** Groups */
            groups: components["schemas"]["HypothesisGroupVerdict"][];
            /** Id */
            id: string;
            /** Kind */
            kind: string;
            locator: components["schemas"]["Locator"] | null;
            /** Method */
            method: string | null;
            /** Multi Index Rule */
            multi_index_rule: string;
            paragraph: components["schemas"]["Paragraph"];
            /** Run Id */
            run_id: string | null;
            /** Separately Estimated */
            separately_estimated: boolean;
            /** Text */
            text: string | null;
            verdict: components["schemas"]["Verdict"];
        } & {
            [key: string]: unknown;
        };
        /**
         * ImpactColumn
         * @description F8: 작업으로 값·속성이 달라지는 열. change: added | removed | changed. 코드는 제외되지 않은 행의 값.
         */
        ImpactColumn: {
            /** Added Codes */
            added_codes: unknown[];
            /** Change */
            change: string;
            /** Column */
            column: string;
            /** Removed Codes */
            removed_codes: unknown[];
        } & {
            [key: string]: unknown;
        };
        /** ImpactStep */
        ImpactStep: {
            /** Already */
            already: boolean;
            /** Name */
            name: string;
            /** Step */
            step: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * ImpactUsage
         * @description F8: 바뀌는 열을 쓰는 저장된 문서·실행. kind: mapping_column | model_node | comparison_group |
         *     multicategorical | run. ref: mapping 열 변수의 type, 모형 노드 id, 다범주 코딩, 실행의 분석 id.
         */
        ImpactUsage: {
            /** Column */
            column: string;
            /** Doc Kind */
            doc_kind: string | null;
            /** Doc Version */
            doc_version: number | null;
            /** Kind */
            kind: string;
            /** Ref */
            ref: string | null;
            /** Reference Code Removed */
            reference_code_removed: boolean;
            /** Removed Codes */
            removed_codes: unknown[];
            /** Role */
            role: string | null;
            /** Run Id */
            run_id: string | null;
            /** Run Status */
            run_status: string | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * InviteCreate
         * @description T-54 (N8): 초대 링크 — 가입 수 몫과 기간 (일).
         */
        InviteCreate: {
            /** Count */
            count: number;
            /** Days */
            days: number;
            /** Note */
            note?: string | null;
        };
        /** Job */
        Job: {
            /** Attempts */
            attempts: number;
            /** Cancel Requested */
            cancel_requested: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Error */
            error: unknown;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Kind */
            kind: string;
            /** Max Attempts */
            max_attempts: number;
            /** Progress */
            progress: number;
            /** Run Id */
            run_id: string | null;
            /** Started At */
            started_at: string | null;
            /** Status */
            status: string;
            /** Total */
            total: number | null;
        } & {
            [key: string]: unknown;
        };
        /** Locator */
        Locator: {
            /** Args */
            args: {
                [key: string]: unknown;
            };
            /** Cells */
            cells: {
                [key: string]: unknown;
            }[];
            /** Reader */
            reader: string;
        } & {
            [key: string]: unknown;
        };
        /** LoginRequest */
        LoginRequest: {
            /** Email */
            email: string;
            /** Password */
            password: string;
            /** Turnstile */
            turnstile?: string | null;
        };
        /** MappingSuggestion */
        MappingSuggestion: {
            /** Applied */
            applied: boolean;
            /** Duplicates */
            duplicates: string[];
            /** Format */
            format: string;
            /** Unmatched */
            unmatched: string[];
            /** Variables */
            variables: components["schemas"]["MappingSuggestionVariable"][];
        } & {
            [key: string]: unknown;
        };
        /** MappingSuggestionSubFactor */
        MappingSuggestionSubFactor: {
            /** Basis */
            basis: string;
            /** Items */
            items: string[];
            /** Name */
            name: string;
        } & {
            [key: string]: unknown;
        };
        /** MappingSuggestionVariable */
        MappingSuggestionVariable: {
            /** Items */
            items: string[];
            /** Name */
            name: string;
            /** Sub Factors */
            sub_factors: components["schemas"]["MappingSuggestionSubFactor"][];
        } & {
            [key: string]: unknown;
        };
        /**
         * MappingSuggestRequest
         * @description T-41: 문항 이름만으로 변수·하위요인 후보 제안 (planner.suggest_mapping).
         */
        MappingSuggestRequest: {
            /** Items */
            items: string[];
        };
        /** MatchAlternative */
        MatchAlternative: {
            arguments: components["schemas"]["ProcessArguments"];
            /** Assignment */
            assignment: {
                [key: string]: string;
            };
            /** Model */
            model: number;
            /** N Mediators */
            n_mediators: number;
        } & {
            [key: string]: unknown;
        };
        /** MatchCandidate */
        MatchCandidate: {
            /** Assignment */
            assignment: {
                [key: string]: string | null;
            };
            /** Distance */
            distance: number;
            /** Extra */
            extra: components["schemas"]["EdgeDescription"][];
            /** Extra Nodes */
            extra_nodes: string[];
            /** Missing */
            missing: components["schemas"]["EdgeDescription"][];
            /** Missing Nodes */
            missing_nodes: string[];
            /** Model */
            model: number;
            /** N Mediators */
            n_mediators: number;
        } & {
            [key: string]: unknown;
        };
        /** MatchRequest */
        MatchRequest: {
            graph: components["schemas"]["GraphIn"];
            /** Others As Cov */
            others_as_cov?: boolean | null;
        };
        /** MatchResponse */
        MatchResponse: {
            /** Expanded */
            expanded: components["schemas"]["ExpandedGraph"][];
            match: components["schemas"]["MatchResult"];
            /** Missing Variables */
            missing_variables: string[];
            /** Supported */
            supported: boolean;
        } & {
            [key: string]: unknown;
        };
        /** MatchResult */
        MatchResult: {
            arguments: components["schemas"]["ProcessArguments"] | null;
            /** Assignment */
            assignment: {
                [key: string]: string;
            } | null;
            /** Candidates */
            candidates: components["schemas"]["MatchCandidate"][];
            /** Decisions */
            decisions: {
                [key: string]: unknown;
            }[];
            /** Errors */
            errors: components["schemas"]["GraphError"][];
            /** Matches */
            matches: components["schemas"]["MatchAlternative"][];
            /** Model */
            model: number | null;
            /** N Mediators */
            n_mediators: number | null;
            /** Options */
            options: {
                [key: string]: unknown;
            };
            /** Predictors */
            predictors: string[];
            /** Status */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** Meta */
        Meta: {
            /**
             * Access
             * @enum {string}
             */
            access: "launch" | "local";
            /** App Version */
            app_version: string;
            /** Doc Kinds */
            doc_kinds: string[];
            /** Efa Eigenvalue */
            efa_eigenvalue: {
                [key: string]: number;
            };
            /** Efa Thresholds */
            efa_thresholds: {
                [key: string]: {
                    [key: string]: number;
                };
            };
            encryption: components["schemas"]["Encryption"];
            /** Engine Version */
            engine_version: string;
            /** Google Sheet */
            google_sheet: boolean;
            /** Limits */
            limits: {
                [key: string]: number;
            };
            /** Max Cells */
            max_cells: number;
            /** Max Columns */
            max_columns: number;
            /** Max File Bytes */
            max_file_bytes: number;
            /** Max Json Bytes */
            max_json_bytes: number;
            /** Max Rows */
            max_rows: number;
            /** Max Upload Bytes */
            max_upload_bytes: number;
            /** Report Sections */
            report_sections: string[];
            /** Settings Defaults */
            settings_defaults: {
                [key: string]: unknown;
            };
            /** Small Group Threshold */
            small_group_threshold: {
                [key: string]: number;
            };
            /** Upload Kinds */
            upload_kinds: string[];
        } & {
            [key: string]: unknown;
        };
        /** NumberSpec */
        NumberSpec: {
            /** Locked */
            locked: boolean;
            /** Number */
            number: string;
        } & {
            [key: string]: unknown;
        };
        /** OverrideRequest */
        OverrideRequest: {
            /** Reason */
            reason: string;
            /** Status */
            status: string;
        };
        /** Paragraph */
        Paragraph: {
            /** Evidence */
            evidence: unknown[];
            /** Italic */
            italic: number[][];
            /** Statements */
            statements: {
                [key: string]: unknown;
            }[];
            /** Text */
            text: string;
        } & {
            [key: string]: unknown;
        };
        /** PlanAnalysis */
        PlanAnalysis: {
            /** Base */
            base: string | null;
            group: components["schemas"]["PlanGroup"] | null;
            /** Id */
            id: string;
            /** Purpose */
            purpose: string;
            /** Request */
            request: {
                [key: string]: unknown;
            };
            /** Request Hash */
            request_hash: string;
            /** Section */
            section: string;
            /** Separately Estimated */
            separately_estimated: boolean;
            /** Used By */
            used_by: string[];
        } & {
            [key: string]: unknown;
        };
        /** PlanBody */
        PlanBody: {
            /** Analyses */
            analyses: components["schemas"]["PlanAnalysis"][];
            /** Format */
            format: string;
            /** Hash */
            hash: string;
            /** Issues */
            issues: components["schemas"]["PlanIssue"][];
            /** Links */
            links: components["schemas"]["PlanLink"][];
            /** Match */
            match: {
                [key: string]: unknown;
            };
            /** Settings */
            settings: {
                [key: string]: unknown;
            };
            /** Sources */
            sources: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** PlanDoc */
        PlanDoc: {
            body: components["schemas"]["PlanBody"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Kind */
            kind: string;
            /** Sha256 */
            sha256: string;
            /** Version */
            version: number;
        } & {
            [key: string]: unknown;
        };
        /** PlanDocPutResult */
        PlanDocPutResult: {
            body: components["schemas"]["PlanBody"];
            /** Created */
            created: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Kind */
            kind: string;
            /** Sha256 */
            sha256: string;
            /** Version */
            version: number;
        } & {
            [key: string]: unknown;
        };
        /** PlanGroup */
        PlanGroup: {
            /** Value */
            value: number;
            /** Variable */
            variable: string;
        } & {
            [key: string]: unknown;
        };
        /** PlanIssue */
        PlanIssue: {
            /** Code */
            code: string;
            /** Detail */
            detail: {
                [key: string]: unknown;
            };
            /** Level */
            level: string;
        } & {
            [key: string]: unknown;
        };
        /** PlanLink */
        PlanLink: {
            /** Analysis */
            analysis: string | null;
            /** Criterion */
            criterion: string | null;
            /** Decision */
            decision: {
                [key: string]: unknown;
            } | null;
            /** Groups */
            groups: components["schemas"]["PlanLinkGroup"][];
            /** Hypothesis */
            hypothesis: string;
            /** Kind */
            kind: string;
            locator: components["schemas"]["Locator"] | null;
            /** Method */
            method: string | null;
            /** Model */
            model: number | null;
            /** Multi Index Rule */
            multi_index_rule: string;
            /** Parent */
            parent: string | null;
            /** Separately Estimated */
            separately_estimated: boolean;
        } & {
            [key: string]: unknown;
        };
        /** PlanLinkGroup */
        PlanLinkGroup: {
            /** Analysis */
            analysis: string | null;
            /** Not Planned */
            not_planned?: string | null;
            /** Value */
            value: number;
        } & {
            [key: string]: unknown;
        };
        /** PlanRequest */
        PlanRequest: {
            settings?: components["schemas"]["PlanSettingsBody"] | null;
        };
        /** PlanRunHistory */
        PlanRunHistory: {
            /** Analysis Id */
            analysis_id: string;
            /** Current Request */
            current_request: {
                [key: string]: unknown;
            } | null;
            /** Runs */
            runs: components["schemas"]["PlanRunHistoryItem"][];
        } & {
            [key: string]: unknown;
        };
        /** PlanRunHistoryItem */
        PlanRunHistoryItem: {
            /** Diff */
            diff: {
                [key: string]: unknown;
            }[];
            /** Finished At */
            finished_at: string | null;
            /** Group */
            group: {
                [key: string]: unknown;
            } | null;
            /** Is Current */
            is_current: boolean;
            /** Plan Version */
            plan_version: number | null;
            /** Request */
            request: {
                [key: string]: unknown;
            };
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * PlanRunRequest
         * @description T-41: analysis_ids 를 주면 그 분석만 (which 와 함께 거른다).
         */
        PlanRunRequest: {
            /** Analysis Ids */
            analysis_ids?: string[] | null;
            /**
             * Sample Snapshot Id
             * Format: uuid
             */
            sample_snapshot_id: string;
            /**
             * Which
             * @default all
             * @enum {string}
             */
            which: "standard" | "hypotheses" | "all";
        };
        /** PlanRunResult */
        PlanRunResult: {
            /** Analyses */
            analyses: {
                [key: string]: {
                    [key: string]: unknown;
                };
            };
            /** Analysis Ids */
            analysis_ids?: string[] | null;
            /** Plan Hash */
            plan_hash: string;
            /** Plan Version */
            plan_version: number;
            /** Which */
            which: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * PlanSettingsBody
         * @description planner.settings 의 사용자 설정 (project_seed 와 비교 집단 코드는 서버가 채운다).
         */
        PlanSettingsBody: {
            /**
             * Boot
             * @default 5000
             */
            boot: number;
            /**
             * Center
             * @default 2
             * @enum {integer}
             */
            center: 0 | 1 | 2;
            /** Comparison Codes */
            comparison_codes?: (number)[] | null;
            /** Comparison Group */
            comparison_group?: string | null;
            /**
             * Conf
             * @default 95
             */
            conf: number;
            /**
             * Efa Extraction
             * @default eigen
             * @enum {string}
             */
            efa_extraction: "eigen" | "designed";
            /**
             * Efa Mineigen
             * @default 1
             */
            efa_mineigen: number;
            /**
             * Efa Scope
             * @default pooled
             * @enum {string}
             */
            efa_scope: "pooled" | "variable";
            /**
             * Group Efa
             * @default false
             */
            group_efa: boolean;
            /**
             * Mediation Criterion
             * @default bootstrap
             * @enum {string}
             */
            mediation_criterion: "bootstrap" | "sobel" | "baron_kenny";
            /**
             * Moments
             * @default true
             */
            moments: boolean;
            /** Multicategorical */
            multicategorical?: {
                [key: string]: 1 | 2 | 3 | 4;
            };
            /**
             * Sub Factor Entry
             * @default simultaneous
             * @enum {string}
             */
            sub_factor_entry: "simultaneous" | "single";
            /**
             * Unit
             * @default variable
             * @enum {string}
             */
            unit: "variable" | "sub_factor";
        };
        /** PlanStatus */
        PlanStatus: {
            /** Analyses */
            analyses: components["schemas"]["PlanStatusItem"][];
            /**
             * Docs Changed
             * @default []
             */
            docs_changed: string[];
            /** Plan Hash */
            plan_hash: string;
            /** Plan Outdated */
            plan_outdated: string[];
            /** Plan Version */
            plan_version: number;
        } & {
            [key: string]: unknown;
        };
        /** PlanStatusItem */
        PlanStatusItem: {
            /** Group */
            group: {
                [key: string]: unknown;
            } | null;
            /** Id */
            id: string;
            /** Job */
            job: {
                [key: string]: unknown;
            } | null;
            /** Purpose */
            purpose: string;
            /** Run Id */
            run_id: string | null;
            /** Section */
            section: string;
            /** Stale */
            stale: boolean;
            /** Stale Reasons */
            stale_reasons: string[];
            /** Status */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** ProcessArguments */
        ProcessArguments: {
            /** Cov */
            cov: string[];
            /** M */
            m: (string | null)[];
            /** Model */
            model: number;
            /** W */
            w: string | null;
            /** X */
            x: string | null;
            /** Y */
            y: string | null;
            /** Z */
            z: string | null;
        } & {
            [key: string]: unknown;
        };
        /** ProfilePage */
        ProfilePage: {
            /** Offset */
            offset: number;
            /** Profiles */
            profiles: components["schemas"]["ColumnProfile"][];
            /**
             * Snapshot Id
             * Format: uuid
             */
            snapshot_id: string;
            /** Total Columns */
            total_columns: number;
        } & {
            [key: string]: unknown;
        };
        /** ProfilePatch */
        ProfilePatch: {
            /** Display Name */
            display_name: string | null;
        };
        /** Project */
        Project: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Name */
            name: string;
            /** Project Seed */
            project_seed: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        } & {
            [key: string]: unknown;
        };
        /** ProjectCreate */
        ProjectCreate: {
            /** Name */
            name: string;
        };
        /** ProjectDeleted */
        ProjectDeleted: {
            /** Deleted */
            deleted: {
                [key: string]: number;
            };
        } & {
            [key: string]: unknown;
        };
        /** ProjectList */
        ProjectList: {
            /** Projects */
            projects: components["schemas"]["Project"][];
        } & {
            [key: string]: unknown;
        };
        /** ProjectRename */
        ProjectRename: {
            /** Name */
            name: string;
        };
        /**
         * ProofRequest
         * @description 본인 확인: 비밀번호 또는 방금 받은 이메일 로그인 코드 (code/request 로 받음).
         */
        ProofRequest: {
            /** Code */
            code?: string | null;
            /** Password */
            password?: string | null;
        };
        /** QuotaPatch */
        QuotaPatch: {
            /** Overrides */
            overrides: {
                [key: string]: number;
            };
        };
        /** RenderedCell */
        RenderedCell: {
            /** Changed */
            changed?: boolean | null;
            /** Source */
            source: string | null;
            /** Text */
            text: string;
            /** Verification */
            verification?: {
                [key: string]: unknown;
            } | null;
        } & {
            [key: string]: unknown;
        };
        /** RenderedTable */
        RenderedTable: {
            /** Blocks */
            blocks: string[];
            /** Columns */
            columns: string[];
            /** Notes */
            notes: string[];
            /** Rows */
            rows: components["schemas"]["RenderedCell"][][];
            /** Title */
            title: string;
            /** Verification */
            verification: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** ReportRequest */
        ReportRequest: {
            /** Chapter */
            chapter?: number | null;
            /** Sections */
            sections?: ("sample" | "measurement" | "descriptives" | "hypotheses" | "summary")[] | null;
        };
        /** ResetRequest */
        ResetRequest: {
            /** Email */
            email?: string | null;
            /** New Password */
            new_password: string;
            /** Token */
            token: string;
        };
        /**
         * ReversePair
         * @description F7: 역문항 계산 미리보기 한 줄 — 원값 from 이 분석 때 to 로 계산됨 ((min + max) − v; 정규 코드 문자열).
         */
        ReversePair: {
            /** From */
            from: string;
            /** To */
            to: string;
        } & {
            [key: string]: unknown;
        };
        /** RowsPage */
        RowsPage: {
            [key: string]: unknown;
        };
        /** RunDetail */
        RunDetail: {
            /** Display Order */
            display_order: {
                [key: string]: unknown;
            } | null;
            /** Result */
            result: {
                [key: string]: unknown;
            } | null;
            run: components["schemas"]["RunMeta"];
        } & {
            [key: string]: unknown;
        };
        /** RunIds */
        RunIds: {
            /** Run Ids */
            run_ids: string[];
        };
        /** RunMeta */
        RunMeta: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Engine Version */
            engine_version: string;
            /** Error */
            error: unknown;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Request */
            request: {
                [key: string]: unknown;
            };
            /** Request Sha256 */
            request_sha256: string;
            /** Result Sha256 */
            result_sha256: string | null;
            /** Sample Sha256 */
            sample_sha256: string;
            /** Seed */
            seed: number | null;
            /** Status */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** RunTables */
        RunTables: {
            /** Analysis Type */
            analysis_type: string;
            /** Compare To */
            compare_to?: string | null;
            /** Output Blocks */
            output_blocks: {
                [key: string]: unknown;
            }[];
            /** Paragraphs */
            paragraphs: components["schemas"]["Paragraph"][];
            /** Result Status */
            result_status: string;
            /** Result Tables */
            result_tables: {
                [key: string]: unknown;
            }[];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Spss Layout */
            spss_layout: boolean;
            /** Tables */
            tables: components["schemas"]["RenderedTable"][];
            /** Verdict Inputs */
            verdict_inputs: components["schemas"]["VerdictInput"][];
            /** Verification */
            verification: {
                [key: string]: unknown;
            } | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * SessionRequest
         * @description T-43: 일회용 실행 코드 (접속 주소의 ``#launch=``). F9: 또는 ``{"mode": "local"}`` (로컬 접속 방식; server.session).
         *     둘 중 하나만 준다.
         */
        SessionRequest: {
            /** Code */
            code?: string | null;
            /** Mode */
            mode?: "local" | null;
        };
        /**
         * SessionToken
         * @description T-43: POST /session 의 응답 (이 토큰을 Authorization: Bearer 로 쓴다).
         */
        SessionToken: {
            /** Token */
            token: string;
            /** Token Type */
            token_type: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * SignupRequest
         * @description T-52: 비밀번호 없음 (모르는 필드 ``password`` 는 422). T-53: 표시 이름·약관 동의도 받지 않는다 (확인 화면에서;
         *     ``VerifyRequest``). T-54 (N8): 초대 토큰 ``invite`` (SIGNUP_MODE=invite 면 반드시).
         */
        SignupRequest: {
            /** Email */
            email: string;
            /** Invite */
            invite?: string | null;
            /** Turnstile */
            turnstile?: string | null;
        };
        /** SiteSettingsPatch */
        SiteSettingsPatch: {
            /** Signup Open */
            signup_open: boolean;
        };
        /** SnapshotDetail */
        SnapshotDetail: {
            /** Base Hash */
            base_hash: string;
            /**
             * Base Snapshot Id
             * Format: uuid
             */
            base_snapshot_id: string;
            /** Changes */
            changes: {
                [key: string]: unknown;
            }[];
            /** Codebook */
            codebook: {
                [key: string]: unknown;
            };
            /** Columns */
            columns: string[];
            /** Derived Columns */
            derived_columns: components["schemas"]["DerivedColumn"][];
            /**
             * Derived Definitions
             * @default []
             */
            derived_definitions: components["schemas"]["DerivedDefinition"][];
            /** Excluded */
            excluded: {
                [key: string]: unknown;
            }[];
            /** Hash */
            hash: string;
            /** Issues */
            issues: {
                [key: string]: unknown;
            };
            /** Small Group Threshold */
            small_group_threshold: number;
            /** Small Groups */
            small_groups: {
                [key: string]: unknown;
            };
            snapshot: components["schemas"]["SnapshotInfo"];
        } & {
            [key: string]: unknown;
        };
        /** SnapshotInfo */
        SnapshotInfo: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** N Cols */
            n_cols: number;
            /** N Rows */
            n_rows: number;
            /** Parent Id */
            parent_id: string | null;
            /** Sha256 */
            sha256: string;
            /** Step */
            step: number;
        } & {
            [key: string]: unknown;
        };
        /** SnapshotList */
        SnapshotList: {
            /** Snapshots */
            snapshots: components["schemas"]["SnapshotInfo"][];
        } & {
            [key: string]: unknown;
        };
        /** SpssLayout */
        SpssLayout: {
            /** Column Decimals */
            column_decimals: number[];
            /** Column Headers */
            column_headers: string[][];
            /** Correspondence */
            correspondence: {
                [key: string]: unknown;
            }[];
            /** Header Depth */
            header_depth: number;
            /** Label Headers */
            label_headers: string[];
            /** Rows */
            rows: components["schemas"]["SpssLayoutRow"][];
            /** Sheet Name */
            sheet_name: string;
            /** Title */
            title: string;
        } & {
            [key: string]: unknown;
        };
        /** SpssLayoutCell */
        SpssLayoutCell: {
            /** Address */
            address: string;
            /** Decimals */
            decimals: number;
            /** Text */
            text: string;
            /** Value */
            value: number | null;
        } & {
            [key: string]: unknown;
        };
        /** SpssLayoutResponse */
        SpssLayoutResponse: {
            /** Analysis Type */
            analysis_type: string;
            /** Layouts */
            layouts: components["schemas"]["SpssLayout"][];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
        } & {
            [key: string]: unknown;
        };
        /** SpssLayoutRow */
        SpssLayoutRow: {
            /** Cells */
            cells: (components["schemas"]["SpssLayoutCell"] | null)[];
            /** Labels */
            labels: string[];
        } & {
            [key: string]: unknown;
        };
        /** StepMark */
        StepMark: {
            /** Done */
            done: boolean;
        };
        /** StepState */
        StepState: {
            /** Label */
            label: string | null;
            /** Marked Done */
            marked_done: boolean;
            /** Name */
            name: string;
            /** Reasons */
            reasons: string[];
            /** State */
            state: string;
            /** Step */
            step: number;
        } & {
            [key: string]: unknown;
        };
        /** Structure */
        Structure: {
            /** Codebook */
            codebook: {
                [key: string]: unknown;
            };
            /** Columns */
            columns: string[];
            /** Issues */
            issues: {
                [key: string]: unknown;
            };
            /** N Rows */
            n_rows: number;
            /** Small Groups */
            small_groups: {
                [key: string]: unknown;
            };
            /** Suggested Roles */
            suggested_roles: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** SubmitResult */
        SubmitResult: {
            /** Created */
            created: boolean;
            /** Job Id */
            job_id: string | null;
            /** Measurement Version */
            measurement_version: number | null;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Seed */
            seed: number | null;
            /** Seed Derived */
            seed_derived: boolean;
            /** Status */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** TemplateCard */
        TemplateCard: {
            /** Choices */
            choices: {
                [key: string]: unknown;
            };
            /** Default Options */
            default_options: {
                [key: string]: unknown;
            };
            /** Default Options Text */
            default_options_text: string;
            graph: components["schemas"]["Graph"];
            /** Group */
            group: string;
            /** Hypothesis Kinds */
            hypothesis_kinds: {
                [key: string]: number;
            };
            /** Id */
            id: string;
            /** Method */
            method: {
                [key: string]: unknown;
            };
            /** Number */
            number: number;
            /** Shape */
            shape: {
                [key: string]: unknown;
            };
            /** Title */
            title: string;
            /** Verification */
            verification: {
                [key: string]: unknown;
            };
            /** Verified */
            verified: boolean;
            /** Verified Alternatives */
            verified_alternatives: {
                [key: string]: unknown;
            }[];
        } & {
            [key: string]: unknown;
        };
        /** TemplateCatalog */
        TemplateCatalog: {
            /** Blank */
            blank: {
                [key: string]: unknown;
            };
            /** Format */
            format: string;
            /** Groups */
            groups: {
                [key: string]: string;
            }[];
            /** Templates */
            templates: components["schemas"]["TemplateCard"][];
        } & {
            [key: string]: unknown;
        };
        /**
         * Thresholds
         * @description 문항 제거 제안 기준값 (planner.efa.THRESHOLDS; 범위는 계획서 4.5 슬라이더).
         */
        Thresholds: {
            /** Communality */
            communality?: number | null;
            /** Cross Loading */
            cross_loading?: number | null;
            /** Cumulative Variance */
            cumulative_variance?: number | null;
            /** Hide Below */
            hide_below?: number | null;
            /** Loading */
            loading?: number | null;
        };
        /** TokenRequest */
        TokenRequest: {
            /** Token */
            token: string;
        };
        /**
         * UploadAccepted
         * @description T-43: POST uploads 의 202 — 읽기 작업이 아직 끝나지 않음 (GET status_url 로 상태 확인).
         */
        UploadAccepted: {
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /** Status */
            status: string;
            /** Status Url */
            status_url: string;
            upload: components["schemas"]["UploadListItem"];
        } & {
            [key: string]: unknown;
        };
        /**
         * UploadDetail
         * @description T-43: 읽기 상태. done 이면 snapshot·structure 가 있고, failed 이면 error.
         */
        UploadDetail: {
            /** Encoding */
            encoding: string | null;
            error: components["schemas"]["ErrorBody"] | null;
            /** Job Id */
            job_id: string | null;
            snapshot: components["schemas"]["SnapshotInfo"] | null;
            /** Snapshot Created */
            snapshot_created: boolean | null;
            /** Status */
            status: string;
            structure: components["schemas"]["Structure"] | null;
            upload: components["schemas"]["UploadListItem"];
        } & {
            [key: string]: unknown;
        };
        /**
         * UploadIngest
         * @description POST uploads 의 201 (읽기가 기다림 시간 안에 끝남) 과 같은 필드.
         */
        UploadIngest: {
            /** Encoding */
            encoding: string | null;
            /** Job Id */
            job_id?: string | null;
            snapshot: components["schemas"]["SnapshotInfo"];
            /** Snapshot Created */
            snapshot_created: boolean | null;
            /**
             * Status
             * @default done
             */
            status: string;
            structure: components["schemas"]["Structure"];
            upload: components["schemas"]["UploadListItem"];
        } & {
            [key: string]: unknown;
        };
        /** UploadList */
        UploadList: {
            /** Uploads */
            uploads: components["schemas"]["UploadListItem"][];
        } & {
            [key: string]: unknown;
        };
        /** UploadListItem */
        UploadListItem: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Encoding */
            encoding?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Job Id */
            job_id?: string | null;
            /** Kind */
            kind: string;
            /** Original Name */
            original_name: string;
            /** Sha256 */
            sha256: string;
            /** Sheet */
            sheet?: string | null;
            /** Size Bytes */
            size_bytes: number;
            /** Snapshot Id */
            snapshot_id: string | null;
            /**
             * Status
             * @default done
             */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /** Verdict */
        Verdict: {
            /** Decision */
            decision: string;
            /** Status */
            status: string;
            /** Type */
            type: string;
        } & {
            [key: string]: unknown;
        };
        /** VerdictInput */
        VerdictInput: {
            /** Analysis Id */
            analysis_id: string;
            /** Display Number */
            display_number?: string | null;
            /** Evidence */
            evidence: string[];
            /** Expected */
            expected: string | null;
            /** Id */
            id: string;
            /** Kind */
            kind: string;
            locator: components["schemas"]["Locator"];
            /** Method */
            method: string | null;
            /** Multi Index Rule */
            multi_index_rule: string;
        } & {
            [key: string]: unknown;
        };
        /** VerdictsBody */
        VerdictsBody: {
            /** Criteria */
            criteria: {
                [key: string]: {
                    [key: string]: unknown;
                };
            };
            /** Overrides */
            overrides: {
                [key: string]: {
                    [key: string]: unknown;
                };
            };
        } & {
            [key: string]: unknown;
        };
        /** VerdictsDocPutResult */
        VerdictsDocPutResult: {
            body: components["schemas"]["VerdictsBody"];
            /** Created */
            created: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Kind */
            kind: string;
            /** Sha256 */
            sha256: string;
            /** Version */
            version: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * VerifyRequest
         * @description T-53: 확인 화면에서 보내는 것 — 링크 토큰, 약관 동의 (이때 기록), 표시 이름 (주지 않으면 비움).
         */
        VerifyRequest: {
            /** Accept Terms */
            accept_terms: boolean;
            /** Display Name */
            display_name?: string | null;
            /** Email */
            email?: string | null;
            /** Password */
            password: string;
            /** Terms Version */
            terms_version: string;
            /** Token */
            token: string;
        };
        /** Workspace */
        Workspace: {
            /** Confirmed Sample */
            confirmed_sample: {
                [key: string]: unknown;
            } | null;
            /** Current Snapshot Id */
            current_snapshot_id: string | null;
            /** Docs */
            docs: {
                [key: string]: unknown;
            };
            /** Marks */
            marks: {
                [key: string]: unknown;
            };
            /** Measurement Effective */
            measurement_effective: boolean;
            /** Plan Version */
            plan_version: number | null;
            /** Steps */
            steps: components["schemas"]["StepState"][];
            /** Upload Id */
            upload_id: string | null;
            /** Version */
            version: number | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * WorkspacePut
         * @description 사용자가 정하는 부분: 지금 스냅숏, 단계 표시 ("1"~"9").
         */
        WorkspacePut: {
            /** Current Snapshot Id */
            current_snapshot_id?: string | null;
            /** Steps */
            steps?: {
                [key: string]: components["schemas"]["StepMark"];
            };
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    admin_audit_api_v1_admin_audit_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_list_invites_api_v1_admin_invites_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    admin_create_invite_api_v1_admin_invites_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InviteCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_revoke_invite_api_v1_admin_invites__invite_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                invite_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_settings_api_v1_admin_settings_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    admin_put_settings_api_v1_admin_settings_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SiteSettingsPatch"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_usage_api_v1_admin_usage_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    admin_users_api_v1_admin_users_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    admin_disable_api_v1_admin_users__user_id__disable_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_enable_api_v1_admin_users__user_id__enable_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    admin_quotas_api_v1_admin_users__user_id__quotas_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuotaPatch"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    code_login_api_v1_auth_code_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CodeLoginRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    code_request_api_v1_auth_code_request_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EmailRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    auth_config_api_v1_auth_config_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_v1_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    logout_all_api_v1_auth_logout_all_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    get_me_api_v1_auth_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    delete_me_api_v1_auth_me_delete: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProofRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    patch_me_api_v1_auth_me_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfilePatch"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    change_password_api_v1_auth_password_change_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChangePasswordRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reset_api_v1_auth_password_reset_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ResetRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reset_request_api_v1_auth_password_reset_request_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EmailRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reset_peek_api_v1_auth_password_reset_peek_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TokenRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reauth_api_v1_auth_reauth_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProofRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resend_verification_api_v1_auth_resend_verification_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EmailRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    signup_api_v1_auth_signup_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SignupRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    verify_api_v1_auth_verify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VerifyRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    verify_peek_api_v1_auth_verify_peek_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TokenRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Health"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    legal_api_v1_legal_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    meta_api_v1_meta_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Meta"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_projects_api_v1_projects_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProjectList"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_project_api_v1_projects_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProjectCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Project"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_project_api_v1_projects__project_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Project"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    delete_project_api_v1_projects__project_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProjectDeleted"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    rename_project_api_v1_projects__project_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProjectRename"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Project"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    submit_analysis_api_v1_projects__project_id__analyses_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnalysisSubmit"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SubmitResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_doc_api_v1_projects__project_id__docs__kind__get: {
        parameters: {
            query?: {
                version?: number | null;
            };
            header?: never;
            path: {
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement" | "verdicts" | "measurement_draft";
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Doc"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    put_doc_api_v1_projects__project_id__docs__kind__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement" | "verdicts" | "measurement_draft";
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DocPut"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocPutResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    doc_versions_api_v1_projects__project_id__docs__kind__versions_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement" | "verdicts" | "measurement_draft";
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocVersions"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_mapping_api_v1_projects__project_id__docs_mapping_export_xlsx_get: {
        parameters: {
            query?: {
                version?: number | null;
            };
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    efa_suggest_api_v1_projects__project_id__efa_suggest_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EfaSuggestRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EfaSuggestion"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_plan_repro_api_v1_projects__project_id__exports_plan_repro_zip_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/zip": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_report_docx_api_v1_projects__project_id__exports_report_docx_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["ReportRequest"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_report_xlsx_api_v1_projects__project_id__exports_report_xlsx_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["ReportRequest"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_repro_api_v1_projects__project_id__exports_repro_zip_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunIds"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/zip": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_tables_docx_api_v1_projects__project_id__exports_tables_docx_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunIds"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_tables_xlsx_api_v1_projects__project_id__exports_tables_xlsx_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunIds"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    set_criterion_api_v1_projects__project_id__hypotheses__hypothesis_id__criterion_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                hypothesis_id: string;
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CriterionRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerdictsDocPutResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    override_api_v1_projects__project_id__hypotheses__hypothesis_id__override_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                hypothesis_id: string;
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OverrideRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerdictsDocPutResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    evaluate_api_v1_projects__project_id__hypotheses_evaluate_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EvaluateRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Evaluation"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_job_api_v1_projects__project_id__jobs__job_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    cancel_job_api_v1_projects__project_id__jobs__job_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    mapping_suggest_api_v1_projects__project_id__mapping_suggest_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MappingSuggestRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MappingSuggestion"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    model_hypotheses_api_v1_projects__project_id__model_hypotheses_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HypothesesRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HypothesesResponse"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    model_match_api_v1_projects__project_id__model_match_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MatchRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MatchResponse"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_plan_api_v1_projects__project_id__plan_get: {
        parameters: {
            query?: {
                version?: number | null;
            };
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PlanDoc"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    make_plan_api_v1_projects__project_id__plan_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["PlanRequest"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PlanDocPutResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    plan_analysis_tables_api_v1_projects__project_id__plan_analyses__analysis_id__tables_get: {
        parameters: {
            query?: {
                layout?: string;
            };
            header?: never;
            path: {
                analysis_id: string;
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GroupTables"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    run_plan_api_v1_projects__project_id__plan_run_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PlanRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PlanRunResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    plan_run_history_api_v1_projects__project_id__plan_runs_get: {
        parameters: {
            query: {
                analysis_id: string;
            };
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PlanRunHistory"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    plan_status_api_v1_projects__project_id__plan_status_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PlanStatus"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_run_api_v1_projects__project_id__runs__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunDetail"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_run_spss_layout_api_v1_projects__project_id__runs__run_id__spss_layout_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SpssLayoutResponse"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_run_spss_layout_xlsx_api_v1_projects__project_id__runs__run_id__spss_layout_xlsx_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_run_tables_api_v1_projects__project_id__runs__run_id__tables_get: {
        parameters: {
            query?: {
                compare_to?: string | null;
            };
            header?: never;
            path: {
                project_id: string;
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunTables"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_snapshots_api_v1_projects__project_id__snapshots_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SnapshotList"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_snapshot_api_v1_projects__project_id__snapshots__snapshot_id__get: {
        parameters: {
            query?: {
                small_group_threshold?: number | null;
            };
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SnapshotDetail"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    snapshot_categories_api_v1_projects__project_id__snapshots__snapshot_id__categories_get: {
        parameters: {
            query?: {
                column?: string | null;
                threshold?: number | null;
            };
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CategoryList"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_changes_api_v1_projects__project_id__snapshots__snapshot_id__changes_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChangeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChangesResult"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    change_impact_api_v1_projects__project_id__snapshots__snapshot_id__changes_impact_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChangeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChangeImpact"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    snapshot_code_suggestion_api_v1_projects__project_id__snapshots__snapshot_id__code_suggestion_get: {
        parameters: {
            query: {
                column: string;
            };
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CodeSuggestion"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    confirm_sample_api_v1_projects__project_id__snapshots__snapshot_id__confirm_sample_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConfirmSample"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    export_snapshot_api_v1_projects__project_id__snapshots__snapshot_id__export_xlsx_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": unknown;
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    snapshot_profile_api_v1_projects__project_id__snapshots__snapshot_id__profile_get: {
        parameters: {
            query?: {
                column?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfilePage"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_rows_api_v1_projects__project_id__snapshots__snapshot_id__rows_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                project_id: string;
                snapshot_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RowsPage"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_uploads_api_v1_projects__project_id__uploads_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadList"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    upload_api_v1_projects__project_id__uploads_post: {
        parameters: {
            query?: {
                wait?: number | null;
            };
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    /** Google Sheet Url */
                    google_sheet_url: string;
                };
                "multipart/form-data": {
                    encoding?: string;
                    /** Format: binary */
                    file: string;
                    sheet?: string;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadIngest"];
                };
            };
            /** @description Accepted */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadAccepted"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_upload_api_v1_projects__project_id__uploads__upload_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
                upload_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadDetail"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_workspace_api_v1_projects__project_id__workspace_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Workspace"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    put_workspace_api_v1_projects__project_id__workspace_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspacePut"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Workspace"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    session_api_v1_session_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SessionRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SessionToken"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    templates_api_v1_templates_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TemplateCatalog"];
                };
            };
            /** @description 오류 (한 가지 형식) */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
}
