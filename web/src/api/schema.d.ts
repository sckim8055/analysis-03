/**
 * 자동 생성 파일 — 직접 고치지 말 것.
 * 원본: packages/server/openapi.json (`npm run gen:api`).
 */

export interface paths {
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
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
    "/api/v1/projects/{project_id}/hypotheses/{hypothesis_id}/override": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Override */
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
    "/api/v1/projects/{project_id}/model/hypotheses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Model Hypotheses */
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
        /** Model Match */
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
         */
        post: operations["run_plan_api_v1_projects__project_id__plan_run_post"];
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
    "/api/v1/projects/{project_id}/runs/{run_id}/tables": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Run Tables */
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
        /** Get Snapshot */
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
         * @description 변수 프로파일 (dataprep.column_profile). column 을 주면 그 열 하나, 아니면 열 순서로 쪽 나눔.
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
        /** Upload */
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
         * @description 업로드 정보와 업로드 때의 구조 (원자료 스냅숏에서 dataprep 으로 다시 계산; 파생 자료는 저장하지 않음).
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
            /** Threshold */
            threshold: number;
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
            /** Role */
            role: string;
            /** Text Count */
            text_count: number;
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
            results: {
                [key: string]: unknown;
            }[];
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
        /** Group */
        Group: {
            /** Value */
            value: number;
            /** Variable */
            variable: string;
        };
        /** Health */
        Health: {
            /** Status */
            status: string;
            /** Version */
            version: string;
        } & {
            [key: string]: unknown;
        };
        /** HypothesesRequest */
        HypothesesRequest: {
            /** Graph */
            graph: {
                [key: string]: unknown;
            };
            /** Sub Factors */
            sub_factors?: {
                [key: string]: string[];
            } | null;
        };
        /** HypothesesResponse */
        HypothesesResponse: {
            /** Hypotheses */
            hypotheses: {
                [key: string]: unknown;
            };
            /** Match */
            match: {
                [key: string]: unknown;
            };
            /** Merged With Version */
            merged_with_version: number | null;
        } & {
            [key: string]: unknown;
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
        /** MatchRequest */
        MatchRequest: {
            /** Graph */
            graph: {
                [key: string]: unknown;
            };
            /**
             * Others As Cov
             * @default true
             */
            others_as_cov: boolean;
        };
        /** MatchResponse */
        MatchResponse: {
            /** Expanded */
            expanded: {
                [key: string]: unknown;
            }[];
            /** Match */
            match: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** Meta */
        Meta: {
            /** App Version */
            app_version: string;
            /** Doc Kinds */
            doc_kinds: string[];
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
            /** Small Group Threshold */
            small_group_threshold: {
                [key: string]: number;
            };
            /** Upload Kinds */
            upload_kinds: string[];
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
        /** PlanRequest */
        PlanRequest: {
            settings?: components["schemas"]["PlanSettingsBody"] | null;
        };
        /** PlanRunRequest */
        PlanRunRequest: {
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
        /** RenderedTable */
        RenderedTable: {
            /** Blocks */
            blocks: string[];
            /** Columns */
            columns: string[];
            /** Notes */
            notes: string[];
            /** Rows */
            rows: {
                [key: string]: unknown;
            }[][];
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
            /** Output Blocks */
            output_blocks: {
                [key: string]: unknown;
            }[];
            /** Paragraphs */
            paragraphs: {
                [key: string]: unknown;
            }[];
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
            verdict_inputs: {
                [key: string]: unknown;
            }[];
            /** Verification */
            verification: {
                [key: string]: unknown;
            } | null;
        } & {
            [key: string]: unknown;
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
        /** SpssLayoutResponse */
        SpssLayoutResponse: {
            /** Analysis Type */
            analysis_type: string;
            /** Layouts */
            layouts: {
                [key: string]: unknown;
            }[];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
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
            /** Graph */
            graph: {
                [key: string]: unknown;
            };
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
        /** UploadDetail */
        UploadDetail: {
            snapshot: components["schemas"]["SnapshotInfo"];
            structure: components["schemas"]["Structure"];
            upload: components["schemas"]["UploadInfo"];
        } & {
            [key: string]: unknown;
        };
        /** UploadInfo */
        UploadInfo: {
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
            /** Kind */
            kind: string;
            /** Original Name */
            original_name: string;
            /** Sha256 */
            sha256: string;
            /** Size Bytes */
            size_bytes: number;
        } & {
            [key: string]: unknown;
        };
        /** UploadIngest */
        UploadIngest: {
            /** Encoding */
            encoding: string | null;
            snapshot: components["schemas"]["SnapshotInfo"];
            /** Snapshot Created */
            snapshot_created: boolean;
            structure: components["schemas"]["Structure"];
            upload: components["schemas"]["UploadInfo"];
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
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Kind */
            kind: string;
            /** Original Name */
            original_name: string;
            /** Sha256 */
            sha256: string;
            /** Size Bytes */
            size_bytes: number;
            /** Snapshot Id */
            snapshot_id: string | null;
        } & {
            [key: string]: unknown;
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
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement";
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
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement";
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
                kind: "mapping" | "model" | "hypotheses" | "settings" | "measurement";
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
    get_run_tables_api_v1_projects__project_id__runs__run_id__tables_get: {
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
                small_group_threshold?: number;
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
                threshold?: number;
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
            query?: never;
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
